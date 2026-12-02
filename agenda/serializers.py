from rest_framework import serializers

from .models import (
    CanilHospitalizacion,
    CitaMedica,
    ConsentimientoQuirurgico,
    FichaClinica,
    Hospitalizacion,
    RecordatorioVacuna,
    Veterinario,
)


class VeterinarioSerializer(serializers.ModelSerializer):
    class Meta:
        model = Veterinario
        fields = '__all__'


class CitaMedicaSerializer(serializers.ModelSerializer):
    mascota_nombre = serializers.CharField(source='mascota.nombre', read_only=True)
    veterinario_nombre = serializers.CharField(source='veterinario.nombre', read_only=True)
    tutor_nombre = serializers.CharField(source='mascota.tutor.nombre_completo', read_only=True)
    tutor_telefono = serializers.CharField(source='mascota.tutor.telefono', read_only=True)

    class Meta:
        model = CitaMedica
        fields = '__all__'


class FichaClinicaSerializer(serializers.ModelSerializer):
    mascota_nombre = serializers.CharField(source='mascota.nombre', read_only=True)
    veterinario_nombre = serializers.CharField(source='veterinario.nombre', read_only=True)
    lote_fefo_info = serializers.CharField(source='medicamento_fefo.codigo_lote', read_only=True)

    class Meta:
        model = FichaClinica
        fields = '__all__'


class RecordatorioVacunaSerializer(serializers.ModelSerializer):
    mascota_nombre = serializers.CharField(source='mascota.nombre', read_only=True)
    tutor_nombre = serializers.CharField(source='mascota.tutor.nombre_completo', read_only=True)
    tutor_telefono = serializers.CharField(source='mascota.tutor.telefono', read_only=True)
    estado_asistencia = serializers.ReadOnlyField()

    class Meta:
        model = RecordatorioVacuna
        fields = '__all__'


class HospitalizacionSerializer(serializers.ModelSerializer):
    canil_codigo = serializers.CharField(source='canil.codigo', read_only=True)
    canil_nombre = serializers.CharField(source='canil.nombre', read_only=True)
    canil_zona = serializers.CharField(source='canil.zona', read_only=True)
    mascota_nombre = serializers.CharField(source='mascota.nombre', read_only=True)
    mascota_especie = serializers.CharField(source='mascota.especie', read_only=True)
    tutor_nombre = serializers.CharField(source='mascota.tutor.nombre_completo', read_only=True)
    tutor_telefono = serializers.CharField(source='mascota.tutor.telefono', read_only=True)
    veterinario_nombre = serializers.CharField(source='veterinario.nombre', read_only=True)

    class Meta:
        model = Hospitalizacion
        fields = '__all__'


class CanilHospitalizacionSerializer(serializers.ModelSerializer):
    zona_display = serializers.CharField(source='get_zona_display', read_only=True)
    estado_display = serializers.CharField(source='get_estado_display', read_only=True)
    internacion_activa = serializers.SerializerMethodField()

    class Meta:
        model = CanilHospitalizacion
        fields = '__all__'

    def get_internacion_activa(self, obj):
        activa = next((h for h in obj.internaciones.all() if h.activa), None)
        if not activa:
            return None
        return {
            'id': activa.id,
            'mascota_id': activa.mascota_id,
            'mascota_nombre': activa.mascota.nombre,
            'veterinario_nombre': activa.veterinario.nombre,
            'motivo_ingreso': activa.motivo_ingreso,
            'protocolo_medicacion': activa.protocolo_medicacion,
            'signos_vitales': activa.signos_vitales,
            'nivel_cuidado': activa.nivel_cuidado,
            'fecha_ingreso': activa.fecha_ingreso.isoformat(),
        }


class ConsentimientoQuirurgicoSerializer(serializers.ModelSerializer):
    mascota_nombre = serializers.CharField(source='mascota.nombre', read_only=True)
    veterinario_nombre = serializers.CharField(source='veterinario.nombre', read_only=True)

    class Meta:
        model = ConsentimientoQuirurgico
        fields = '__all__'
        read_only_fields = ('sha256_sello', 'ip_firmante', 'firmado_en')
