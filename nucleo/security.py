import hashlib
from io import BytesIO
import re

from pypdf import PdfReader


SUSPICIOUS_IMAGE_PATTERNS = (
    b'<script',
    b'<?php',
    b'javascript:',
    b'onerror=',
    b'onload=',
)

DANGEROUS_PDF_TOKENS = (
    b'/JavaScript',
    b'/JS',
    b'/Launch',
    b'/RichMedia',
    b'/SubmitForm',
    b'/ImportData',
)


def obtener_ip_cliente(request) -> str:
    if request is None:
        return ''
    forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
    ip = (forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')) or 'unknown'
    return ip[:64]


def limpiar_ruta_auditoria(ruta: str) -> str:
    limpia = re.sub(r'[\x00-\x1f\x7f<>"]', '', str(ruta or ''))
    return limpia[:250]


def registrar_auditoria(
    request=None,
    *,
    usuario=None,
    username_intentado='',
    categoria='AUTENTICACION',
    nivel='INFO',
    accion='',
    detalle='',
    ruta='',
):
    """Persist a security or operational audit entry without disrupting clinical transactions."""
    try:
        from nucleo.models import RegistroAuditoria

        actor = usuario
        if actor is None and request is not None:
            req_user = getattr(request, 'user', None)
            if req_user is not None and getattr(req_user, 'is_authenticated', False):
                actor = req_user

        ruta_final = limpiar_ruta_auditoria(ruta or (getattr(request, 'path', '') if request is not None else ''))
        RegistroAuditoria.objects.create(
            usuario=actor,
            username_intentado=str(username_intentado or '')[:150],
            categoria=categoria,
            nivel=nivel,
            accion=str(accion or '')[:180],
            detalle=str(detalle or '')[:1500],
            ruta=ruta_final,
            ip_origen=obtener_ip_cliente(request),
        )
    except Exception:
        pass


def validar_firma_imagen(data: bytes, ext: str):
    """Verify binary magic bytes match the declared image extension and contain no active script payloads."""
    if not data or len(data) < 12:
        return False, 'El archivo de imagen está vacío o corrupto.'

    ext = (ext or '').lower()
    es_jpeg = data.startswith(b'\xff\xd8\xff')
    es_png = data.startswith(b'\x89PNG\r\n\x1a\n')
    es_gif = data.startswith((b'GIF87a', b'GIF89a'))
    es_webp = data.startswith(b'RIFF') and data[8:12] == b'WEBP'

    firmas_por_ext = {
        '.jpg': es_jpeg,
        '.jpeg': es_jpeg,
        '.png': es_png,
        '.gif': es_gif,
        '.webp': es_webp,
    }
    if not firmas_por_ext.get(ext, False):
        return (
            False,
            'Firma binaria inválida (Magic Bytes no coinciden con el formato de imagen declarado).',
        )

    muestra_min = data[:4096].lower()
    for patron in SUSPICIOUS_IMAGE_PATTERNS:
        if patron in muestra_min:
            return False, 'Archivo bloqueado por ciberseguridad: se detectó contenido ejecutable embebido.'

    return True, ''


def validar_y_extraer_pdf(data: bytes, max_mb: int = 10):
    """Validate PDF header, reject embedded JavaScript/Launch actions, and extract clean clinical text."""
    if not data or len(data) < 8:
        return False, 'El archivo PDF está vacío o incompleto.', None
    if len(data) > max_mb * 1024 * 1024:
        return False, f'El archivo PDF supera el máximo permitido de {max_mb} MB.', None
    if not data.lstrip()[:5].startswith(b'%PDF-'):
        return False, 'Firma binaria inválida: el archivo no corresponde a un documento PDF real (%PDF-).', None

    for token in DANGEROUS_PDF_TOKENS:
        if re.search(re.escape(token) + rb'(?![A-Za-z])', data):
            return (
                False,
                f'Documento bloqueado por ciberseguridad: contiene acciones activas prohibidas ({token.decode()}).',
                None,
            )

    try:
        reader = PdfReader(BytesIO(data), strict=False)
        if reader.is_encrypted:
            return False, 'No se permiten archivos PDF cifrados con contraseña para análisis clínico.', None
        total_paginas = len(reader.pages)
        if total_paginas == 0 or total_paginas > 150:
            return False, 'El PDF debe contener entre 1 y 150 páginas.', None

        fragmentos = []
        for page in reader.pages[:20]:
            extraido = (page.extract_text() or '').strip()
            if extraido:
                fragmentos.append(extraido)
        texto_completo = '\n\n'.join(fragmentos)
        texto_limpio = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', texto_completo)[:6000]
    except Exception:
        return False, 'No se pudo procesar la estructura interna del PDF (archivo dañado o malformado).', None

    sha256_hex = hashlib.sha256(data).hexdigest()
    return True, '', {
        'paginas': total_paginas,
        'tamano_bytes': len(data),
        'sha256_hash': sha256_hex,
        'texto_extraido': texto_limpio,
        'escaneo_seguridad': 'LIMPIO_SIN_SCRIPTS',
    }


def validar_fortaleza_password(password: str):
    """Enforce baseline password strength for clinical and reception staff accounts."""
    pwd = str(password or '')
    if len(pwd) < 8:
        return 'La contraseña debe tener al menos 8 caracteres.'
    if not re.search(r'[A-Z]', pwd):
        return 'La contraseña debe incluir al menos una letra mayúscula.'
    if not re.search(r'[a-z]', pwd):
        return 'La contraseña debe incluir al menos una letra minúscula.'
    if not re.search(r'\d', pwd):
        return 'La contraseña debe incluir al menos un número.'
    return ''
