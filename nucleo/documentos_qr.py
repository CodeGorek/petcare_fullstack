import base64
import hashlib
from io import BytesIO
from xml.sax.saxutils import escape

from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image as RLImage, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from nucleo.reportes import _pdf_safe
from nucleo.totp import crear_drawing_qr, firmar_documento_qr


def _estilos_clinicos():
    base = getSampleStyleSheet()
    return {
        'title': ParagraphStyle(
            'DocTitle',
            parent=base['Normal'],
            fontName='Helvetica-Bold',
            fontSize=14,
            leading=18,
            textColor=colors.white,
        ),
        'sub': ParagraphStyle(
            'DocSub',
            parent=base['Normal'],
            fontName='Helvetica',
            fontSize=8.5,
            leading=12,
            textColor=colors.HexColor('#A7F3D0'),
        ),
        'sec': ParagraphStyle(
            'SecHdr',
            parent=base['Normal'],
            fontName='Helvetica-Bold',
            fontSize=9.5,
            leading=13,
            textColor=colors.HexColor('#065F46'),
        ),
        'body': ParagraphStyle(
            'BodyTxt',
            parent=base['Normal'],
            fontName='Helvetica',
            fontSize=9,
            leading=13,
            textColor=colors.HexColor('#0F172A'),
        ),
        'small': ParagraphStyle(
            'SmallTxt',
            parent=base['Normal'],
            fontName='Helvetica',
            fontSize=7.5,
            leading=10,
            textColor=colors.HexColor('#475569'),
        ),
        'th': ParagraphStyle(
            'TblHdr',
            parent=base['Normal'],
            fontName='Helvetica-Bold',
            fontSize=8,
            leading=10,
            textColor=colors.white,
        ),
    }


def _encabezado_corporativo(titulo: str, folio: str, fecha_str: str, ancho: float, st):
    html = (
        f"<b>PETCARE CLOUD · {_pdf_safe(titulo).upper()}</b><br/>"
        f"<font size='8.5' color='#A7F3D0'>Folio Oficial: {escape(_pdf_safe(folio))}   |   "
        f"Emision: {escape(_pdf_safe(fecha_str))} (Chile)</font>"
    )
    tbl = Table([[Paragraph(html, st['title'])]], colWidths=[ancho])
    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#0B1120')),
        ('LEFTPADDING', (0, 0), (-1, -1), 14),
        ('RIGHTPADDING', (0, 0), (-1, -1), 14),
        ('TOPPADDING', (0, 0), (-1, -1), 11),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 11),
        ('LINEBELOW', (0, 0), (-1, -1), 3, colors.HexColor('#10B981')),
    ]))
    return tbl


def _bloque_qr_verificacion(url_verificacion: str, folio: str, profesional: str, ancho: float, st, firma_rl_img=None):
    qr_draw = crear_drawing_qr(url_verificacion, size_pt=82)
    texto_qr = Paragraph(
        f"<b>SELLO DE VERIFICACION DIGITAL QR</b><br/>"
        f"Folio: <b>{escape(_pdf_safe(folio))}</b><br/>"
        f"Profesional Responsable: <b>Dr(a). {escape(_pdf_safe(profesional))}</b><br/>"
        f"Escanea el codigo QR o consulta el endpoint oficial de verificacion de PetCare Cloud para validar "
        f"la autenticidad criptografica de este documento sin exponer datos privados del tutor.<br/>"
        f"<font size='6.8' color='#64748B'>{escape(_pdf_safe(url_verificacion[:115]))}</font>",
        st['small'],
    )
    if firma_rl_img is not None:
        celda_firma = [
            firma_rl_img,
            Paragraph("<b>Firma Digital Tutor Responsable</b>", st['small']),
        ]
        tbl = Table(
            [[qr_draw, texto_qr, celda_firma]],
            colWidths=[32 * mm, ancho - 88 * mm, 56 * mm],
        )
    else:
        tbl = Table([[qr_draw, texto_qr]], colWidths=[32 * mm, ancho - 32 * mm])

    tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F8FAFC')),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 8),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
    ]))
    return tbl


def generar_receta_pdf_qr(ficha, base_verify_url: str):
    """Render an individual prescription PDF with scannable QR authenticity verification."""
    ahora = timezone.localtime(ficha.fecha_atencion)
    fecha_str = ahora.strftime('%d/%m/%Y %H:%M')
    folio = f'RX-{ficha.id:05d}'

    token_qr = firmar_documento_qr({
        'tipo': 'RECETA_MEDICA',
        'folio': folio,
        'id': ficha.id,
        'paciente': ficha.mascota.nombre,
        'especie': ficha.mascota.get_especie_display(),
        'profesional': ficha.veterinario.nombre,
        'fecha': fecha_str,
    })
    url_verif = f'{base_verify_url}?codigo={token_qr}'

    buf = BytesIO()
    margin = 16 * mm
    usable_w = A4[0] - 2 * margin
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    st = _estilos_clinicos()
    story = [
        _encabezado_corporativo('Receta Medica Electronica Timbrada', folio, fecha_str, usable_w, st),
        Spacer(1, 5 * mm),
    ]

    datos_pac = [
        [
            Paragraph(f"<b>Paciente:</b> {escape(_pdf_safe(ficha.mascota.nombre))}", st['body']),
            Paragraph(f"<b>Especie / Raza:</b> {escape(_pdf_safe(ficha.mascota.get_especie_display()))} - {escape(_pdf_safe(ficha.mascota.raza))}", st['body']),
        ],
        [
            Paragraph(f"<b>Peso en Consulta:</b> {ficha.peso_registrado} kg", st['body']),
            Paragraph(f"<b>Temperatura:</b> {ficha.temperatura_c} C", st['body']),
        ],
        [
            Paragraph(f"<b>Microchip ISO:</b> {escape(_pdf_safe(ficha.mascota.microchip or 'No registrado'))}", st['body']),
            Paragraph(f"<b>Medico Tratante:</b> Dr(a). {escape(_pdf_safe(ficha.veterinario.nombre))}", st['body']),
        ],
    ]
    t_pac = Table(datos_pac, colWidths=[usable_w * 0.5, usable_w * 0.5])
    t_pac.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F0FDF4')),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#A7F3D0')),
        ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#D1FAE5')),
        ('PADDING', (0, 0), (-1, -1), 7),
    ]))
    story.extend([t_pac, Spacer(1, 5 * mm)])

    secciones = [
        ('DIAGNOSTICO CLINICO', ficha.diagnostico),
        ('TRATAMIENTO E INDICACIONES TERAPEUTICAS', ficha.tratamiento),
        ('POSOLOGIA / RECETA AL TUTOR', ficha.receta_medica or 'Seguir pauta terapeutica indicada en consulta.'),
    ]
    if ficha.medicamento_fefo_id:
        med = ficha.medicamento_fefo
        secciones.append((
            'FARMACO DISPENSADO EN CLINICA (TRAZABILIDAD FEFO)',
            f'{med.nombre} ({med.presentacion}) | Lote FEFO: {med.codigo_lote} | '
            f'Vence: {med.fecha_vencimiento.strftime("%d/%m/%Y")} | Unidades: {ficha.cantidad_dispensada}',
        ))
    if ficha.examenes_solicitados:
        secciones.append(('EXAMENES COMPLEMENTARIOS SOLICITADOS', ficha.examenes_solicitados))

    for titulo_sec, texto_sec in secciones:
        box = Table(
            [
                [Paragraph(_pdf_safe(titulo_sec), st['sec'])],
                [Paragraph(escape(_pdf_safe(texto_sec)), st['body'])],
            ],
            colWidths=[usable_w],
        )
        box.setStyle(TableStyle([
            ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#E2E8F0')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F8FAFC')),
            ('PADDING', (0, 0), (-1, -1), 8),
        ]))
        story.extend([box, Spacer(1, 3.5 * mm)])

    story.append(Spacer(1, 4 * mm))
    story.append(_bloque_qr_verificacion(url_verif, folio, ficha.veterinario.nombre, usable_w, st))

    doc.build(story)
    pdf_bytes = buf.getvalue()
    sha256_hex = hashlib.sha256(pdf_bytes).hexdigest()
    return pdf_bytes, sha256_hex, f'receta_{folio}_{ficha.mascota.nombre.lower().replace(" ", "_")}.pdf', token_qr


def generar_carnet_vacunas_pdf_qr(mascota, base_verify_url: str):
    """Render an official pet vaccination & preventive control card PDF with QR verification."""
    ahora_str = timezone.localtime(timezone.now()).strftime('%d/%m/%Y %H:%M')
    folio = f'VAC-{mascota.id:05d}'
    recordatorios = list(mascota.recordatorios.all().order_by('-fecha_programada'))

    token_qr = firmar_documento_qr({
        'tipo': 'CARNET_VACUNACION',
        'folio': folio,
        'id': mascota.id,
        'paciente': mascota.nombre,
        'especie': mascota.get_especie_display(),
        'controles_registrados': len(recordatorios),
        'fecha': ahora_str,
    })
    url_verif = f'{base_verify_url}?codigo={token_qr}'

    buf = BytesIO()
    margin = 16 * mm
    usable_w = A4[0] - 2 * margin
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    st = _estilos_clinicos()

    story = [
        _encabezado_corporativo('Carnet Oficial de Vacunacion y Control Sanitario', folio, ahora_str, usable_w, st),
        Spacer(1, 5 * mm),
    ]

    info_rows = [
        [
            Paragraph(f"<b>Paciente:</b> {escape(_pdf_safe(mascota.nombre))}", st['body']),
            Paragraph(f"<b>Especie / Raza:</b> {escape(_pdf_safe(mascota.get_especie_display()))} - {escape(_pdf_safe(mascota.raza))}", st['body']),
        ],
        [
            Paragraph(f"<b>Fecha Nacimiento:</b> {mascota.fecha_nacimiento.strftime('%d/%m/%Y')}", st['body']),
            Paragraph(f"<b>Peso Actual:</b> {mascota.peso_kg} kg", st['body']),
        ],
        [
            Paragraph(f"<b>Microchip RFID ISO:</b> {escape(_pdf_safe(mascota.microchip or 'Pendiente de implante'))}", st['body']),
            Paragraph(f"<b>Tutor Responsable:</b> {escape(_pdf_safe(mascota.tutor.nombre_completo))}", st['body']),
        ],
    ]
    t_info = Table(info_rows, colWidths=[usable_w * 0.5, usable_w * 0.5])
    t_info.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F0FDF4')),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#A7F3D0')),
        ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#D1FAE5')),
        ('PADDING', (0, 0), (-1, -1), 7),
    ]))
    story.extend([t_info, Spacer(1, 5 * mm)])

    filas = [[
        Paragraph('Fecha', st['th']),
        Paragraph('Tipo', st['th']),
        Paragraph('Vacuna / Desparasitacion / Control', st['th']),
        Paragraph('Estado', st['th']),
        Paragraph('Observaciones', st['th']),
    ]]
    if not recordatorios:
        filas.append([Paragraph('Sin vacunas o controles preventivos registrados aun.', st['body']), '', '', '', ''])
    else:
        for r in recordatorios:
            filas.append([
                Paragraph(r.fecha_programada.strftime('%d/%m/%Y'), st['body']),
                Paragraph(escape(_pdf_safe(r.get_tipo_display())), st['body']),
                Paragraph(escape(_pdf_safe(r.nombre_vacuna_control)), st['body']),
                Paragraph(escape(_pdf_safe(r.estado_asistencia)), st['body']),
                Paragraph(escape(_pdf_safe(r.observaciones or '-')), st['small']),
            ])

    t_vac = Table(
        filas,
        colWidths=[24 * mm, 32 * mm, 52 * mm, 26 * mm, usable_w - 134 * mm],
        repeatRows=1,
    )
    estilos_vac = [
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#065F46')),
        ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('PADDING', (0, 0), (-1, -1), 6),
    ]
    if not recordatorios:
        estilos_vac.append(('SPAN', (0, 1), (-1, 1)))
    t_vac.setStyle(TableStyle(estilos_vac))
    story.extend([t_vac, Spacer(1, 6 * mm)])
    story.append(_bloque_qr_verificacion(url_verif, folio, 'Direccion Medica PetCare Cloud', usable_w, st))

    doc.build(story)
    pdf_bytes = buf.getvalue()
    sha256_hex = hashlib.sha256(pdf_bytes).hexdigest()
    return pdf_bytes, sha256_hex, f'carnet_vacunas_{mascota.nombre.lower().replace(" ", "_")}.pdf', token_qr


def generar_consentimiento_pdf_qr(consentimiento, base_verify_url: str):
    """Render a legally formatted surgical informed consent PDF embedding handwritten signature + QR."""
    ahora_local = timezone.localtime(consentimiento.firmado_en)
    fecha_str = ahora_local.strftime('%d/%m/%Y %H:%M')
    folio = f'CON-{consentimiento.id:05d}'

    token_qr = firmar_documento_qr({
        'tipo': 'CONSENTIMIENTO_QUIRURGICO',
        'folio': folio,
        'id': consentimiento.id,
        'paciente': consentimiento.mascota.nombre,
        'procedimiento': consentimiento.procedimiento,
        'profesional': consentimiento.veterinario.nombre,
        'sha256': consentimiento.sha256_sello[:20],
        'fecha': fecha_str,
    })
    url_verif = f'{base_verify_url}?codigo={token_qr}'

    firma_img_flowable = None
    try:
        b64_part = consentimiento.firma_base64.split(',', 1)[1]
        png_bytes = base64.b64decode(b64_part)
        firma_img_flowable = RLImage(BytesIO(png_bytes), width=48 * mm, height=20 * mm)
    except Exception:
        firma_img_flowable = None

    buf = BytesIO()
    margin = 16 * mm
    usable_w = A4[0] - 2 * margin
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    st = _estilos_clinicos()

    story = [
        _encabezado_corporativo('Acta de Consentimiento Informado Quirurgico y Anestesico', folio, fecha_str, usable_w, st),
        Spacer(1, 5 * mm),
    ]

    ficha_tbl = Table(
        [
            [
                Paragraph(f"<b>Paciente:</b> {escape(_pdf_safe(consentimiento.mascota.nombre))} ({escape(_pdf_safe(consentimiento.mascota.get_especie_display()))})", st['body']),
                Paragraph(f"<b>Cirujano / Tratante:</b> Dr(a). {escape(_pdf_safe(consentimiento.veterinario.nombre))}", st['body']),
            ],
            [
                Paragraph(f"<b>Tutor Firmante:</b> {escape(_pdf_safe(consentimiento.nombre_firmante))}", st['body']),
                Paragraph(f"<b>RUT Firmante:</b> {escape(_pdf_safe(consentimiento.rut_firmante))}", st['body']),
            ],
            [
                Paragraph(f"<b>Procedimiento Autorizado:</b> {escape(_pdf_safe(consentimiento.procedimiento))}", st['body']),
                Paragraph(
                    f"<b>Examenes Prequirurgicos:</b> {'Autorizados' if consentimiento.autoriza_examenes_previos else 'Declinados bajo responsabilidad'}",
                    st['body'],
                ),
            ],
        ],
        colWidths=[usable_w * 0.52, usable_w * 0.48],
    )
    ficha_tbl.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F0FDF4')),
        ('BOX', (0, 0), (-1, -1), 0.7, colors.HexColor('#A7F3D0')),
        ('INNERGRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#D1FAE5')),
        ('PADDING', (0, 0), (-1, -1), 7),
    ]))
    story.extend([ficha_tbl, Spacer(1, 5 * mm)])

    decl_tbl = Table(
        [
            [Paragraph('DECLARACION LEGAL Y RIESGOS CLINICOS INFORMADOS', st['sec'])],
            [Paragraph(escape(_pdf_safe(consentimiento.riesgos_aceptados)), st['body'])],
            [
                Paragraph(
                    f"<font size='7.5' color='#475569'>Sello de Integridad SHA-256: "
                    f"<b>{consentimiento.sha256_sello}</b> | IP Registro: {escape(_pdf_safe(consentimiento.ip_firmante or 'local'))}</font>",
                    st['small'],
                )
            ],
        ],
        colWidths=[usable_w],
    )
    decl_tbl.setStyle(TableStyle([
        ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#CBD5E1')),
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F8FAFC')),
        ('PADDING', (0, 0), (-1, -1), 8),
    ]))
    story.extend([decl_tbl, Spacer(1, 6 * mm)])
    story.append(
        _bloque_qr_verificacion(
            url_verif,
            folio,
            consentimiento.veterinario.nombre,
            usable_w,
            st,
            firma_rl_img=firma_img_flowable,
        )
    )

    doc.build(story)
    pdf_bytes = buf.getvalue()
    sha256_hex = hashlib.sha256(pdf_bytes).hexdigest()
    return pdf_bytes, sha256_hex, f'consentimiento_{folio}_{consentimiento.mascota.nombre.lower().replace(" ", "_")}.pdf', token_qr
