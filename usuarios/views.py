from collections import defaultdict
from threading import Lock
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.models import User
from django.shortcuts import get_object_or_404, redirect, render
from rest_framework import mixins, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from datetime import timedelta
from django.utils import timezone
from agenda.models import Veterinario
from nucleo.security import registrar_auditoria, validar_fortaleza_password
from nucleo.totp import verificar_totp
from .forms import CrearProfesionalForm
from .models import NovedadPersonal, PerfilColaborador
from .permissions import EsRootPermission, es_root
from .serializers import NovedadPersonalSerializer, UsuarioSerializer

LOGIN_MAX_ATTEMPTS = int(getattr(settings, 'LOGIN_MAX_ATTEMPTS', 5) or 5)
LOGIN_LOCKOUT_SECONDS = int(getattr(settings, 'LOGIN_LOCKOUT_SECONDS', 300) or 300)
_LOGIN_FAILURES = defaultdict(list)
_LOGIN_LOCK = Lock()


def _login_key(request, username):
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = (forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')) or 'unknown'
    return f'{ip}:{(username or "").lower()}'


def _login_bloqueado_segundos(key):
    ahora = time.monotonic()
    corte = ahora - LOGIN_LOCKOUT_SECONDS
    with _LOGIN_LOCK:
        intentos = [t for t in _LOGIN_FAILURES.get(key, []) if t > corte]
        _LOGIN_FAILURES[key] = intentos
        if len(intentos) >= LOGIN_MAX_ATTEMPTS:
            return max(1, int(intentos[0] + LOGIN_LOCKOUT_SECONDS - ahora))
    return 0


def _registrar_fallo_login(key):
    ahora = time.monotonic()
    with _LOGIN_LOCK:
        _LOGIN_FAILURES[key].append(ahora)
        return len(_LOGIN_FAILURES[key])


def _limpiar_fallos_login(key):
    with _LOGIN_LOCK:
        _LOGIN_FAILURES.pop(key, None)


def _crear_cuenta_profesional(cd):
    """Create a standard user account and its optional Veterinario profile."""
    nuevo_user = User.objects.create_user(
        username=cd['username'],
        email=cd['email'],
        password=cd['password'],
        first_name=cd['nombre_completo'],
        is_staff=False,
        is_superuser=False,
    )
    PerfilColaborador.objects.update_or_create(
        usuario=nuevo_user,
        defaults={'tipo_jornada': cd.get('tipo_jornada') or 'FULL_TIME'},
    )
    if cd['rol'] == 'VETERINARIO':
        Veterinario.objects.update_or_create(
            rut=cd['rut'],
            defaults={
                'nombre': cd['nombre_completo'],
                'especialidad': cd.get('especialidad') or 'GENERAL',
                'email': cd['email'],
                'telefono': (cd.get('telefono') or '').strip(),
                'fecha_ingreso': cd.get('fecha_ingreso'),
                'hora_inicio': cd['hora_inicio'],
                'hora_fin': cd['hora_fin'],
                'activo': True,
            },
        )
    return nuevo_user


@user_passes_test(es_root, login_url='dashboard')
def gestion_usuarios(request):
    usuarios = User.objects.all().order_by('-is_superuser', 'username')
    form = CrearProfesionalForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        nuevo_user = _crear_cuenta_profesional(form.cleaned_data)
        messages.success(request, f"Cuenta profesional '{nuevo_user.username}' habilitada exitosamente.")
        return redirect('gestion_usuarios')

    return render(request, 'clinica/usuarios.html', {'usuarios': usuarios, 'form': form})


@user_passes_test(es_root, login_url='dashboard')
def eliminar_usuario(request, pk):
    u = get_object_or_404(User, pk=pk)
    if request.method == 'POST' and not u.is_superuser:
        u.is_active = not u.is_active
        u.save(update_fields=['is_active'])
        estado = "habilitada" if u.is_active else "deshabilitada"
        messages.info(request, f'Cuenta de usuario {u.username} {estado}.')
    return redirect('gestion_usuarios')


class UsuarioViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    queryset = User.objects.select_related('perfil_colaborador').all().order_by('-is_superuser', 'username')
    serializer_class = UsuarioSerializer
    permission_classes = [EsRootPermission]

    def create(self, request, *args, **kwargs):
        data = {
            'username': request.data.get('username', ''),
            'password': request.data.get('password', ''),
            'nombre_completo': request.data.get('nombre_completo', ''),
            'rut': request.data.get('rut', ''),
            'email': request.data.get('email', ''),
            'telefono': request.data.get('telefono', '+569'),
            'rol': request.data.get('rol', 'VETERINARIO'),
            'tipo_jornada': request.data.get('tipo_jornada') or 'FULL_TIME',
            'especialidad': request.data.get('especialidad') or 'GENERAL',
            'fecha_ingreso': request.data.get('fecha_ingreso') or '',
            'hora_inicio': request.data.get('hora_inicio') or '09:00',
            'hora_fin': request.data.get('hora_fin') or '18:00',
        }
        form = CrearProfesionalForm(data)
        pwd_err = validar_fortaleza_password(data['password'])
        if not form.is_valid() or pwd_err:
            errores = {field: [str(err) for err in errs] for field, errs in form.errors.items()}
            if pwd_err:
                errores.setdefault('password', []).append(pwd_err)
            return Response(errores, status=status.HTTP_400_BAD_REQUEST)
        nuevo_user = _crear_cuenta_profesional(form.cleaned_data)
        registrar_auditoria(
            request,
            categoria='USUARIOS_RRHH',
            nivel='INFO',
            accion=f'Cuenta profesional "{nuevo_user.username}" creada',
            detalle=f'Rol: {data["rol"]} · Jornada: {data["tipo_jornada"]} · RUT: {data["rut"]}',
        )
        return Response(self.get_serializer(nuevo_user).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['patch'], url_path='cambiar-jornada')
    def cambiar_jornada(self, request, pk=None):
        """Update contract work modality (Full-Time, Part-Time, Shifts, etc.) for a staff account."""
        usuario = self.get_object()
        nueva = (request.data.get('tipo_jornada') or '').strip().upper()
        validas = {k for k, _ in PerfilColaborador.MODALIDADES_JORNADA}
        if nueva not in validas:
            return Response({'detail': 'Modalidad de jornada inválida.'}, status=status.HTTP_400_BAD_REQUEST)
        PerfilColaborador.objects.update_or_create(usuario=usuario, defaults={'tipo_jornada': nueva})
        usuario.refresh_from_db()
        registrar_auditoria(
            request,
            categoria='USUARIOS_RRHH',
            nivel='INFO',
            accion=f'Jornada laboral de "{usuario.username}" actualizada a {nueva}',
        )
        return Response(self.get_serializer(usuario).data)

    @action(detail=True, methods=['post'], url_path='toggle-activo')
    def toggle_activo(self, request, pk=None):
        """Enable or disable a non-superuser staff/clinical account."""
        usuario = self.get_object()
        if usuario.is_superuser:
            return Response(
                {'detail': 'No se puede deshabilitar una cuenta Root.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        usuario.is_active = not usuario.is_active
        usuario.save(update_fields=['is_active'])
        if not usuario.is_active:
            Token.objects.filter(user=usuario).delete()
            PerfilColaborador.objects.filter(usuario=usuario).update(ultima_actividad=None)
        registrar_auditoria(
            request,
            categoria='USUARIOS_RRHH',
            nivel='ADVERTENCIA' if not usuario.is_active else 'INFO',
            accion=f'Cuenta "{usuario.username}" {"habilitada" if usuario.is_active else "deshabilitada"}',
        )
        return Response(self.get_serializer(usuario).data)

    @action(detail=False, methods=['get'], permission_classes=[IsAuthenticated])
    def perfil(self, request):
        serializer = self.get_serializer(request.user)
        return Response(serializer.data)


@api_view(['POST'])
@permission_classes([AllowAny])
def api_login(request):
    """Issue a DRF token for decoupled frontend clients with brute-force lockout protection."""
    username = (request.data.get('username') or '').strip()
    password = request.data.get('password') or ''
    key = _login_key(request, username)

    espera = _login_bloqueado_segundos(key)
    if espera > 0:
        registrar_auditoria(
            request,
            username_intentado=username,
            categoria='AUTENTICACION',
            nivel='CRITICO',
            accion='Intento de login durante bloqueo anti fuerza bruta',
            detalle=f'Tiempo restante de bloqueo: {espera}s',
        )
        return Response(
            {
                'detail': f'Demasiados intentos fallidos. Cuenta bloqueada temporalmente por {espera} segundos.',
                'retry_after_seconds': espera,
            },
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )

    user = authenticate(request, username=username, password=password)
    if user is None or not user.is_active:
        intentos = _registrar_fallo_login(key)
        restantes = max(0, LOGIN_MAX_ATTEMPTS - intentos)
        registrar_auditoria(
            request,
            username_intentado=username,
            categoria='AUTENTICACION',
            nivel='CRITICO' if restantes == 0 else 'ADVERTENCIA',
            accion='Credenciales inválidas en inicio de sesión',
            detalle=f'Intento {intentos}/{LOGIN_MAX_ATTEMPTS} · Restantes: {restantes}',
        )
        if restantes == 0:
            return Response(
                {
                    'detail': f'Alcanzaste el límite de {LOGIN_MAX_ATTEMPTS} intentos fallidos. Reintenta en {LOGIN_LOCKOUT_SECONDS} segundos.',
                    'retry_after_seconds': LOGIN_LOCKOUT_SECONDS,
                },
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )
        return Response(
            {'detail': f'Credenciales inválidas. Te quedan {restantes} intento(s) antes del bloqueo temporal.'},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    _limpiar_fallos_login(key)
    cfg_2fa = getattr(user, 'config_2fa', None)
    if cfg_2fa is not None and cfg_2fa.habilitado:
        codigo_2fa = (request.data.get('codigo_2fa') or '').strip()
        if not codigo_2fa:
            return Response(
                {
                    'requires_2fa': True,
                    'detail': 'Cuenta protegida con Segundo Factor (2FA). Ingresa el PIN de 6 dígitos de tu autenticador.',
                },
                status=status.HTTP_202_ACCEPTED,
            )
        ok_2fa, paso_usado = verificar_totp(cfg_2fa.secreto_base32, codigo_2fa, cfg_2fa.ultimo_paso_totp)
        if not ok_2fa:
            registrar_auditoria(
                request,
                usuario=user,
                categoria='AUTENTICACION',
                nivel='ADVERTENCIA',
                accion=f'Código 2FA inválido o reutilizado ({user.username})',
            )
            return Response(
                {'detail': 'Código 2FA de 6 dígitos inválido o expirado. Verifica tu app autenticadora.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        cfg_2fa.ultimo_paso_totp = paso_usado
        cfg_2fa.save(update_fields=['ultimo_paso_totp', 'actualizado_en'])

    ttl_hours = int(getattr(settings, 'TOKEN_TTL_HOURS', 12) or 12)
    token, created = Token.objects.get_or_create(user=user)
    if not created and ttl_hours > 0 and token.created < timezone.now() - timedelta(hours=ttl_hours):
        token.delete()
        token = Token.objects.create(user=user)
    PerfilColaborador.objects.update_or_create(
        usuario=user,
        defaults={'ultima_actividad': timezone.now()},
    )
    user.refresh_from_db()
    registrar_auditoria(
        request,
        usuario=user,
        categoria='AUTENTICACION',
        nivel='INFO',
        accion=f'Inicio de sesión exitoso ({user.username})',
        detalle='Rol Root' if user.is_superuser else 'Rol Equipo Clínico',
    )
    return Response({'token': token.key, 'user': UsuarioSerializer(user).data, 'token_ttl_hours': ttl_hours})


class NovedadPersonalViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """Root-only endpoint for attendance, medical leave, vacation, resignation, and termination logs."""

    queryset = NovedadPersonal.objects.select_related('usuario', 'registrado_por').all()
    serializer_class = NovedadPersonalSerializer
    permission_classes = [EsRootPermission]

    def perform_create(self, serializer):
        novedad = serializer.save(registrado_por=self.request.user)
        if novedad.tipo in ('RENUNCIA', 'DESPIDO'):
            Token.objects.filter(user=novedad.usuario).delete()
        registrar_auditoria(
            self.request,
            categoria='USUARIOS_RRHH',
            nivel='ADVERTENCIA' if novedad.tipo in ('RENUNCIA', 'DESPIDO', 'FALTA') else 'INFO',
            accion=f'Novedad laboral {novedad.get_tipo_display()} — {novedad.usuario.username}',
            detalle=f'{novedad.fecha_inicio} {novedad.hora_inicio} · {novedad.observaciones}',
        )


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def api_logout(request):
    """Revoke the active DRF token for the authenticated user."""
    registrar_auditoria(
        request,
        usuario=request.user,
        categoria='AUTENTICACION',
        nivel='INFO',
        accion=f'Cierre de sesión ({request.user.username})',
    )
    Token.objects.filter(user=request.user).delete()
    PerfilColaborador.objects.filter(usuario=request.user).update(ultima_actividad=None)
    return Response({'detail': 'Sesión cerrada correctamente.'})
