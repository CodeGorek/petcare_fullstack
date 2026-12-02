import base64
import hashlib
import hmac
import os
import struct
import time
from urllib.parse import quote

from django.core import signing
from reportlab.graphics import renderSVG
from reportlab.graphics.barcode import qr
from reportlab.graphics.shapes import Drawing

QR_SIGNING_SALT = 'petcare.qr.verificacion.v1'


def generar_secreto_base32(num_bytes: int = 20) -> str:
    """Generate an RFC 4648 Base32 secret compatible with Google/Microsoft Authenticator."""
    return base64.b32encode(os.urandom(num_bytes)).decode('ascii').rstrip('=')


def _normalizar_base32(secreto: str) -> bytes:
    limpio = (secreto or '').strip().replace(' ', '').upper()
    faltante = (-len(limpio)) % 8
    if faltante:
        limpio += '=' * faltante
    return base64.b32decode(limpio, casefold=True)


def calcular_totp(secreto_base32: str, timestamp: float | None = None, intervalo: int = 30) -> tuple[str, int]:
    """Compute a 6-digit RFC 6238 TOTP code and its time-step counter."""
    ts = int(time.time() if timestamp is None else timestamp)
    paso = ts // intervalo
    clave = _normalizar_base32(secreto_base32)
    msg = struct.pack('>Q', paso)
    digest = hmac.new(clave, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    bin_code = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF
    pin = f'{bin_code % 1_000_000:06d}'
    return pin, paso


def verificar_totp(secreto_base32: str, codigo: str, ultimo_paso_usado: int = 0) -> tuple[bool, int]:
    """Verify a 6-digit TOTP code with +-1 step clock-drift tolerance and anti-replay protection."""
    pin_ingresado = ''.join(ch for ch in str(codigo or '') if ch.isdigit())
    if len(pin_ingresado) != 6 or not secreto_base32:
        return False, ultimo_paso_usado

    ahora = int(time.time())
    paso_actual = ahora // 30
    for delta in (0, -1, 1):
        paso_prueba = paso_actual + delta
        if ultimo_paso_usado and paso_prueba <= ultimo_paso_usado:
            continue
        esperado, _ = calcular_totp(secreto_base32, timestamp=paso_prueba * 30)
        if hmac.compare_digest(esperado, pin_ingresado):
            return True, paso_prueba
    return False, ultimo_paso_usado


def construir_otpauth_uri(username: str, secreto_base32: str, issuer: str = 'PetCareCloud') -> str:
    etiqueta = quote(f'{issuer}:{username}')
    emisor = quote(issuer)
    return f'otpauth://totp/{etiqueta}?secret={secreto_base32}&issuer={emisor}&algorithm=SHA1&digits=6&period=30'


def crear_drawing_qr(texto: str, size_pt: float = 92.0) -> Drawing:
    """Create a ReportLab Drawing containing a crisp scannable QR code."""
    widget = qr.QrCodeWidget(str(texto))
    bounds = widget.getBounds()
    ancho = max(1.0, bounds[2] - bounds[0])
    alto = max(1.0, bounds[3] - bounds[1])
    drawing = Drawing(
        size_pt,
        size_pt,
        transform=[size_pt / ancho, 0, 0, size_pt / alto, 0, 0],
    )
    drawing.add(widget)
    return drawing


def generar_qr_svg_data_uri(texto: str, size_pt: float = 160.0) -> str:
    """Render a QR code as an inline data:image/svg+xml;base64 URI for React <img> tags."""
    drawing = crear_drawing_qr(texto, size_pt=size_pt)
    svg_str = renderSVG.drawToString(drawing)
    svg_bytes = svg_str.encode('utf-8') if isinstance(svg_str, str) else svg_str
    b64 = base64.b64encode(svg_bytes).decode('ascii')
    return f'data:image/svg+xml;base64,{b64}'


def firmar_documento_qr(payload: dict) -> str:
    """Sign a compact verification token embedded inside clinical PDF QR codes."""
    return signing.dumps(payload, salt=QR_SIGNING_SALT, compress=True)


def verificar_documento_qr(codigo: str) -> dict | None:
    """Validate a signed clinical QR token without exposing sensitive tutor personal data."""
    if not codigo:
        return None
    try:
        return signing.loads(codigo, salt=QR_SIGNING_SALT)
    except signing.BadSignature:
        return None
