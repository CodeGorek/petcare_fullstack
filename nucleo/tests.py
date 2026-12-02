from datetime import timedelta
from io import BytesIO
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook
from reportlab.pdfgen import canvas
from rest_framework.authtoken.models import Token

from agenda.models import CitaMedica, Veterinario
from cobros.models import ServicioClinico
from farmacia.models import LoteMedicamento
from nucleo.models import DocumentoClinicoPDF, RegistroAuditoria
from pacientes.models import Mascota, Tutor


class NucleoTests(TestCase):
    def test_health_check_publico_y_cabeceras_seguridad(self):
        response = self.client.get(reverse('api_health'))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['modules'], ['nucleo', 'usuarios', 'pacientes', 'agenda', 'farmacia', 'cobros'])
        self.assertEqual(response['X-Content-Type-Options'], 'nosniff')
        self.assertEqual(response['X-Frame-Options'], 'DENY')
        self.assertIn('strict-origin', response['Referrer-Policy'])
        self.assertIn("frame-ancestors 'none'", response['Content-Security-Policy'])
        self.assertIn('no-store', response['Cache-Control'])

    @override_settings(CORS_ALLOWED_ORIGINS=['https://front.petcare.cl'])
    def test_cors_solo_origen_permitido(self):
        ok = self.client.options(reverse('api_health'), HTTP_ORIGIN='https://front.petcare.cl')
        self.assertEqual(ok.status_code, 204)
        self.assertEqual(ok['Access-Control-Allow-Origin'], 'https://front.petcare.cl')
        self.assertIn('Content-Disposition', ok['Access-Control-Expose-Headers'])

        bloqueado = self.client.get(reverse('api_health'), HTTP_ORIGIN='https://otro.example.com')
        self.assertNotIn('Access-Control-Allow-Origin', bloqueado)

    @override_settings(RATE_LIMIT_PER_MIN=2)
    def test_rate_limit_mitiga_rafagas(self):
        from nucleo.middleware import RateLimitMiddleware
        RateLimitMiddleware._hits.clear()
        self.assertEqual(self.client.get(reverse('api_health')).status_code, 200)
        self.assertEqual(self.client.get(reverse('api_health')).status_code, 200)
        tercera = self.client.get(reverse('api_health'))
        self.assertEqual(tercera.status_code, 429)
        RateLimitMiddleware._hits.clear()

    def test_dashboard_y_metricas_requieren_login(self):
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 302)
        user = User.objects.create_user('recepcion', password='test-only')
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse('dashboard')).status_code, 200)
        resp = self.client.get(reverse('api_metricas_dashboard'))
        self.assertEqual(resp.status_code, 200)
        self.assertIn('especies', resp.json())

    def test_seed_commands(self):
        call_command('seed_petcare')
        call_command('seed_precios_demo')
        self.assertTrue(Tutor.objects.exists())
        self.assertTrue(Mascota.objects.exists())
        self.assertTrue(Veterinario.objects.exists())
        self.assertTrue(LoteMedicamento.objects.exists())
        self.assertTrue(CitaMedica.objects.exists())
        self.assertTrue(ServicioClinico.objects.exists())

    def test_vistas_error_404_web_api_y_waf(self):
        web_404 = self.client.get('/cualquier-seccion-inventada-123')
        self.assertEqual(web_404.status_code, 404)
        self.assertContains(web_404, '404', status_code=404)

        api_404 = self.client.get('/api/ruta-inexistente-xyz/')
        self.assertEqual(api_404.status_code, 404)
        self.assertEqual(api_404.json()['codigo'], 'ERR_API_404')

        waf_404 = self.client.get('/.env')
        self.assertEqual(waf_404.status_code, 404)
        self.assertTrue(RegistroAuditoria.objects.filter(categoria='WAF_ALERTA', nivel='CRITICO').exists())

        reg_front = self.client.post(
            '/api/seguridad/registrar-404/',
            {'ruta': '/usuarios', 'motivo': 'Intento manual en barra de dominio'},
            content_type='application/json',
        )
        self.assertEqual(reg_front.status_code, 201)
        self.assertTrue(RegistroAuditoria.objects.filter(categoria='RUTA_404', ruta='/usuarios').exists())

    @override_settings(TOKEN_TTL_HOURS=4)
    def test_expiracion_token_y_panel_seguridad_rbac(self):
        vet = User.objects.create_user('dra.vet', password='VetPassword2026!')
        admin = User.objects.create_superuser('rootadmin', 'root@petcare.cl', 'AdminPass2026!')

        token_vet = Token.objects.create(user=vet)
        Token.objects.filter(pk=token_vet.pk).update(created=timezone.now() - timedelta(hours=5))
        expirado = self.client.get('/api/metricas/', HTTP_AUTHORIZATION=f'Token {token_vet.key}')
        self.assertEqual(expirado.status_code, 401)
        self.assertFalse(Token.objects.filter(pk=token_vet.pk).exists())

        token_vet_nuevo = Token.objects.create(user=vet)
        denegado = self.client.get('/api/seguridad/estado/', HTTP_AUTHORIZATION=f'Token {token_vet_nuevo.key}')
        self.assertEqual(denegado.status_code, 403)

        token_admin = Token.objects.create(user=admin)
        permitido = self.client.get('/api/seguridad/estado/', HTTP_AUTHORIZATION=f'Token {token_admin.key}')
        self.assertEqual(permitido.status_code, 200)
        self.assertGreaterEqual(len(permitido.json()['controles']), 5)

    def test_magic_bytes_bloquea_imagen_falsa(self):
        vet = User.objects.create_user('vet.foto', password='VetPassword2026!')
        self.client.force_login(vet)
        call_command('seed_petcare')
        mascota = Mascota.objects.first()

        falso_png = SimpleUploadedFile('exploit.png', b'<html><script>alert(1)</script></html>', content_type='image/png')
        resp = self.client.post(f'/api/mascotas/{mascota.pk}/subir-foto/', {'foto': falso_png})
        self.assertEqual(resp.status_code, 400)
        self.assertTrue(RegistroAuditoria.objects.filter(categoria='UPLOAD_SEGURIDAD', nivel='CRITICO').exists())

    def test_exportacion_excel_y_pdf_con_rbac(self):
        call_command('seed_petcare')
        call_command('seed_precios_demo')
        vet = User.objects.create_user('vet.rep', password='VetPassword2026!')
        admin = User.objects.create_superuser('admin.rep', 'adminrep@petcare.cl', 'AdminPass2026!')
        t_vet = Token.objects.create(user=vet)
        t_admin = Token.objects.create(user=admin)

        # Vet can export clinical consolidated workbook (without financial/HR sheets)
        xls_vet = self.client.get('/api/reportes/exportar-excel/?modulo=consolidado', HTTP_AUTHORIZATION=f'Token {t_vet.key}')
        self.assertEqual(xls_vet.status_code, 200)
        self.assertTrue(xls_vet['X-Integrity-SHA256'])
        wb_vet = load_workbook(BytesIO(xls_vet.content))
        self.assertIn('Pacientes y Tutores', wb_vet.sheetnames)
        self.assertNotIn('Cobros y Finanzas', wb_vet.sheetnames)

        # Vet cannot export financial cobros
        bloqueado = self.client.get('/api/reportes/exportar-excel/?modulo=cobros', HTTP_AUTHORIZATION=f'Token {t_vet.key}')
        self.assertEqual(bloqueado.status_code, 403)

        # Admin gets full consolidated Excel including financial & audit sheets
        xls_adm = self.client.get('/api/reportes/exportar-excel/?modulo=consolidado', HTTP_AUTHORIZATION=f'Token {t_admin.key}')
        self.assertEqual(xls_adm.status_code, 200)
        wb_adm = load_workbook(BytesIO(xls_adm.content))
        self.assertIn('Resumen Ejecutivo', wb_adm.sheetnames)
        self.assertIn('Cobros y Finanzas', wb_adm.sheetnames)
        self.assertIn('Auditoria Seguridad', wb_adm.sheetnames)

        # PDF export produces valid %PDF- binary
        pdf_adm = self.client.get('/api/reportes/exportar-pdf/?modulo=farmacia', HTTP_AUTHORIZATION=f'Token {t_admin.key}')
        self.assertEqual(pdf_adm.status_code, 200)
        self.assertTrue(pdf_adm.content.startswith(b'%PDF-'))

    def test_importar_pdf_clinico_y_bloqueo_javascript_embebido(self):
        call_command('seed_petcare')
        mascota = Mascota.objects.first()
        vet = User.objects.create_user('vet.pdf', password='VetPassword2026!')
        t_vet = Token.objects.create(user=vet)

        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=tmp_media):
                buf = BytesIO()
                c = canvas.Canvas(buf)
                c.drawString(72, 720, 'Hemograma Canino Normal - Hematocrito 44%')
                c.showPage()
                c.save()
                pdf_limpio = SimpleUploadedFile('hemograma.pdf', buf.getvalue(), content_type='application/pdf')

                ok = self.client.post(
                    '/api/reportes/importar-pdf/',
                    {
                        'archivo': pdf_limpio,
                        'titulo': 'Hemograma Control',
                        'mascota_id': str(mascota.pk),
                        'anexar_observaciones': '1',
                    },
                    HTTP_AUTHORIZATION=f'Token {t_vet.key}',
                )
                self.assertEqual(ok.status_code, 201)
                self.assertEqual(ok.json()['escaneo_seguridad'], 'LIMPIO_SIN_SCRIPTS')
                self.assertIn('Hemograma', ok.json()['texto_extraido'])
                mascota.refresh_from_db()
                self.assertIn('Hemograma Control', mascota.alergias_conocidas)

                doc_id = ok.json()['id']
                descarga = self.client.get(
                    f'/api/documentos-pdf/{doc_id}/descargar/',
                    HTTP_AUTHORIZATION=f'Token {t_vet.key}',
                )
                self.assertEqual(descarga.status_code, 200)
                descarga.close()

                # Malicious PDF containing /JavaScript action is blocked
                pdf_malicioso = SimpleUploadedFile(
                    'trampa.pdf',
                    b'%PDF-1.4\n1 0 obj << /Type /Catalog /OpenAction << /S /JavaScript /JS (app.alert(1)) >> >> endobj\n',
                    content_type='application/pdf',
                )
                malo = self.client.post(
                    '/api/reportes/importar-pdf/',
                    {'archivo': pdf_malicioso, 'titulo': 'Trampa'},
                    HTTP_AUTHORIZATION=f'Token {t_vet.key}',
                )
                self.assertEqual(malo.status_code, 400)
                self.assertEqual(DocumentoClinicoPDF.objects.count(), 1)

    def test_totp_2fa_receta_qr_caniles_consentimiento_e_importacion_excel(self):
        import base64
        from agenda.models import FichaClinica
        from nucleo.totp import calcular_totp, firmar_documento_qr

        call_command('seed_petcare')
        admin = User.objects.create_superuser('admin2fa', 'admin2fa@petcare.cl', 'AdminPass2026!')
        t_admin = Token.objects.create(user=admin)
        auth = {'HTTP_AUTHORIZATION': f'Token {t_admin.key}'}

        # 1. Setup & activate RFC 6238 2FA TOTP + login challenge
        cfg = self.client.post('/api/seguridad/2fa/configurar/', **auth)
        self.assertEqual(cfg.status_code, 200)
        secreto = cfg.json()['secreto_base32']
        self.assertTrue(cfg.json()['qr_svg_data_uri'].startswith('data:image/svg+xml;base64,'))

        pin_valido, _ = calcular_totp(secreto)
        act = self.client.post('/api/seguridad/2fa/activar/', {'codigo': pin_valido}, content_type='application/json', **auth)
        self.assertEqual(act.status_code, 200)

        paso1 = self.client.post('/api/auth/login/', {'username': 'admin2fa', 'password': 'AdminPass2026!'})
        self.assertEqual(paso1.status_code, 202)
        self.assertTrue(paso1.json()['requires_2fa'])

        # 2. QR prescription, vaccine card, and public QR verification
        mascota = Mascota.objects.first()
        vet = Veterinario.objects.first()
        ficha = FichaClinica.objects.create(
            mascota=mascota,
            veterinario=vet,
            peso_registrado='14.2',
            temperatura_c='38.5',
            diagnostico='Control sano',
            tratamiento='Vitaminas',
        )
        rx_pdf = self.client.get(f'/api/fichas/{ficha.pk}/receta-pdf/', **auth)
        self.assertEqual(rx_pdf.status_code, 200)
        self.assertTrue(rx_pdf.content.startswith(b'%PDF-'))

        vac_pdf = self.client.get(f'/api/mascotas/{mascota.pk}/carnet-vacunas-pdf/', **auth)
        self.assertEqual(vac_pdf.status_code, 200)
        self.assertTrue(vac_pdf.content.startswith(b'%PDF-'))

        tok_qr = firmar_documento_qr({'tipo': 'RECETA_MEDICA', 'folio': 'RX-00001'})
        verif = self.client.get(f'/api/verificar-documento/?codigo={tok_qr}')
        self.assertEqual(verif.status_code, 200)
        self.assertTrue(verif.json()['valido'])

        # 3. Hospitalization kennels + discharge
        caniles = self.client.get('/api/caniles/', **auth).json()
        self.assertGreaterEqual(len(caniles), 8)
        canil_id = caniles[0]['id']
        hosp = self.client.post(
            '/api/hospitalizaciones/',
            {
                'canil': canil_id,
                'mascota': mascota.pk,
                'veterinario': vet.pk,
                'motivo_ingreso': 'Observación post operatoria',
                'protocolo_medicacion': 'Analgesia c/8h',
                'nivel_cuidado': 'OBSERVACION',
            },
            content_type='application/json',
            **auth,
        )
        self.assertEqual(hosp.status_code, 201)
        alta = self.client.post(f"/api/hospitalizaciones/{hosp.json()['id']}/dar-alta/", {}, content_type='application/json', **auth)
        self.assertEqual(alta.status_code, 200)
        self.assertFalse(alta.json()['activa'])

        # 4. Digital Canvas Surgical Consent + PDF QR
        png_min = (
            b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01'
            b'\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01'
            b'\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82'
        )
        firma_uri = 'data:image/png;base64,' + base64.b64encode(png_min).decode('ascii')
        cons = self.client.post(
            '/api/consentimientos/',
            {
                'mascota': mascota.pk,
                'veterinario': vet.pk,
                'procedimiento': 'Esterilización quirúrgica',
                'nombre_firmante': 'Camila Soto',
                'rut_firmante': '18456789-K',
                'firma_base64': firma_uri,
            },
            content_type='application/json',
            **auth,
        )
        self.assertEqual(cons.status_code, 201)
        cons_pdf = self.client.get(f"/api/consentimientos/{cons.json()['id']}/pdf/", **auth)
        self.assertEqual(cons_pdf.status_code, 200)
        self.assertTrue(cons_pdf.content.startswith(b'%PDF-'))

        # 5. Bulk Excel template download & import
        plantilla = self.client.get('/api/reportes/plantilla-excel/?tipo=farmacia', **auth)
        self.assertEqual(plantilla.status_code, 200)
        xls_file = SimpleUploadedFile(
            'carga_farmacia.xlsx',
            plantilla.content,
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        )
        imp = self.client.post('/api/reportes/importar-excel/', {'tipo': 'farmacia', 'archivo': xls_file}, **auth)
        self.assertEqual(imp.status_code, 200)
        self.assertGreaterEqual(imp.json()['creados'], 2)

