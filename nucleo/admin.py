from django.contrib import admin

from nucleo.models import Configuracion2FA, DocumentoClinicoPDF, RegistroAuditoria

admin.site.site_header = "PetCare - Administración Clínica Veterinaria"
admin.site.site_title = "PetCare Admin"
admin.site.index_title = "Panel de Control, Norma FEFO e Historial Clínico"


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ('creado_en', 'nivel', 'categoria', 'usuario', 'username_intentado', 'accion', 'ip_origen', 'ruta')
    list_filter = ('nivel', 'categoria')
    search_fields = ('accion', 'detalle', 'username_intentado', 'ip_origen', 'ruta')
    readonly_fields = ('creado_en', 'usuario', 'username_intentado', 'categoria', 'nivel', 'accion', 'detalle', 'ruta', 'ip_origen')


@admin.register(DocumentoClinicoPDF)
class DocumentoClinicoPDFAdmin(admin.ModelAdmin):
    list_display = ('creado_en', 'titulo', 'mascota', 'paginas', 'escaneo_seguridad', 'subido_por')
    search_fields = ('titulo', 'nombre_original', 'sha256_hash')
    readonly_fields = ('creado_en', 'sha256_hash', 'tamano_bytes', 'paginas', 'escaneo_seguridad')


@admin.register(Configuracion2FA)
class Configuracion2FAAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'habilitado', 'actualizado_en')
    readonly_fields = ('ultimo_paso_totp', 'creado_en', 'actualizado_en')

