from datetime import datetime
import hashlib
from io import BytesIO

from django.contrib.auth.models import User
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from xml.sax.saxutils import escape

from agenda.models import CitaMedica, FichaClinica, Veterinario
from cobros.models import CuentaAtencion
from farmacia.models import LoteMedicamento
from nucleo.models import RegistroAuditoria
from pacientes.models import Mascota, Tutor
from usuarios.models import NovedadPersonal

MODULOS_SOLO_ADMIN = {'cobros', 'personal', 'auditoria'}
MODULOS_VALIDOS = {'consolidado', 'pacientes', 'agenda', 'fichas', 'farmacia', 'cobros', 'personal', 'auditoria'}

POSITIVE_STATES = {'ACTIVO', 'APROBADO', 'PAGADA', 'ASISTIO', 'FEFO_NORMAL', 'INFO'}
WARNING_STATES = {'PENDIENTE', 'PROGRAMADA', 'PRIORIDAD_FEFO_ALTA', 'ADVERTENCIA', 'LICENCIA', 'VACACIONES', 'FALTA'}
DANGER_STATES = {'INACTIVO', 'BLOQUEADO_VENCIDO', 'CANCELADA', 'NO_ASISTIO', 'RECHAZADO', 'CRITICO', 'DESPIDO', 'RENUNCIA'}


def _fmt_dt(dt_val):
    if not dt_val:
        return '—'
    if hasattr(dt_val, 'astimezone'):
        dt_val = timezone.localtime(dt_val)
        return dt_val.strftime('%d/%m/%Y %H:%M')
    if hasattr(dt_val, 'strftime'):
        return dt_val.strftime('%d/%m/%Y')
    return str(dt_val)


def _fmt_clp(monto):
    return f'${int(monto or 0):,}'.replace(',', '.')


def _pdf_safe(texto):
    """Normalize Unicode punctuation into Latin-1/WinAnsi safe characters for ReportLab Helvetica."""
    reemplazos = {
        '\u2014': '-',
        '\u2013': '-',
        '\u2022': '*',
        '\u2026': '...',
        '\u2264': '<=',
        '\u2265': '>=',
    }
    cadena = str(texto if texto is not None else '')
    for orig, dest in reemplazos.items():
        cadena = cadena.replace(orig, dest)
    return cadena.encode('latin-1', 'replace').decode('latin-1')


def obtener_dataset_modulo(modulo: str):
    """Build structured metadata, KPI summary, columns, rows, and currency column indices for a module."""
    if modulo == 'pacientes':
        mascotas = list(Mascota.objects.select_related('tutor').all())
        tutores_activos = Tutor.objects.filter(activo=True).count()
        activas = sum(1 for m in mascotas if m.activo)
        con_chip = sum(1 for m in mascotas if (m.microchip or '').strip())
        rows = [
            [
                m.id,
                m.nombre,
                m.get_especie_display(),
                m.raza,
                'Macho' if m.sexo == 'M' else 'Hembra',
                float(m.peso_kg),
                m.microchip or 'Sin chip',
                m.tutor.nombre_completo,
                m.tutor.rut,
                m.tutor.telefono,
                m.tutor.email,
                'ACTIVO' if m.activo else 'INACTIVO',
            ]
            for m in mascotas
        ]
        return {
            'id': 'pacientes',
            'sheet_name': 'Pacientes y Tutores',
            'titulo': 'Directorio Clínico de Pacientes y Tutores',
            'kpis': [
                ('Total Pacientes', str(len(mascotas))),
                ('Pacientes Activos', str(activas)),
                ('Tutores Activos', str(tutores_activos)),
                ('Con Microchip ISO', str(con_chip)),
            ],
            'columns': [
                'ID', 'Paciente', 'Especie', 'Raza', 'Sexo', 'Peso (kg)',
                'Microchip RFID', 'Tutor Responsable', 'RUT Tutor', 'Teléfono', 'Correo', 'Estado',
            ],
            'rows': rows,
            'currency_cols': set(),
            'status_col': 11,
            'totals_row': None,
        }

    if modulo == 'agenda':
        citas = list(CitaMedica.objects.select_related('mascota__tutor', 'veterinario').all())
        prog = sum(1 for c in citas if c.estado == 'PROGRAMADA')
        asist = sum(1 for c in citas if c.estado == 'ASISTIO')
        cancel = sum(1 for c in citas if c.estado in ('CANCELADA', 'NO_ASISTIO'))
        rows = [
            [
                c.id,
                c.fecha.strftime('%d/%m/%Y'),
                c.hora.strftime('%H:%M'),
                c.mascota.nombre,
                c.mascota.tutor.nombre_completo,
                f'Dr(a). {c.veterinario.nombre}',
                c.motivo,
                c.estado,
            ]
            for c in citas
        ]
        return {
            'id': 'agenda',
            'sheet_name': 'Agenda Medica',
            'titulo': 'Agenda Médica y Control de Asistencia',
            'kpis': [
                ('Total Citas', str(len(citas))),
                ('Programadas', str(prog)),
                ('Asistieron', str(asist)),
                ('Inasistencias / Canceladas', str(cancel)),
            ],
            'columns': ['ID', 'Fecha', 'Hora', 'Paciente', 'Tutor', 'Especialista', 'Motivo de Consulta', 'Estado'],
            'rows': rows,
            'currency_cols': set(),
            'status_col': 7,
            'totals_row': None,
        }

    if modulo == 'fichas':
        fichas = list(FichaClinica.objects.select_related('mascota', 'veterinario', 'medicamento_fefo').all())
        con_med = sum(1 for f in fichas if f.medicamento_fefo_id)
        rows = [
            [
                f.id,
                _fmt_dt(f.fecha_atencion),
                f.mascota.nombre,
                f'Dr(a). {f.veterinario.nombre}',
                float(f.peso_registrado),
                float(f.temperatura_c),
                f.diagnostico,
                f.tratamiento,
                f'{f.medicamento_fefo.nombre} ({f.medicamento_fefo.codigo_lote})' if f.medicamento_fefo_id else 'Sin fármaco',
                f.cantidad_dispensada if f.medicamento_fefo_id else 0,
            ]
            for f in fichas
        ]
        return {
            'id': 'fichas',
            'sheet_name': 'Fichas Clinicas',
            'titulo': 'Historial de Fichas Clínicas y Trazabilidad Médica',
            'kpis': [
                ('Fichas Emitidas', str(len(fichas))),
                ('Con Dispensación FEFO', str(con_med)),
                ('Pacientes Atendidos', str(len({f.mascota_id for f in fichas}))),
            ],
            'columns': [
                'Ficha #', 'Fecha Atención', 'Paciente', 'Profesional', 'Peso (kg)',
                'Temp (°C)', 'Diagnóstico Clínico', 'Tratamiento Indicado', 'Lote FEFO', 'Unid.',
            ],
            'rows': rows,
            'currency_cols': set(),
            'status_col': None,
            'totals_row': None,
        }

    if modulo == 'farmacia':
        lotes = list(LoteMedicamento.objects.all())
        unidades = sum(l.stock_disponible for l in lotes)
        criticos = sum(1 for l in lotes if l.estado_fefo != 'FEFO_NORMAL' or l.stock_disponible <= 5)
        valor_total = sum((l.precio_unitario or 0) * l.stock_disponible for l in lotes)
        rows = [
            [
                l.codigo_lote,
                l.codigo_barras or '—',
                l.nombre,
                l.get_categoria_display(),
                l.fecha_vencimiento.strftime('%d/%m/%Y'),
                l.dias_para_vencer,
                l.stock_disponible,
                int(l.precio_unitario or 0),
                int((l.precio_unitario or 0) * l.stock_disponible),
                l.estado_fefo,
            ]
            for l in lotes
        ]
        return {
            'id': 'farmacia',
            'sheet_name': 'Farmacia FEFO',
            'titulo': 'Inventario Farmacéutico y Valorización — Norma FEFO',
            'kpis': [
                ('Total Lotes', str(len(lotes))),
                ('Unidades Totales', str(unidades)),
                ('Alertas Stock / FEFO', str(criticos)),
                ('Valorización Total', _fmt_clp(valor_total)),
            ],
            'columns': [
                'Código Lote', 'Código EAN', 'Medicamento / Insumo', 'Categoría',
                'Vencimiento FEFO', 'Días Rest.', 'Stock (u.)', 'Precio Unit. (CLP)', 'Valor Stock (CLP)', 'Estado FEFO',
            ],
            'rows': rows,
            'currency_cols': {7, 8},
            'status_col': 9,
            'totals_row': ['TOTAL INVENTARIO', '', '', '', '', '', unidades, '', valor_total, ''],
        }

    if modulo == 'cobros':
        cuentas = list(
            CuentaAtencion.objects.select_related('ficha__mascota__tutor')
            .prefetch_related('detalles', 'pagos')
            .all()
        )
        recaudado = 0
        pendiente = 0
        pagadas_count = 0
        rows = []
        for cta in cuentas:
            total = int(cta.total)
            aprobado = cta.pagos.filter(estado='APROBADO').first()
            ultimo_pago = cta.pagos.first()
            es_pagada = aprobado is not None
            if es_pagada:
                recaudado += total
                pagadas_count += 1
            else:
                pendiente += total
            items_txt = '; '.join(f'{d.cantidad}x {d.descripcion}' for d in cta.detalles.all()) or 'Sin ítems'
            rows.append([
                cta.id,
                cta.ficha_id,
                _fmt_dt(cta.creada_en),
                cta.ficha.mascota.nombre,
                cta.ficha.mascota.tutor.nombre_completo,
                items_txt,
                aprobado.orden_compra if aprobado else (ultimo_pago.orden_compra if ultimo_pago else '—'),
                aprobado.codigo_autorizacion if aprobado else '—',
                'PAGADA' if es_pagada else 'PENDIENTE',
                total,
            ])
        return {
            'id': 'cobros',
            'sheet_name': 'Cobros y Finanzas',
            'titulo': 'Reporte Financiero de Cuentas Clínicas y Transbank Webpay',
            'kpis': [
                ('Total Cuentas', str(len(cuentas))),
                ('Cuentas Pagadas', str(pagadas_count)),
                ('Recaudado Webpay', _fmt_clp(recaudado)),
                ('Saldo por Cobrar', _fmt_clp(pendiente)),
            ],
            'columns': [
                'Cuenta #', 'Ficha #', 'Fecha Emisión', 'Paciente', 'Tutor',
                'Servicios / Medicamentos', 'Orden Compra', 'Autorización TBK', 'Estado Pago', 'Total (CLP)',
            ],
            'rows': rows,
            'currency_cols': {9},
            'status_col': 8,
            'totals_row': ['TOTAL GENERAL', '', '', '', '', '', '', '', '', recaudado + pendiente],
        }

    if modulo == 'personal':
        usuarios = list(User.objects.select_related('perfil_colaborador').all().order_by('-is_superuser', 'username'))
        vets_por_email = {v.email.lower(): v for v in Veterinario.objects.all() if v.email}
        ultimas_nov = {}
        for nov in NovedadPersonal.objects.select_related('usuario').all():
            ultimas_nov.setdefault(nov.usuario_id, nov)

        activos = sum(1 for u in usuarios if u.is_active)
        rows = []
        for u in usuarios:
            vet = vets_por_email.get((u.email or '').lower())
            nov = ultimas_nov.get(u.id)
            perfil = getattr(u, 'perfil_colaborador', None)
            jornada_txt = perfil.get_tipo_jornada_display() if perfil else 'Full-Time (Jornada Completa)'
            online_txt = 'EN LINEA' if (perfil and perfil.en_linea_ahora) else 'DESCONECTADO'
            situacion = nov.tipo if nov else ('ACTIVO' if u.is_active else 'INACTIVO')
            rows.append([
                u.username,
                u.first_name or u.username,
                u.email or '—',
                'Administrador Root' if u.is_superuser else ('Veterinario' if vet else 'Equipo Clínico'),
                jornada_txt,
                vet.get_especialidad_display() if vet else 'Administración / Recepción',
                vet.telefono if vet and vet.telefono else '—',
                vet.fecha_ingreso.strftime('%d/%m/%Y') if vet and vet.fecha_ingreso else '—',
                situacion,
                online_txt,
            ])
        return {
            'id': 'personal',
            'sheet_name': 'Personal y RRHH',
            'titulo': 'Nómina de Usuarios, Jornadas Laborales y Conexión en Tiempo Real',
            'kpis': [
                ('Total Usuarios', str(len(usuarios))),
                ('Cuentas Habilitadas', str(activos)),
                ('Cuentas Inactivas', str(len(usuarios) - activos)),
                ('Novedades RRHH', str(NovedadPersonal.objects.count())),
            ],
            'columns': [
                'Usuario', 'Nombre Completo', 'Correo Institucional', 'Rol', 'Jornada / Contrato',
                'Especialidad / Área', 'WhatsApp', 'Fecha Ingreso', 'Situación Laboral', 'Conexión Ahora',
            ],
            'rows': rows,
            'currency_cols': set(),
            'status_col': 8,
            'totals_row': None,
        }

    if modulo == 'auditoria':
        eventos = list(RegistroAuditoria.objects.select_related('usuario')[:300])
        crit = sum(1 for e in eventos if e.nivel == 'CRITICO')
        adv = sum(1 for e in eventos if e.nivel == 'ADVERTENCIA')
        rows = [
            [
                _fmt_dt(e.creado_en),
                e.nivel,
                e.get_categoria_display(),
                e.usuario.username if e.usuario_id else (e.username_intentado or 'anónimo'),
                e.ip_origen or '—',
                e.ruta or '—',
                e.accion,
                e.detalle or '—',
            ]
            for e in eventos
        ]
        return {
            'id': 'auditoria',
            'sheet_name': 'Auditoria Seguridad',
            'titulo': 'Bitácora Oficial de Ciberseguridad y Eventos Auditados',
            'kpis': [
                ('Eventos Registrados', str(len(eventos))),
                ('Nivel Crítico', str(crit)),
                ('Advertencias', str(adv)),
                ('Informativos', str(len(eventos) - crit - adv)),
            ],
            'columns': ['Fecha / Hora', 'Nivel', 'Categoría', 'Actor', 'IP Origen', 'Ruta', 'Acción', 'Detalle'],
            'rows': rows,
            'currency_cols': set(),
            'status_col': 1,
            'totals_row': None,
        }

    raise ValueError(f'Módulo de reporte desconocido: {modulo}')


def resolver_datasets(modulo: str, es_admin: bool):
    if modulo == 'consolidado':
        orden = ['pacientes', 'agenda', 'fichas', 'farmacia']
        if es_admin:
            orden.extend(['cobros', 'personal', 'auditoria'])
        return [obtener_dataset_modulo(m) for m in orden]
    return [obtener_dataset_modulo(modulo)]


def _escribir_hoja_excel(ws, ds: dict, generado_por: str, rol_txt: str, ahora_str: str):
    ws.title = ds['sheet_name'][:31]
    ws.views.sheetView[0].showGridLines = True
    ncols = len(ds['columns'])
    last_letter = get_column_letter(ncols)

    navy_fill = PatternFill('solid', fgColor='0B1120')
    sub_fill = PatternFill('solid', fgColor='E2E8F0')
    kpi_fill = PatternFill('solid', fgColor='ECFDF5')
    header_fill = PatternFill('solid', fgColor='065F46')
    zebra_fill = PatternFill('solid', fgColor='F8FAFC')
    total_fill = PatternFill('solid', fgColor='0F172A')

    ok_fill = PatternFill('solid', fgColor='DCFCE7')
    warn_fill = PatternFill('solid', fgColor='FEF3C7')
    err_fill = PatternFill('solid', fgColor='FFE4E6')

    thin = Side(border_style='thin', color='CBD5E1')
    grid_border = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Row 1: Corporate Banner
    ws.merge_cells(f'A1:{last_letter}1')
    c_title = ws['A1']
    c_title.value = f"PETCARE CLOUD · {ds['titulo'].upper()}"
    c_title.fill = navy_fill
    c_title.font = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
    c_title.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    ws.row_dimensions[1].height = 30

    # Row 2: Metadata Bar
    ws.merge_cells(f'A2:{last_letter}2')
    c_meta = ws['A2']
    c_meta.value = (
        f"Emitido: {ahora_str} (Chile)   |   Generado por: {generado_por} ({rol_txt})   |   "
        f"Total filas: {len(ds['rows'])}"
    )
    c_meta.fill = sub_fill
    c_meta.font = Font(name='Calibri', size=9.5, italic=True, color='1E293B')
    c_meta.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    ws.row_dimensions[2].height = 20

    # Row 4: KPI Summary Strip
    ws.merge_cells(f'A4:{last_letter}4')
    kpi_texto = '   ·   '.join(f'{etq}: {val}' for etq, val in ds['kpis'])
    c_kpi = ws['A4']
    c_kpi.value = f'RESUMEN EJECUTIVO:   {kpi_texto}'
    c_kpi.fill = kpi_fill
    c_kpi.font = Font(name='Calibri', size=10, bold=True, color='065F46')
    c_kpi.alignment = Alignment(horizontal='left', vertical='center', indent=1)
    c_kpi.border = grid_border
    ws.row_dimensions[4].height = 22

    # Row 6: Table Headers
    header_row_idx = 6
    ws.row_dimensions[header_row_idx].height = 25
    for col_idx, col_name in enumerate(ds['columns'], start=1):
        cell = ws.cell(row=header_row_idx, column=col_idx, value=col_name)
        cell.fill = header_fill
        cell.font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = grid_border

    ws.freeze_panes = f'A{header_row_idx + 1}'

    # Data Rows
    row_cursor = header_row_idx + 1
    for idx, row_vals in enumerate(ds['rows']):
        ws.row_dimensions[row_cursor].height = 21
        es_par = idx % 2 == 1
        for col_idx, val in enumerate(row_vals, start=1):
            zero_idx = col_idx - 1
            cell = ws.cell(row=row_cursor, column=col_idx, value=val)
            cell.font = Font(name='Calibri', size=10, color='0F172A')
            cell.border = grid_border
            if es_par:
                cell.fill = zebra_fill

            if zero_idx in ds['currency_cols'] and isinstance(val, (int, float)):
                cell.number_format = '$#,##0'
                cell.alignment = Alignment(horizontal='right', vertical='center')
                cell.font = Font(name='Calibri', size=10, bold=True, color='0F172A')
            elif isinstance(val, (int, float)):
                cell.alignment = Alignment(horizontal='right', vertical='center')
            elif ds['status_col'] == zero_idx:
                estado_upper = str(val).upper()
                cell.alignment = Alignment(horizontal='center', vertical='center')
                if estado_upper in POSITIVE_STATES:
                    cell.fill = ok_fill
                    cell.font = Font(name='Calibri', size=9.5, bold=True, color='166534')
                elif estado_upper in WARNING_STATES:
                    cell.fill = warn_fill
                    cell.font = Font(name='Calibri', size=9.5, bold=True, color='92400E')
                elif estado_upper in DANGER_STATES:
                    cell.fill = err_fill
                    cell.font = Font(name='Calibri', size=9.5, bold=True, color='9F1239')
            else:
                cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=True)
        row_cursor += 1

    last_data_row = max(header_row_idx, row_cursor - 1)
    ws.auto_filter.ref = f'A{header_row_idx}:{last_letter}{last_data_row}'

    if ds['totals_row'] and ds['rows']:
        ws.row_dimensions[row_cursor].height = 24
        for col_idx, val in enumerate(ds['totals_row'], start=1):
            zero_idx = col_idx - 1
            cell = ws.cell(row=row_cursor, column=col_idx, value=val)
            cell.fill = total_fill
            cell.font = Font(name='Calibri', size=10.5, bold=True, color='FFFFFF')
            cell.border = grid_border
            if zero_idx in ds['currency_cols'] and isinstance(val, (int, float)):
                cell.number_format = '$#,##0'
                cell.alignment = Alignment(horizontal='right', vertical='center')
            elif isinstance(val, (int, float)):
                cell.alignment = Alignment(horizontal='right', vertical='center')
            else:
                cell.alignment = Alignment(horizontal='left', vertical='center')

    # Auto-calculate clean column widths
    for col_idx, col_name in enumerate(ds['columns'], start=1):
        letter = get_column_letter(col_idx)
        muestras = [len(str(col_name)) + 4]
        for r in ds['rows'][:80]:
            texto_celda = _fmt_clp(r[col_idx - 1]) if (col_idx - 1) in ds['currency_cols'] else str(r[col_idx - 1] or '')
            muestras.append(min(42, len(texto_celda) + 4))
        ws.column_dimensions[letter].width = max(12, min(42, max(muestras)))


def generar_excel_profesional(modulo: str, usuario):
    """Generate a formatted, multi-feature .xlsx workbook with SHA-256 integrity hash."""
    es_admin = bool(getattr(usuario, 'is_superuser', False))
    datasets = resolver_datasets(modulo, es_admin)
    ahora = timezone.localtime(timezone.now())
    ahora_str = ahora.strftime('%d/%m/%Y %H:%M')
    generado_por = getattr(usuario, 'username', 'sistema')
    rol_txt = 'Administrador Root' if es_admin else 'Equipo Clínico'

    wb = Workbook()
    # Remove default sheet after populating
    default_ws = wb.active

    if len(datasets) > 1:
        resumen_ws = wb.create_sheet(title='Resumen Ejecutivo')
        resumen_ws.merge_cells('A1:D1')
        resumen_ws['A1'] = 'PETCARE CLOUD — CONSOLIDADO EJECUTIVO DE GESTIÓN CLÍNICA'
        resumen_ws['A1'].fill = PatternFill('solid', fgColor='0B1120')
        resumen_ws['A1'].font = Font(name='Calibri', size=13, bold=True, color='FFFFFF')
        resumen_ws['A1'].alignment = Alignment(horizontal='left', vertical='center', indent=1)
        resumen_ws.row_dimensions[1].height = 30

        resumen_ws.merge_cells('A2:D2')
        resumen_ws['A2'] = f'Emitido: {ahora_str}   |   Usuario: {generado_por} ({rol_txt})   |   Hojas incluidas: {len(datasets)}'
        resumen_ws['A2'].fill = PatternFill('solid', fgColor='E2E8F0')
        resumen_ws['A2'].font = Font(name='Calibri', size=9.5, italic=True, color='1E293B')
        resumen_ws.row_dimensions[2].height = 20

        hdr_fill = PatternFill('solid', fgColor='065F46')
        thin = Side(border_style='thin', color='CBD5E1')
        bdr = Border(left=thin, right=thin, top=thin, bottom=thin)
        for idx, h in enumerate(['Módulo Clínico / Administrativo', 'Indicador Clave', 'Valor Actual', 'Registros en Hoja'], start=1):
            c = resumen_ws.cell(row=4, column=idx, value=h)
            c.fill = hdr_fill
            c.font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
            c.border = bdr
        resumen_ws.row_dimensions[4].height = 24

        r_idx = 5
        for ds in datasets:
            for k_etq, k_val in ds['kpis']:
                resumen_ws.cell(row=r_idx, column=1, value=ds['titulo']).border = bdr
                resumen_ws.cell(row=r_idx, column=2, value=k_etq).border = bdr
                c_v = resumen_ws.cell(row=r_idx, column=3, value=k_val)
                c_v.font = Font(name='Calibri', size=10, bold=True, color='065F46')
                c_v.alignment = Alignment(horizontal='right', vertical='center')
                c_v.border = bdr
                c_n = resumen_ws.cell(row=r_idx, column=4, value=len(ds['rows']))
                c_n.alignment = Alignment(horizontal='center', vertical='center')
                c_n.border = bdr
                r_idx += 1
        for col_l, width in [('A', 44), ('B', 28), ('C', 20), ('D', 18)]:
            resumen_ws.column_dimensions[col_l].width = width

    for ds in datasets:
        ws = wb.create_sheet()
        _escribir_hoja_excel(ws, ds, generado_por, rol_txt, ahora_str)

    wb.remove(default_ws)

    buf = BytesIO()
    wb.save(buf)
    contenido = buf.getvalue()
    sha256_hex = hashlib.sha256(contenido).hexdigest()
    stamp = ahora.strftime('%Y%m%d_%H%M')
    filename = f'petcare_{modulo}_{stamp}.xlsx'
    return contenido, sha256_hex, filename


def generar_pdf_profesional(modulo: str, usuario):
    """Generate an official landscape A4 clinical/financial PDF report with SHA-256 verification."""
    es_admin = bool(getattr(usuario, 'is_superuser', False))
    datasets = resolver_datasets(modulo, es_admin)
    ahora = timezone.localtime(timezone.now())
    ahora_str = ahora.strftime('%d/%m/%Y %H:%M')
    generado_por = _pdf_safe(getattr(usuario, 'username', 'sistema'))
    rol_txt = 'Administrador Root' if es_admin else 'Equipo Clinico'

    buf = BytesIO()
    page_w, page_h = landscape(A4)
    margin = 12 * mm
    usable_w = page_w - 2 * margin

    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=margin,
        rightMargin=margin,
        topMargin=margin,
        bottomMargin=14 * mm,
        title=f'PetCare Cloud - Reporte {modulo.upper()}',
        author='PetCare Cloud SaaS',
    )

    styles = getSampleStyleSheet()
    st_banner_title = ParagraphStyle(
        'BannerTitle',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=16,
        textColor=colors.white,
    )
    st_banner_sub = ParagraphStyle(
        'BannerSub',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5,
        leading=11,
        textColor=colors.HexColor('#A7F3D0'),
    )
    st_cell = ParagraphStyle(
        'CellText',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor('#0F172A'),
    )
    st_cell_bold = ParagraphStyle(
        'CellBold',
        parent=st_cell,
        fontName='Helvetica-Bold',
    )
    st_hdr = ParagraphStyle(
        'HdrText',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=7.8,
        leading=9.5,
        textColor=colors.white,
    )

    story = []

    for ds_idx, ds in enumerate(datasets):
        if ds_idx > 0:
            story.append(PageBreak())

        banner_html = (
            f"<b>PETCARE CLOUD - {_pdf_safe(ds['titulo']).upper()}</b><br/>"
            f"<font size='8' color='#A7F3D0'>Emitido: {ahora_str} (Chile) | Usuario: {generado_por} ({rol_txt}) | "
            f"Registros: {len(ds['rows'])}</font>"
        )
        banner_tbl = Table([[Paragraph(banner_html, st_banner_title)]], colWidths=[usable_w])
        banner_tbl.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#0B1120')),
            ('LEFTPADDING', (0, 0), (-1, -1), 12),
            ('RIGHTPADDING', (0, 0), (-1, -1), 12),
            ('TOPPADDING', (0, 0), (-1, -1), 9),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 9),
            ('LINEBELOW', (0, 0), (-1, -1), 2.5, colors.HexColor('#10B981')),
        ]))
        story.append(banner_tbl)
        story.append(Spacer(1, 3.5 * mm))

        if ds['kpis']:
            kpi_cells = [
                Paragraph(
                    f"<font size='7' color='#475569'>{escape(_pdf_safe(etq)).upper()}</font><br/>"
                    f"<b><font size='10' color='#065F46'>{escape(_pdf_safe(val))}</font></b>",
                    st_cell,
                )
                for etq, val in ds['kpis']
            ]
            kw = usable_w / len(kpi_cells)
            kpi_tbl = Table([kpi_cells], colWidths=[kw] * len(kpi_cells))
            kpi_tbl.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, -1), colors.HexColor('#F0FDF4')),
                ('BOX', (0, 0), (-1, -1), 0.6, colors.HexColor('#A7F3D0')),
                ('INNERGRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#D1FAE5')),
                ('LEFTPADDING', (0, 0), (-1, -1), 8),
                ('RIGHTPADDING', (0, 0), (-1, -1), 8),
                ('TOPPADDING', (0, 0), (-1, -1), 5),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 5),
            ]))
            story.append(kpi_tbl)
            story.append(Spacer(1, 3.5 * mm))

        ncols = len(ds['columns'])
        pesos = []
        for c_i, col_name in enumerate(ds['columns']):
            max_len = max(
                [len(col_name)] + [min(38, len(str(r[c_i] or ''))) for r in ds['rows'][:40]]
            )
            pesos.append(max(8, max_len))
        suma_pesos = sum(pesos) or 1
        col_widths = [(p / suma_pesos) * usable_w for p in pesos]

        table_data = [[Paragraph(escape(_pdf_safe(c)), st_hdr) for c in ds['columns']]]
        if not ds['rows']:
            empty_row = [Paragraph('Sin registros disponibles en este módulo.', st_cell)] + [''] * (ncols - 1)
            table_data.append(empty_row)
        else:
            for r in ds['rows']:
                fila_pdf = []
                for c_i, val in enumerate(r):
                    texto = _fmt_clp(val) if c_i in ds['currency_cols'] and isinstance(val, (int, float)) else str(val)
                    estilo_usado = st_cell_bold if (c_i in ds['currency_cols'] or c_i == ds['status_col']) else st_cell
                    fila_pdf.append(Paragraph(escape(_pdf_safe(texto[:220])), estilo_usado))
                table_data.append(fila_pdf)

            if ds['totals_row']:
                fila_tot = []
                for c_i, val in enumerate(ds['totals_row']):
                    texto = _fmt_clp(val) if c_i in ds['currency_cols'] and isinstance(val, (int, float)) else str(val)
                    fila_tot.append(Paragraph(escape(_pdf_safe(texto)), st_hdr))
                table_data.append(fila_tot)

        t_style = [
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#065F46')),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('GRID', (0, 0), (-1, -1), 0.4, colors.HexColor('#CBD5E1')),
            ('LEFTPADDING', (0, 0), (-1, -1), 4),
            ('RIGHTPADDING', (0, 0), (-1, -1), 4),
            ('TOPPADDING', (0, 0), (-1, -1), 4),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 4),
        ]
        if not ds['rows']:
            t_style.append(('SPAN', (0, 1), (-1, 1)))
        else:
            last_body_idx = len(table_data) - (2 if ds['totals_row'] else 1)
            for r_i in range(1, last_body_idx + 1):
                if r_i % 2 == 0:
                    t_style.append(('BACKGROUND', (0, r_i), (-1, r_i), colors.HexColor('#F8FAFC')))
            if ds['totals_row']:
                t_style.append(('BACKGROUND', (0, -1), (-1, -1), colors.HexColor('#0F172A')))

        data_tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
        data_tbl.setStyle(TableStyle(t_style))
        story.append(data_tbl)

    def _footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFont('Helvetica', 7.5)
        canvas.setFillColor(colors.HexColor('#64748B'))
        canvas.drawString(
            margin,
            7 * mm,
            _pdf_safe(f'PetCare Cloud SaaS - Documento Oficial Protegido | Emitido: {ahora_str} | Usuario: {generado_por}'),
        )
        canvas.drawRightString(page_w - margin, 7 * mm, f'Pagina {doc_obj.page}')
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    contenido = buf.getvalue()
    sha256_hex = hashlib.sha256(contenido).hexdigest()
    stamp = ahora.strftime('%Y%m%d_%H%M')
    filename = f'petcare_{modulo}_{stamp}.pdf'
    return contenido, sha256_hex, filename
