from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import FileResponse, Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from agenda.models import CitaMedica, FichaClinica, RecordatorioVacuna
from farmacia.models import LoteMedicamento
from farmacia.services import asegurar_catalogo_fefo_inicial
from nucleo.importador_excel import generar_plantilla_excel, importar_desde_excel
from nucleo.models import Configuracion2FA, DocumentoClinicoPDF, RegistroAuditoria
from nucleo.reportes import (
    MODULOS_SOLO_ADMIN,
    MODULOS_VALIDOS,
    generar_excel_profesional,
    generar_pdf_profesional,
)
from nucleo.security import limpiar_ruta_auditoria, registrar_auditoria, validar_y_extraer_pdf
from nucleo.totp import (
    construir_otpauth_uri,
    generar_qr_svg_data_uri,
    generar_secreto_base32,
    verificar_documento_qr,
    verificar_totp,
)
from pacientes.models import Mascota, Tutor
from usuarios.permissions import EsRootPermission


@login_required
def dashboard(request):
    asegurar_catalogo_fefo_inicial()
    hoy = date.today()
    citas_hoy = (
        CitaMedica.objects.filter(fecha=hoy)
        .select_related('mascota', 'mascota__tutor', 'veterinario')
        .order_by('hora')
    )
    recordatorios_todos = (
        RecordatorioVacuna.objects.select_related('mascota', 'mascota__tutor')
        .filter(mascota__activo=True)
        .order_by('fecha_programada', 'hora_programada')
    )
    lotes_alerta_fefo = LoteMedicamento.objects.filter(
        activo=True, fecha_vencimiento__lte=hoy + timedelta(days=45)
    ).order_by('fecha_vencimiento')
    lotes_inventario = LoteMedicamento.objects.filter(activo=True).order_by('fecha_vencimiento')[:8]

    context = {
        'total_tutores': Tutor.objects.filter(activo=True).count(),
        'total_mascotas': Mascota.objects.filter(activo=True).count(),
        'citas_hoy_count': citas_hoy.count(),
        'citas_hoy': citas_hoy,
        'recordatorios_agenda': recordatorios_todos[:6],
        'lotes_alerta_fefo': lotes_alerta_fefo,
        'lotes_inventario': lotes_inventario,
        'ultimas_fichas': FichaClinica.objects.select_related(
            'mascota', 'veterinario', 'cita', 'medicamento_fefo'
        )[:5],
    }
    return render(request, 'clinica/dashboard.html', context)


def _metricas_payload():
    especies = list(Mascota.objects.filter(activo=True).values('especie').annotate(total=Count('id')))
    estados_citas = list(CitaMedica.objects.values('estado').annotate(total=Count('id')))
    return {
        'resumen': {
            'tutores_activos': Tutor.objects.filter(activo=True).count(),
            'mascotas_activas': Mascota.objects.filter(activo=True).count(),
            'citas_hoy': CitaMedica.objects.filter(fecha=date.today()).count(),
            'lotes_por_vencer': LoteMedicamento.objects.filter(
                activo=True, fecha_vencimiento__lte=date.today() + timedelta(days=45)
            ).count(),
        },
        'especies': especies,
        'estados_citas': estados_citas,
    }


@login_required
def api_metricas_dashboard(request):
    return JsonResponse(_metricas_payload())


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_metricas_drf(request):
    """Expose clinical dashboard metrics to token-authenticated frontend clients."""
    return Response(_metricas_payload())


def health_check(request):
    """Lightweight health probe for API Gateway, load balancers, and EC2 checks."""
    return JsonResponse({
        'status': 'ok',
        'service': 'petcare-backend',
        'modules': ['nucleo', 'usuarios', 'pacientes', 'agenda', 'farmacia', 'cobros'],
    })


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_exportar_excel(request):
    """Export clinical or administrative datasets into a professionally styled .xlsx workbook."""
    modulo = (request.query_params.get('modulo') or 'consolidado').strip().lower()
    if modulo not in MODULOS_VALIDOS:
        return Response(
            {'detail': f'Módulo "{modulo}" inválido para exportación.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if modulo in MODULOS_SOLO_ADMIN and not request.user.is_superuser:
        registrar_auditoria(
            request,
            categoria='EXPORTACION',
            nivel='ADVERTENCIA',
            accion=f'Intento denegado de exportar Excel sensible ({modulo})',
            detalle='Usuario sin privilegios de Administrador Root',
        )
        return Response(
            {'detail': 'Solo el Administrador Root puede exportar reportes financieros, de personal o de auditoría.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    contenido, sha256_hex, filename = generar_excel_profesional(modulo, request.user)
    registrar_auditoria(
        request,
        categoria='EXPORTACION',
        nivel='INFO',
        accion=f'Exportación oficial a Excel ({modulo})',
        detalle=f'Archivo: {filename} · Integridad SHA-256: {sha256_hex[:16]}...',
    )
    resp = HttpResponse(
        contenido,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    resp['X-Integrity-SHA256'] = sha256_hex
    return resp


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_exportar_pdf(request):
    """Export clinical or administrative datasets into a professionally formatted A4 PDF report."""
    modulo = (request.query_params.get('modulo') or 'consolidado').strip().lower()
    if modulo not in MODULOS_VALIDOS:
        return Response(
            {'detail': f'Módulo "{modulo}" inválido para exportación PDF.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    if modulo in MODULOS_SOLO_ADMIN and not request.user.is_superuser:
        registrar_auditoria(
            request,
            categoria='EXPORTACION',
            nivel='ADVERTENCIA',
            accion=f'Intento denegado de exportar PDF sensible ({modulo})',
            detalle='Usuario sin privilegios de Administrador Root',
        )
        return Response(
            {'detail': 'Solo el Administrador Root puede exportar reportes financieros, de personal o de auditoría.'},
            status=status.HTTP_403_FORBIDDEN,
        )

    contenido, sha256_hex, filename = generar_pdf_profesional(modulo, request.user)
    registrar_auditoria(
        request,
        categoria='EXPORTACION',
        nivel='INFO',
        accion=f'Exportación oficial a PDF ({modulo})',
        detalle=f'Archivo: {filename} · Integridad SHA-256: {sha256_hex[:16]}...',
    )
    resp = HttpResponse(contenido, content_type='application/pdf')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    resp['X-Integrity-SHA256'] = sha256_hex
    return resp


def _serializar_doc_pdf(doc):
    return {
        'id': doc.id,
        'titulo': doc.titulo,
        'nombre_original': doc.nombre_original,
        'mascota': doc.mascota_id,
        'mascota_nombre': doc.mascota.nombre if doc.mascota_id else 'General / Clínica',
        'subido_por_username': doc.subido_por.username if doc.subido_por_id else 'sistema',
        'paginas': doc.paginas,
        'tamano_bytes': doc.tamano_bytes,
        'sha256_hash': doc.sha256_hash,
        'escaneo_seguridad': doc.escaneo_seguridad,
        'texto_extraido': doc.texto_extraido,
        'creado_en': doc.creado_en.isoformat(),
        'url_descarga': reverse('api_descargar_pdf', args=[doc.id]),
    }


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_listar_documentos_pdf(request):
    """List verified clinical PDF documents attached to patients or general clinic records."""
    qs = DocumentoClinicoPDF.objects.select_related('mascota', 'subido_por').all()
    mascota_id = request.query_params.get('mascota')
    if mascota_id and str(mascota_id).isdigit():
        qs = qs.filter(mascota_id=int(mascota_id))
    return Response([_serializar_doc_pdf(d) for d in qs[:60]])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def api_importar_pdf(request):
    """Import, scan for active script threats, extract text, and store a clinical PDF document."""
    archivo = request.FILES.get('archivo')
    if not archivo:
        return Response({'detail': 'Debes seleccionar un archivo .pdf para importar.'}, status=status.HTTP_400_BAD_REQUEST)

    nombre_orig = Path(archivo.name).name[:180]
    if Path(nombre_orig).suffix.lower() != '.pdf':
        return Response({'detail': 'Solo se admiten archivos con extensión .pdf.'}, status=status.HTTP_400_BAD_REQUEST)

    data = archivo.read()
    es_valido, error_msg, info_pdf = validar_y_extraer_pdf(data, max_mb=10)
    if not es_valido:
        registrar_auditoria(
            request,
            categoria='UPLOAD_SEGURIDAD',
            nivel='CRITICO',
            accion='Importación de PDF bloqueada por validación de seguridad',
            detalle=f'Archivo: {nombre_orig} · Motivo: {error_msg}',
        )
        return Response({'detail': error_msg}, status=status.HTTP_400_BAD_REQUEST)

    mascota = None
    mascota_id = (request.data.get('mascota_id') or '').strip()
    if mascota_id:
        if not mascota_id.isdigit():
            return Response({'detail': 'Identificador de paciente inválido.'}, status=status.HTTP_400_BAD_REQUEST)
        mascota = get_object_or_404(Mascota, pk=int(mascota_id))

    titulo = (request.data.get('titulo') or '').strip() or Path(nombre_orig).stem.replace('_', ' ').strip()[:150] or 'Documento Clínico PDF'
    carpeta = Path(settings.MEDIA_ROOT) / 'documentos_pdf'
    carpeta.mkdir(parents=True, exist_ok=True)
    nombre_seguro = f'pdf_{uuid4().hex}.pdf'
    (carpeta / nombre_seguro).write_bytes(data)

    doc = DocumentoClinicoPDF.objects.create(
        mascota=mascota,
        subido_por=request.user,
        titulo=titulo[:160],
        nombre_original=nombre_orig,
        archivo_local=nombre_seguro,
        paginas=info_pdf['paginas'],
        tamano_bytes=info_pdf['tamano_bytes'],
        sha256_hash=info_pdf['sha256_hash'],
        escaneo_seguridad=info_pdf['escaneo_seguridad'],
        texto_extraido=info_pdf['texto_extraido'],
    )

    anexar = str(request.data.get('anexar_observaciones') or '').lower() in ('1', 'true', 'yes', 'on')
    if mascota and anexar and info_pdf['texto_extraido']:
        extracto = info_pdf['texto_extraido'][:350].replace('\n', ' ').strip()
        nota = f'[PDF Importado {date.today().isoformat()}: {titulo}] {extracto}'
        actual = (mascota.alergias_conocidas or '').strip()
        mascota.alergias_conocidas = f'{actual}\n{nota}'.strip()[:2000]
        mascota.save(update_fields=['alergias_conocidas'])

    registrar_auditoria(
        request,
        categoria='IMPORTACION_PDF',
        nivel='INFO',
        accion=f'PDF clínico importado y verificado: "{doc.titulo}"',
        detalle=f'Páginas: {doc.paginas} · SHA-256: {doc.sha256_hash[:16]}... · Paciente: {mascota.nombre if mascota else "General"}',
    )
    return Response(_serializar_doc_pdf(doc), status=status.HTTP_201_CREATED)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_descargar_pdf(request, pk: int):
    """Download a previously verified and imported clinical PDF document."""
    doc = get_object_or_404(DocumentoClinicoPDF, pk=pk)
    ruta_archivo = Path(settings.MEDIA_ROOT) / 'documentos_pdf' / Path(doc.archivo_local).name
    if not ruta_archivo.exists():
        raise Http404('El archivo PDF solicitado no se encuentra en el almacenamiento.')
    resp = FileResponse(open(ruta_archivo, 'rb'), content_type='application/pdf')
    safe_dl = Path(doc.nombre_original).name.replace('"', '') or f'documento_{doc.pk}.pdf'
    resp['Content-Disposition'] = f'attachment; filename="{safe_dl}"'
    return resp


@api_view(['GET'])
@permission_classes([EsRootPermission])
def api_seguridad_estado(request):
    """Return active security controls posture and recent audit trail exclusively for Admin Root."""
    total_eventos = RegistroAuditoria.objects.count()
    criticos = RegistroAuditoria.objects.filter(nivel='CRITICO').count()
    rutas_404 = RegistroAuditoria.objects.filter(categoria__in=['RUTA_404', 'WAF_ALERTA']).count()
    fallos_login = RegistroAuditoria.objects.filter(
        categoria='AUTENTICACION', nivel__in=['ADVERTENCIA', 'CRITICO']
    ).count()
    exportaciones = RegistroAuditoria.objects.filter(categoria='EXPORTACION').count()
    pdfs_importados = DocumentoClinicoPDF.objects.count()

    eventos = [
        {
            'id': e.id,
            'creado_en': e.creado_en.isoformat(),
            'nivel': e.nivel,
            'categoria': e.categoria,
            'categoria_display': e.get_categoria_display(),
            'actor': e.usuario.username if e.usuario_id else (e.username_intentado or 'anónimo'),
            'ip_origen': e.ip_origen or '—',
            'ruta': e.ruta or '—',
            'accion': e.accion,
            'detalle': e.detalle,
        }
        for e in RegistroAuditoria.objects.select_related('usuario')[:80]
    ]

    controles = [
        {
            'nombre': 'Rutas Ofuscadas con Hash Dinámico SHA-256',
            'estado': 'ACTIVO',
            'descripcion': 'Cada módulo genera un hash efímero por sesión y rol; escribir rutas en el navegador dispara vista 404.',
        },
        {
            'nombre': 'Vista Estricta de Error 404 (Frontend SPA + API + Django)',
            'estado': 'ACTIVO',
            'descripcion': 'Cualquier URL inexistente o manipulada responde HTTP 404 sin filtrar rutas internas.',
        },
        {
            'nombre': 'Cabeceras de Defensa HTTP (CSP, XFO, Nosniff, No-Store)',
            'estado': 'ACTIVO',
            'descripcion': 'Content-Security-Policy, X-Frame-Options DENY, Permissions-Policy y anti-caché clínico.',
        },
        {
            'nombre': 'Protección Anti Fuerza Bruta + Expiración de Tokens',
            'estado': 'ACTIVO',
            'descripcion': f'Bloqueo tras 5 intentos fallidos y expiración automática de tokens a las {getattr(settings, "TOKEN_TTL_HOURS", 12)} h.',
        },
        {
            'nombre': 'Inspección Binaria Magic-Bytes y Escaneo Antimalware PDF',
            'estado': 'ACTIVO',
            'descripcion': 'Verifica firmas reales PNG/JPEG/WebP/PDF y bloquea scripts embebidos (/JavaScript, /Launch).',
        },
        {
            'nombre': 'Rate Limiting + Mini-WAF de Rutas Sospechosas',
            'estado': 'ACTIVO',
            'descripcion': f'Límite de {getattr(settings, "RATE_LIMIT_PER_MIN", 120)} req/min por IP y bloqueo de /.env, /.git, /wp-admin.',
        },
    ]

    return Response({
        'resumen': {
            'total_eventos': total_eventos,
            'alertas_criticas': criticos,
            'rutas_404_bloqueadas': rutas_404,
            'intentos_login_fallidos': fallos_login,
            'exportaciones_oficiales': exportaciones,
            'pdfs_verificados': pdfs_importados,
            'token_ttl_hours': int(getattr(settings, 'TOKEN_TTL_HOURS', 12) or 12),
            'rate_limit_per_min': int(getattr(settings, 'RATE_LIMIT_PER_MIN', 120) or 0),
            'totp_2fa_activo': bool(getattr(getattr(request.user, 'config_2fa', None), 'habilitado', False)),
        },
        'controles': controles,
        'auditoria': eventos,
    })


@api_view(['GET'])
@permission_classes([AllowAny])
def api_verificar_documento_qr(request):
    """Publicly verify a QR-signed clinical document without exposing private tutor data."""
    codigo = (request.query_params.get('codigo') or '').strip()
    datos = verificar_documento_qr(codigo)
    if not datos:
        return Response(
            {
                'valido': False,
                'detail': 'El código QR consultado no es válido o fue alterado.',
            },
            status=status.HTTP_400_BAD_REQUEST,
        )
    return Response({
        'valido': True,
        'clinica': 'PetCare Cloud — Suite Clínica Veterinaria',
        'documento': datos,
    })


@api_view(['GET'])
@permission_classes([EsRootPermission])
def api_2fa_estado(request):
    cfg = getattr(request.user, 'config_2fa', None)
    habilitado = bool(cfg and cfg.habilitado)
    secreto_mask = f'••••••{cfg.secreto_base32[-4:]}' if (cfg and cfg.secreto_base32) else ''
    return Response({
        'habilitado': habilitado,
        'configurado': bool(cfg),
        'secreto_enmascarado': secreto_mask,
    })


@api_view(['POST'])
@permission_classes([EsRootPermission])
def api_2fa_configurar(request):
    """Provision or rotate a Base32 TOTP secret and return an inline QR SVG for Authenticator apps."""
    cfg = getattr(request.user, 'config_2fa', None)
    if cfg and cfg.habilitado:
        return Response(
            {'detail': 'El Segundo Factor (2FA) ya está activo. Desactívalo primero si deseas rotar la llave.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    secreto = generar_secreto_base32()
    Configuracion2FA.objects.update_or_create(
        usuario=request.user,
        defaults={'secreto_base32': secreto, 'habilitado': False, 'ultimo_paso_totp': 0},
    )
    uri = construir_otpauth_uri(request.user.username, secreto)
    qr_svg = generar_qr_svg_data_uri(uri)
    return Response({
        'habilitado': False,
        'secreto_base32': secreto,
        'otpauth_uri': uri,
        'qr_svg_data_uri': qr_svg,
    })


@api_view(['POST'])
@permission_classes([EsRootPermission])
def api_2fa_activar(request):
    """Confirm a 6-digit TOTP code from the user's Authenticator app and enable 2FA on Root login."""
    cfg = getattr(request.user, 'config_2fa', None)
    if not cfg or not cfg.secreto_base32:
        return Response({'detail': 'Primero genera la clave QR 2FA.'}, status=status.HTTP_400_BAD_REQUEST)
    codigo = (request.data.get('codigo') or '').strip()
    ok, paso = verificar_totp(cfg.secreto_base32, codigo, 0)
    if not ok:
        return Response(
            {'detail': 'Código de 6 dígitos incorrecto. Escanea el QR en Google/Microsoft Authenticator e inténtalo de nuevo.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    cfg.habilitado = True
    cfg.ultimo_paso_totp = paso
    cfg.save(update_fields=['habilitado', 'ultimo_paso_totp', 'actualizado_en'])
    registrar_auditoria(
        request,
        categoria='AUTENTICACION',
        nivel='INFO',
        accion=f'Segundo Factor 2FA TOTP activado en cuenta Root ({request.user.username})',
    )
    return Response({'habilitado': True, 'detail': 'Segundo Factor (2FA TOTP) activado correctamente.'})


@api_view(['POST'])
@permission_classes([EsRootPermission])
def api_2fa_desactivar(request):
    """Disable 2FA after validating either the current 6-digit TOTP code or the Root password."""
    cfg = getattr(request.user, 'config_2fa', None)
    if not cfg or not cfg.habilitado:
        return Response({'habilitado': False})
    codigo = (request.data.get('codigo') or '').strip()
    password = request.data.get('password') or ''
    ok_totp, _ = verificar_totp(cfg.secreto_base32, codigo, 0) if codigo else (False, 0)
    ok_pwd = bool(password and request.user.check_password(password))
    if not (ok_totp or ok_pwd):
        return Response(
            {'detail': 'Ingresa un código 2FA válido o tu contraseña actual para desactivar 2FA.'},
            status=status.HTTP_400_BAD_REQUEST,
        )
    cfg.habilitado = False
    cfg.ultimo_paso_totp = 0
    cfg.save(update_fields=['habilitado', 'ultimo_paso_totp', 'actualizado_en'])
    registrar_auditoria(
        request,
        categoria='AUTENTICACION',
        nivel='ADVERTENCIA',
        accion=f'Segundo Factor 2FA TOTP desactivado ({request.user.username})',
    )
    return Response({'habilitado': False, 'detail': 'Segundo Factor 2FA desactivado.'})


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_plantilla_excel(request):
    """Download an official .xlsx template for bulk pharmacy FEFO or patient/tutor import."""
    tipo = (request.query_params.get('tipo') or 'farmacia').strip().lower()
    try:
        contenido, filename = generar_plantilla_excel(tipo)
    except ValueError as exc:
        return Response({'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
    resp = HttpResponse(
        contenido,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


@api_view(['POST'])
@permission_classes([IsAuthenticated])
@parser_classes([MultiPartParser, FormParser])
def api_importar_excel(request):
    """Validate and bulk-import pharmacy FEFO batches or patients/tutors from an .xlsx file."""
    tipo = (request.data.get('tipo') or 'farmacia').strip().lower()
    archivo = request.FILES.get('archivo')
    if not archivo:
        return Response({'detail': 'Selecciona un archivo Excel (.xlsx) para importar.'}, status=status.HTTP_400_BAD_REQUEST)
    if Path(archivo.name).suffix.lower() != '.xlsx':
        return Response({'detail': 'Solo se aceptan libros Excel modernos con extensión .xlsx.'}, status=status.HTTP_400_BAD_REQUEST)

    ok, err_msg, resultado = importar_desde_excel(archivo.read(), tipo)
    if not ok:
        registrar_auditoria(
            request,
            categoria='UPLOAD_SEGURIDAD',
            nivel='ADVERTENCIA',
            accion=f'Importación masiva Excel rechazada ({tipo})',
            detalle=err_msg,
        )
        return Response({'detail': err_msg}, status=status.HTTP_400_BAD_REQUEST)

    registrar_auditoria(
        request,
        categoria='EXPORTACION',
        nivel='INFO',
        accion=f'Carga masiva Excel ejecutada ({tipo})',
        detalle=f"Creados: {resultado['creados']} · Actualizados: {resultado['actualizados']} · Errores: {len(resultado['errores'])}",
    )
    return Response(resultado, status=status.HTTP_200_OK)



@api_view(['POST'])
@permission_classes([AllowAny])
@parser_classes([JSONParser])
def api_registrar_404_frontend(request):
    """Log blocked URL manipulation or nonexistent domain paths detected by the React SPA."""
    ruta_intentada = limpiar_ruta_auditoria(request.data.get('ruta') or '')
    motivo = str(request.data.get('motivo') or 'Ruta directa no autorizada o inexistente')[:160]
    if ruta_intentada:
        registrar_auditoria(
            request,
            categoria='RUTA_404',
            nivel='ADVERTENCIA',
            accion='Intento de navegación por URL bloqueado (Vista 404)',
            detalle=motivo,
            ruta=ruta_intentada,
        )
    return Response({'registrado': True}, status=status.HTTP_201_CREATED)


def api_404_view(request, ruta_api_invalida=''):
    """Return a clean JSON 404 payload for any unknown /api/* route without leaking URL patterns."""
    ruta_limpia = limpiar_ruta_auditoria(request.path)
    registrar_auditoria(
        request,
        categoria='RUTA_404',
        nivel='ADVERTENCIA',
        accion='Consulta a endpoint API inexistente (404)',
        ruta=ruta_limpia,
    )
    return JsonResponse(
        {
            'detail': 'Ruta de API no encontrada (Error 404). Verifica el endpoint solicitado.',
            'codigo': 'ERR_API_404',
            'ruta': ruta_limpia,
        },
        status=404,
    )


def error_404_view(request, exception=None, ruta_invalida=None):
    ruta_limpia = limpiar_ruta_auditoria(ruta_invalida or request.path)
    if request.path.startswith('/api/'):
        return api_404_view(request, ruta_limpia)
    registrar_auditoria(
        request,
        categoria='RUTA_404',
        nivel='ADVERTENCIA',
        accion='Acceso a ruta web inexistente (Error 404)',
        ruta=f'/{ruta_limpia.lstrip("/")}',
    )
    return render(
        request,
        '404.html',
        {'ruta_solicitada': ruta_limpia.lstrip('/')},
        status=404,
    )


def error_403_view(request, exception=None):
    registrar_auditoria(
        request,
        categoria='AUTENTICACION',
        nivel='ADVERTENCIA',
        accion='Acceso denegado (Error 403)',
    )
    return render(request, '403.html', status=403)
