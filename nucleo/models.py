from django.contrib.auth.models import User
from django.db import models


class RegistroAuditoria(models.Model):
    CATEGORIAS = [
        ('AUTENTICACION', 'Autenticación y Sesiones'),
        ('RUTA_404', 'Ruta 404 / Navegación Bloqueada'),
        ('WAF_ALERTA', 'Sondeo o Ruta Sospechosa'),
        ('UPLOAD_SEGURIDAD', 'Validación Binaria de Archivos'),
        ('USUARIOS_RRHH', 'Gestión de Usuarios y Personal'),
        ('EXPORTACION', 'Exportación Oficial Excel / PDF'),
        ('IMPORTACION_PDF', 'Importación de Documento PDF'),
        ('FINANZAS', 'Servicios, Cobros y Webpay'),
    ]
    NIVELES = [
        ('INFO', 'Informativo'),
        ('ADVERTENCIA', 'Advertencia'),
        ('CRITICO', 'Crítico'),
    ]

    usuario = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='eventos_auditoria',
    )
    username_intentado = models.CharField(max_length=150, blank=True)
    categoria = models.CharField(max_length=24, choices=CATEGORIAS, default='AUTENTICACION', db_index=True)
    nivel = models.CharField(max_length=15, choices=NIVELES, default='INFO', db_index=True)
    accion = models.CharField(max_length=180)
    detalle = models.TextField(blank=True)
    ruta = models.CharField(max_length=260, blank=True)
    ip_origen = models.CharField(max_length=64, blank=True)
    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'Registro de Auditoría y Seguridad'
        verbose_name_plural = 'Bitácora de Auditoría y Ciberseguridad'

    def __str__(self):
        actor = self.usuario.username if self.usuario_id else (self.username_intentado or 'anonimo')
        return f'[{self.nivel}] {self.categoria} · {actor} · {self.accion}'


class DocumentoClinicoPDF(models.Model):
    mascota = models.ForeignKey(
        'pacientes.Mascota',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='documentos_pdf',
    )
    subido_por = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='documentos_pdf_subidos',
    )
    titulo = models.CharField(max_length=160)
    nombre_original = models.CharField(max_length=200)
    archivo_local = models.CharField(max_length=260)
    paginas = models.PositiveIntegerField(default=1)
    tamano_bytes = models.PositiveIntegerField(default=0)
    sha256_hash = models.CharField(max_length=64)
    escaneo_seguridad = models.CharField(max_length=40, default='LIMPIO_SIN_SCRIPTS')
    texto_extraido = models.TextField(blank=True)
    creado_en = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-creado_en']
        verbose_name = 'Documento Clínico PDF Importado'
        verbose_name_plural = 'Documentos Clínicos PDF Importados'

    def __str__(self):
        paciente = f' ({self.mascota.nombre})' if self.mascota_id else ''
        return f'{self.titulo}{paciente} — {self.paginas} pág.'


class Configuracion2FA(models.Model):
    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name='config_2fa',
    )
    secreto_base32 = models.CharField(max_length=64)
    habilitado = models.BooleanField(default=False)
    ultimo_paso_totp = models.BigIntegerField(default=0)
    creado_en = models.DateTimeField(auto_now_add=True)
    actualizado_en = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Configuración 2FA TOTP'
        verbose_name_plural = 'Configuraciones 2FA TOTP'

    def __str__(self):
        estado = 'ACTIVO' if self.habilitado else 'PENDIENTE'
        return f'2FA {self.usuario.username} [{estado}]'

