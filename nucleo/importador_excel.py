from datetime import date, datetime
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from farmacia.models import LoteMedicamento
from pacientes.models import Mascota, Tutor


PLANTILLAS = {
    'farmacia': {
        'titulo': 'PLANTILLA OFICIAL DE CARGA MASIVA — FARMACIA NORMA FEFO',
        'instrucciones': (
            'Completa desde la fila 5 hacia abajo. Categorías válidas: MEDICAMENTO, VACUNA_BIO, INSUMO. '
            'Formato fecha vencimiento: YYYY-MM-DD.'
        ),
        'headers': [
            'codigo_lote',
            'codigo_barras',
            'nombre',
            'categoria',
            'presentacion',
            'fecha_vencimiento',
            'stock_disponible',
            'precio_unitario',
        ],
        'ejemplos': [
            ['LOT-2027-A1', '7800001122334', 'Amoxicilina + Ácido Clavulánico 250mg', 'MEDICAMENTO', 'Caja 14 comp.', '2027-09-30', 30, 8900],
            ['LOT-2027-V9', '7800009988776', 'Vacuna Óctuple Canina', 'VACUNA_BIO', 'Dosis 1 ml', '2027-06-15', 20, 14500],
        ],
    },
    'pacientes': {
        'titulo': 'PLANTILLA OFICIAL DE CARGA MASIVA — TUTORES Y PACIENTES',
        'instrucciones': (
            'Completa desde la fila 5 hacia abajo. RUT chileno con guion (ej. 18456789-K). '
            'Especies: CANINO, FELINO, EXOTICO. Sexo: M o H.'
        ),
        'headers': [
            'tutor_rut',
            'tutor_nombre',
            'tutor_telefono',
            'tutor_email',
            'tutor_direccion',
            'mascota_nombre',
            'especie',
            'raza',
            'sexo',
            'fecha_nacimiento',
            'peso_kg',
            'microchip',
        ],
        'ejemplos': [
            [
                '18456789-K',
                'Carolina Muñoz',
                '+56987654321',
                'carolina.munoz@correo.cl',
                'Av. Alemania 850, Temuco',
                'Luna',
                'CANINO',
                'Golden Retriever',
                'H',
                '2023-04-12',
                '22.5',
                '900098765432101',
            ],
        ],
    },
}


def generar_plantilla_excel(tipo: str):
    if tipo not in PLANTILLAS:
        raise ValueError('Tipo de plantilla inválido. Usa "farmacia" o "pacientes".')
    cfg = PLANTILLAS[tipo]
    wb = Workbook()
    ws = wb.active
    ws.title = f'Plantilla_{tipo}'

    ncols = len(cfg['headers'])
    last_col = get_column_letter(ncols)

    ws.merge_cells(f'A1:{last_col}1')
    ws['A1'] = cfg['titulo']
    ws['A1'].fill = PatternFill('solid', fgColor='0B1120')
    ws['A1'].font = Font(name='Calibri', size=12, bold=True, color='FFFFFF')
    ws['A1'].alignment = Alignment(horizontal='left', vertical='center', indent=1)
    ws.row_dimensions[1].height = 28

    ws.merge_cells(f'A2:{last_col}2')
    ws['A2'] = cfg['instrucciones']
    ws['A2'].fill = PatternFill('solid', fgColor='ECFDF5')
    ws['A2'].font = Font(name='Calibri', size=9.5, italic=True, color='065F46')
    ws.row_dimensions[2].height = 20

    thin = Side(border_style='thin', color='CBD5E1')
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)
    hdr_fill = PatternFill('solid', fgColor='065F46')

    ws.row_dimensions[4].height = 24
    for idx, h in enumerate(cfg['headers'], start=1):
        c = ws.cell(row=4, column=idx, value=h)
        c.fill = hdr_fill
        c.font = Font(name='Calibri', size=10, bold=True, color='FFFFFF')
        c.alignment = Alignment(horizontal='center', vertical='center')
        c.border = bdr
        ws.column_dimensions[get_column_letter(idx)].width = max(16, len(h) + 6)

    for r_i, ejemplo in enumerate(cfg['ejemplos'], start=5):
        for c_i, val in enumerate(ejemplo, start=1):
            cell = ws.cell(row=r_i, column=c_i, value=val)
            cell.border = bdr

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue(), f'plantilla_petcare_{tipo}.xlsx'


def _parse_fecha(valor) -> date:
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    txt = str(valor or '').strip()
    for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%d-%m-%Y'):
        try:
            return datetime.strptime(txt, fmt).date()
        except ValueError:
            continue
    raise ValueError(f'Fecha inválida "{txt}" (usa YYYY-MM-DD).')


def importar_desde_excel(data: bytes, tipo: str):
    """Validate binary .xlsx signature and import rows for farmacia FEFO or pacientes/tutores."""
    if tipo not in PLANTILLAS:
        return False, 'Tipo de importación inválido (usa "farmacia" o "pacientes").', None
    if not data or len(data) < 16 or not data.startswith(b'PK\x03\x04'):
        return False, 'Archivo rechazado: no posee firma binaria válida de libro Excel (.xlsx).', None
    if len(data) > 8 * 1024 * 1024:
        return False, 'El archivo Excel supera el máximo permitido de 8 MB.', None

    try:
        wb = load_workbook(BytesIO(data), data_only=True)
        ws = wb.active
    except Exception:
        return False, 'No se pudo abrir el archivo Excel (.xlsx corrupto o malformado).', None

    all_rows = list(ws.iter_rows(values_only=True))
    expected_first = PLANTILLAS[tipo]['headers'][0]
    header_idx = None
    for i, r in enumerate(all_rows[:12]):
        first_cell = str(r[0] if r and r[0] is not None else '').strip().lower()
        if first_cell == expected_first:
            header_idx = i
            break
    if header_idx is None:
        return (
            False,
            f'No se encontró la fila de encabezados requerida ("{expected_first}"). Descarga la plantilla oficial.',
            None,
        )

    creados = 0
    actualizados = 0
    errores = []

    for row_num, r in enumerate(all_rows[header_idx + 1:], start=header_idx + 2):
        if not r or all(v is None or str(v).strip() == '' for v in r):
            continue
        try:
            if tipo == 'farmacia':
                codigo_lote = str(r[0] or '').strip()
                codigo_barras = str(r[1] or '').strip()
                nombre = str(r[2] or '').strip()
                categoria = str(r[3] or 'MEDICAMENTO').strip().upper()
                presentacion = str(r[4] or 'Envase estándar').strip()
                fecha_venc = _parse_fecha(r[5])
                stock = int(r[6] if r[6] is not None else 0)
                precio = int(r[7]) if (len(r) > 7 and r[7] not in (None, '')) else None

                existente = LoteMedicamento.objects.filter(codigo_lote=codigo_lote).first()
                if existente:
                    existente.codigo_barras = codigo_barras
                    existente.nombre = nombre
                    existente.categoria = categoria
                    existente.presentacion = presentacion
                    existente.fecha_vencimiento = fecha_venc
                    existente.stock_disponible = stock
                    if precio is not None:
                        existente.precio_unitario = precio
                    existente.full_clean()
                    existente.save()
                    actualizados += 1
                else:
                    nuevo = LoteMedicamento(
                        codigo_lote=codigo_lote,
                        codigo_barras=codigo_barras,
                        nombre=nombre,
                        categoria=categoria,
                        presentacion=presentacion,
                        fecha_vencimiento=fecha_venc,
                        stock_disponible=stock,
                        precio_unitario=precio,
                        activo=True,
                    )
                    nuevo.full_clean()
                    nuevo.save()
                    creados += 1
            else:
                rut = str(r[0] or '').strip().upper().replace('.', '').replace(' ', '')
                t_nombre = str(r[1] or '').strip()
                t_tel = str(r[2] or '').strip()
                t_email = str(r[3] or '').strip().lower()
                t_dir = str(r[4] or '').strip()
                m_nombre = str(r[5] or '').strip()
                especie = str(r[6] or 'CANINO').strip().upper()
                raza = str(r[7] or 'Mestizo').strip()
                sexo = str(r[8] or 'M').strip().upper()[:1]
                f_nac = _parse_fecha(r[9])
                peso = Decimal(str(r[10] or '5.0'))
                chip = str(r[11] if len(r) > 11 and r[11] is not None else '').strip()

                tutor = Tutor.objects.filter(rut=rut).first()
                if not tutor:
                    tutor = Tutor(
                        rut=rut,
                        nombre_completo=t_nombre,
                        telefono=t_tel,
                        email=t_email,
                        direccion=t_dir,
                        activo=True,
                    )
                    tutor.save()

                mascota_exist = Mascota.objects.filter(tutor=tutor, nombre__iexact=m_nombre).first()
                if mascota_exist:
                    mascota_exist.especie = especie
                    mascota_exist.raza = raza
                    mascota_exist.sexo = sexo
                    mascota_exist.fecha_nacimiento = f_nac
                    mascota_exist.peso_kg = peso
                    if chip:
                        mascota_exist.microchip = chip
                    mascota_exist.save()
                    actualizados += 1
                else:
                    Mascota.objects.create(
                        tutor=tutor,
                        nombre=m_nombre,
                        especie=especie,
                        raza=raza,
                        sexo=sexo,
                        fecha_nacimiento=f_nac,
                        peso_kg=peso,
                        microchip=chip,
                        activo=True,
                    )
                    creados += 1
        except Exception as exc:
            errores.append(f'Fila {row_num}: {exc}')

    return True, '', {
        'tipo': tipo,
        'creados': creados,
        'actualizados': actualizados,
        'errores': errores[:25],
    }
