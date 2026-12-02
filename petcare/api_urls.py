from django.urls import include, path, re_path
from rest_framework.routers import DefaultRouter

from agenda.views import (
    CanilHospitalizacionViewSet,
    CitaMedicaViewSet,
    ConsentimientoQuirurgicoViewSet,
    FichaClinicaViewSet,
    HospitalizacionViewSet,
    RecordatorioVacunaViewSet,
    VeterinarioViewSet,
    api_disponibilidad_drf,
)
from cobros.views import CuentaAtencionViewSet, ServicioClinicoViewSet
from farmacia.views import LoteMedicamentoViewSet
from nucleo.views import (
    api_2fa_activar,
    api_2fa_configurar,
    api_2fa_desactivar,
    api_2fa_estado,
    api_404_view,
    api_descargar_pdf,
    api_exportar_excel,
    api_exportar_pdf,
    api_importar_excel,
    api_importar_pdf,
    api_listar_documentos_pdf,
    api_metricas_drf,
    api_plantilla_excel,
    api_registrar_404_frontend,
    api_seguridad_estado,
    api_verificar_documento_qr,
    health_check,
)
from pacientes.views import MascotaViewSet, TutorViewSet
from usuarios.views import NovedadPersonalViewSet, UsuarioViewSet, api_login, api_logout

router = DefaultRouter()
router.register(r'tutores', TutorViewSet)
router.register(r'mascotas', MascotaViewSet)
router.register(r'veterinarios', VeterinarioViewSet)
router.register(r'medicamentos-fefo', LoteMedicamentoViewSet)
router.register(r'citas', CitaMedicaViewSet)
router.register(r'fichas', FichaClinicaViewSet)
router.register(r'recordatorios', RecordatorioVacunaViewSet)
router.register(r'caniles', CanilHospitalizacionViewSet)
router.register(r'hospitalizaciones', HospitalizacionViewSet)
router.register(r'consentimientos', ConsentimientoQuirurgicoViewSet)
router.register(r'servicios', ServicioClinicoViewSet)
router.register(r'cuentas', CuentaAtencionViewSet)
router.register(r'usuarios', UsuarioViewSet)
router.register(r'novedades-personal', NovedadPersonalViewSet)

urlpatterns = [
    path('health/', health_check, name='api_health'),
    path('auth/login/', api_login, name='api_login'),
    path('auth/logout/', api_logout, name='api_logout'),
    path('metricas/', api_metricas_drf, name='api_metricas_drf'),
    path('disponibilidad/', api_disponibilidad_drf, name='api_disponibilidad_drf'),
    path('verificar-documento/', api_verificar_documento_qr, name='api_verificar_documento_qr'),
    path('reportes/exportar-excel/', api_exportar_excel, name='api_exportar_excel'),
    path('reportes/exportar-pdf/', api_exportar_pdf, name='api_exportar_pdf'),
    path('reportes/plantilla-excel/', api_plantilla_excel, name='api_plantilla_excel'),
    path('reportes/importar-excel/', api_importar_excel, name='api_importar_excel'),
    path('reportes/importar-pdf/', api_importar_pdf, name='api_importar_pdf'),
    path('documentos-pdf/', api_listar_documentos_pdf, name='api_listar_documentos_pdf'),
    path('documentos-pdf/<int:pk>/descargar/', api_descargar_pdf, name='api_descargar_pdf'),
    path('seguridad/estado/', api_seguridad_estado, name='api_seguridad_estado'),
    path('seguridad/registrar-404/', api_registrar_404_frontend, name='api_registrar_404_frontend'),
    path('seguridad/2fa/estado/', api_2fa_estado, name='api_2fa_estado'),
    path('seguridad/2fa/configurar/', api_2fa_configurar, name='api_2fa_configurar'),
    path('seguridad/2fa/activar/', api_2fa_activar, name='api_2fa_activar'),
    path('seguridad/2fa/desactivar/', api_2fa_desactivar, name='api_2fa_desactivar'),
    path('', include(router.urls)),
    re_path(r'^(?P<ruta_api_invalida>.+)$', api_404_view),
]
