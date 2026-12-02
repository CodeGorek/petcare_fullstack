import base64
from datetime import date, datetime, timedelta
import hashlib

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from nucleo.documentos_qr import generar_consentimiento_pdf_qr, generar_receta_pdf_qr
from nucleo.security import obtener_ip_cliente, registrar_auditoria, validar_firma_imagen
from usuarios.permissions import IsAdminOrReadOnly
from .forms import CitaMedicaForm, FichaClinicaForm, RecordatorioVacunaForm
from .models import (
    CanilHospitalizacion,
    CitaMedica,
    ConsentimientoQuirurgico,
    FichaClinica,
    Hospitalizacion,
    RecordatorioVacuna,
    Veterinario,
)
from .serializers import (
    CanilHospitalizacionSerializer,
    CitaMedicaSerializer,
    ConsentimientoQuirurgicoSerializer,
    FichaClinicaSerializer,
    HospitalizacionSerializer,
    RecordatorioVacunaSerializer,
    VeterinarioSerializer,
)


@login_required
def agenda_citas(request):
    citas = CitaMedica.objects.select_related('mascota', 'mascota__tutor', 'veterinario').all()
    veterinarios = Veterinario.objects.filter(activo=True)
    form = CitaMedicaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Cita agendada correctamente sin conflictos de horario.')
        return redirect('agenda_citas')

    return render(request, 'clinica/agenda_citas.html', {
        'citas': citas,
        'veterinarios': veterinarios,
        'form': form,
    })


@login_required
def editar_cita(request, pk):
    cita = get_object_or_404(CitaMedica, pk=pk)
    form = CitaMedicaForm(request.POST or None, instance=cita)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Cita médica reprogramada/actualizada.')
        return redirect('agenda_citas')
    return render(request, 'clinica/form_generico.html', {'form': form, 'titulo': f'Editar Cita #{cita.id} - {cita.mascota.nombre}'})


@login_required
def cambiar_estado_cita(request, pk, nuevo_estado):
    cita = get_object_or_404(CitaMedica, pk=pk)
    if request.method == 'POST' and nuevo_estado in ('ASISTIO', 'NO_ASISTIO', 'CANCELADA'):
        cita.estado = nuevo_estado
        cita.save(update_fields=['estado'])
        messages.info(request, f'Estado de cita actualizado a: {cita.get_estado_display()}.')
    return redirect('agenda_citas')


def _calcular_disponibilidad(vet_id, fecha_str):
    if not vet_id or not fecha_str:
        return {'bloques': []}

    vet = get_object_or_404(Veterinario, pk=vet_id)
    ocupadas = set(
        CitaMedica.objects.filter(veterinario=vet, fecha=fecha_str)
        .exclude(estado__in=['CANCELADA', 'NO_ASISTIO'])
        .values_list('hora', flat=True)
    )

    bloques = []
    actual = datetime.combine(date.today(), vet.hora_inicio)
    limite = datetime.combine(date.today(), vet.hora_fin)
    while actual < limite:
        hora_bloque = actual.time()
        bloques.append({
            'hora': hora_bloque.strftime('%H:%M'),
            'disponible': hora_bloque not in ocupadas
        })
        actual += timedelta(minutes=30)

    return {
        'veterinario': vet.nombre,
        'especialidad': vet.get_especialidad_display(),
        'bloques': bloques
    }


@login_required
def api_disponibilidad_veterinario(request):
    return JsonResponse(_calcular_disponibilidad(request.GET.get('veterinario_id'), request.GET.get('fecha')))


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def api_disponibilidad_drf(request):
    """Expose veterinarian slot availability for decoupled API clients."""
    return Response(_calcular_disponibilidad(request.GET.get('veterinario_id'), request.GET.get('fecha')))


@login_required
def fichas_clinicas(request):
    fichas = FichaClinica.objects.select_related('mascota', 'mascota__tutor', 'veterinario', 'cita', 'medicamento_fefo').all()
    form = FichaClinicaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        ficha = form.save()
        msg_fefo = f" y se descontaron {ficha.cantidad_dispensada} u. del lote FEFO {ficha.medicamento_fefo.codigo_lote}" if ficha.medicamento_fefo else ""
        messages.success(request, f'Ficha clínica #{ficha.id} emitida{msg_fefo}.')
        return redirect('fichas_clinicas')

    return render(request, 'clinica/fichas_clinicas.html', {'fichas': fichas, 'form': form})


@login_required
def imprimir_ficha_individual(request, pk):
    ficha = get_object_or_404(
        FichaClinica.objects.select_related('mascota', 'mascota__tutor', 'veterinario', 'medicamento_fefo'),
        pk=pk
    )
    return render(request, 'clinica/ficha_print.html', {'f': ficha})


@login_required
def recordatorios_vacunas(request):
    recordatorios = RecordatorioVacuna.objects.select_related('mascota', 'mascota__tutor').all()
    form = RecordatorioVacunaForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        form.save()
        messages.success(request, 'Citatorio de vacuna/examen/control programado.')
        return redirect('recordatorios_vacunas')

    return render(request, 'clinica/recordatorios.html', {'recordatorios': recordatorios, 'form': form})


@login_required
def actualizar_asistencia_recordatorio(request, pk, resultado):
    rec = get_object_or_404(RecordatorioVacuna, pk=pk)
    if request.method == 'POST' and resultado in ('ASISTIO', 'NO_ASISTIO'):
        rec.estado = resultado
        rec.notificado = True
        rec.save()
        if resultado == 'ASISTIO' and rec.tipo == 'VACUNA':
            RecordatorioVacuna.objects.create(
                mascota=rec.mascota,
                tipo='VACUNA',
                nombre_vacuna_control=f"Refuerzo Anual: {rec.nombre_vacuna_control}",
                fecha_programada=date.today() + timedelta(days=365),
                observaciones='Programado automáticamente tras asistencia a vacunación.'
            )
            messages.success(request, 'Asistencia registrada (ASISTIÓ) y refuerzo anual programado automáticamente.')
        elif resultado == 'ASISTIO':
            messages.success(request, f'Asistencia registrada: El paciente ASISTIÓ a {rec.nombre_vacuna_control}.')
        else:
            messages.warning(request, f'Inasistencia registrada: El paciente NO ASISTIÓ a {rec.nombre_vacuna_control}.')
    return redirect('recordatorios_vacunas')


class VeterinarioViewSet(viewsets.ModelViewSet):
    queryset = Veterinario.objects.all()
    serializer_class = VeterinarioSerializer
    permission_classes = [IsAdminOrReadOnly]


class CitaMedicaViewSet(viewsets.ModelViewSet):
    queryset = CitaMedica.objects.select_related('mascota', 'veterinario').all()
    serializer_class = CitaMedicaSerializer
    permission_classes = [IsAuthenticated]


class FichaClinicaViewSet(viewsets.ModelViewSet):
    queryset = FichaClinica.objects.select_related('mascota', 'veterinario', 'medicamento_fefo').all()
    serializer_class = FichaClinicaSerializer
    permission_classes = [IsAuthenticated]

    @action(detail=True, methods=['get'], url_path='receta-pdf')
    def receta_pdf(self, request, pk=None):
        """Download an official QR-stamped prescription PDF for this clinical record."""
        ficha = self.get_object()
        verify_url = request.build_absolute_uri(reverse('api_verificar_documento_qr'))
        pdf_bytes, sha256_hex, filename, _ = generar_receta_pdf_qr(ficha, verify_url)
        registrar_auditoria(
            request,
            categoria='EXPORTACION',
            nivel='INFO',
            accion=f'Receta electrónica QR emitida (Ficha #{ficha.id})',
            detalle=f'Paciente: {ficha.mascota.nombre} · SHA-256: {sha256_hex[:16]}...',
        )
        resp = HttpResponse(pdf_bytes, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{filename}"'
        resp['X-Integrity-SHA256'] = sha256_hex
        return resp


class RecordatorioVacunaViewSet(viewsets.ModelViewSet):
    queryset = RecordatorioVacuna.objects.select_related('mascota').all()
    serializer_class = RecordatorioVacunaSerializer
    permission_classes = [IsAuthenticated]


def asegurar_caniles_iniciales():
    if CanilHospitalizacion.objects.exists():
        return
    semilla = [
        ('CAN-01', 'Canil Mediano 1', 'CANILES', '28.0'),
        ('CAN-02', 'Canil Grande 2', 'CANILES', '50.0'),
        ('CAN-03', 'Canil Recuperación Post-Op', 'CANILES', '35.0'),
        ('GAT-01', 'Gatil Silencioso Superior', 'GATIL', '10.0'),
        ('GAT-02', 'Gatil Silencioso Inferior', 'GATIL', '10.0'),
        ('UCI-01', 'Cámara Oxigenoterapia UCI 1', 'UCI', '30.0'),
        ('UCI-02', 'Monitor Multiparámetro UCI 2', 'UCI', '40.0'),
        ('ISO-01', 'Box Aislamiento Infeccioso', 'AISLAMIENTO', '35.0'),
    ]
    for codigo, nombre, zona, cap in semilla:
        CanilHospitalizacion.objects.get_or_create(
            codigo=codigo,
            defaults={'nombre': nombre, 'zona': zona, 'capacidad_kg': cap, 'estado': 'DISPONIBLE'},
        )


class CanilHospitalizacionViewSet(viewsets.ModelViewSet):
    queryset = CanilHospitalizacion.objects.prefetch_related(
        'internaciones__mascota', 'internaciones__veterinario'
    ).all()
    serializer_class = CanilHospitalizacionSerializer
    permission_classes = [IsAuthenticated]

    def list(self, request, *args, **kwargs):
        asegurar_caniles_iniciales()
        return super().list(request, *args, **kwargs)


class HospitalizacionViewSet(viewsets.ModelViewSet):
    queryset = Hospitalizacion.objects.select_related('canil', 'mascota__tutor', 'veterinario').all()
    serializer_class = HospitalizacionSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        asegurar_caniles_iniciales()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            instancia = serializer.save()
        except DjangoValidationError as exc:
            return Response(exc.message_dict if hasattr(exc, 'message_dict') else {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        registrar_auditoria(
            request,
            categoria='USUARIOS_RRHH',
            nivel='INFO',
            accion=f'Ingreso hospitalario registrado: {instancia.mascota.nombre} en {instancia.canil.codigo}',
            detalle=f'Nivel: {instancia.nivel_cuidado} · Motivo: {instancia.motivo_ingreso}',
        )
        return Response(self.get_serializer(instancia).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['post'], url_path='dar-alta')
    def dar_alta(self, request, pk=None):
        """Discharge an hospitalized pet and immediately release its kennel."""
        hosp = self.get_object()
        if not hosp.activa:
            return Response({'detail': 'Esta internación ya registra alta médica.'}, status=status.HTTP_400_BAD_REQUEST)
        hosp.activa = False
        hosp.fecha_alta = timezone.now()
        hosp.indicaciones_alta = (request.data.get('indicaciones_alta') or 'Alta médica con control ambulatorio.').strip()[:1200]
        hosp.save()
        registrar_auditoria(
            request,
            categoria='USUARIOS_RRHH',
            nivel='INFO',
            accion=f'Alta médica hospitalaria otorgada: {hosp.mascota.nombre} (Canil {hosp.canil.codigo} liberado)',
            detalle=hosp.indicaciones_alta[:200],
        )
        return Response(self.get_serializer(hosp).data)


class ConsentimientoQuirurgicoViewSet(viewsets.ModelViewSet):
    queryset = ConsentimientoQuirurgico.objects.select_related('mascota__tutor', 'veterinario').all()
    serializer_class = ConsentimientoQuirurgicoSerializer
    permission_classes = [IsAuthenticated]

    def create(self, request, *args, **kwargs):
        firma_b64 = str(request.data.get('firma_base64') or '').strip()
        if not firma_b64.startswith('data:image/png;base64,'):
            return Response(
                {'detail': 'El tutor debe estampar su firma manuscrita en el panel digital (PNG).'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            raw_png = base64.b64decode(firma_b64.split(',', 1)[1], validate=True)
        except Exception:
            return Response({'detail': 'Formato Base64 de firma digital inválido.'}, status=status.HTTP_400_BAD_REQUEST)

        if len(raw_png) > 1024 * 1024:
            return Response({'detail': 'La imagen de firma supera el tamaño máximo (1 MB).'}, status=status.HTTP_400_BAD_REQUEST)
        firma_ok, motivo = validar_firma_imagen(raw_png, '.png')
        if not firma_ok:
            return Response({'detail': motivo}, status=status.HTTP_400_BAD_REQUEST)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        rut_norm = str(serializer.validated_data['rut_firmante']).upper().replace('.', '').replace(' ', '')
        semilla_hash = (
            f"{rut_norm}|{serializer.validated_data['nombre_firmante']}|"
            f"mascota:{serializer.validated_data['mascota'].pk}|"
            f"proc:{serializer.validated_data['procedimiento']}|"
            f"sig:{hashlib.sha256(raw_png).hexdigest()}"
        )
        sello = hashlib.sha256(semilla_hash.encode('utf-8')).hexdigest()

        try:
            instancia = serializer.save(
                rut_firmante=rut_norm,
                sha256_sello=sello,
                ip_firmante=obtener_ip_cliente(request),
            )
        except DjangoValidationError as exc:
            return Response(exc.message_dict if hasattr(exc, 'message_dict') else {'detail': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        registrar_auditoria(
            request,
            categoria='EXPORTACION',
            nivel='INFO',
            accion=f'Consentimiento quirúrgico firmado digitalmente (#CON-{instancia.id:05d})',
            detalle=f'Paciente: {instancia.mascota.nombre} · Firmante: {instancia.nombre_firmante} ({instancia.rut_firmante})',
        )
        return Response(self.get_serializer(instancia).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['get'], url_path='pdf')
    def descargar_acta_pdf(self, request, pk=None):
        """Download the sealed surgical consent PDF embedding the handwritten signature and QR code."""
        consentimiento = self.get_object()
        verify_url = request.build_absolute_uri(reverse('api_verificar_documento_qr'))
        pdf_bytes, sha256_hex, filename, _ = generar_consentimiento_pdf_qr(consentimiento, verify_url)
        resp = HttpResponse(pdf_bytes, content_type='application/pdf')
        resp['Content-Disposition'] = f'attachment; filename="{filename}"'
        resp['X-Integrity-SHA256'] = sha256_hex
        return resp

