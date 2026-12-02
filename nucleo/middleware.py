import time
from collections import defaultdict, deque
from threading import Lock
from django.conf import settings
from django.http import HttpResponse, JsonResponse

from nucleo.security import registrar_auditoria


SUSPICIOUS_PATH_MARKERS = (
    '/.env',
    '/.git',
    '/wp-admin',
    '/wp-login',
    '/phpmyadmin',
    '/etc/passwd',
    '../',
    '..\\',
    '<script',
)


class SimpleCorsMiddleware:
    """Attach explicit CORS headers when CORS_ALLOWED_ORIGINS is configured."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        allowed = getattr(settings, 'CORS_ALLOWED_ORIGINS', [])
        origin = request.META.get('HTTP_ORIGIN')
        origin_allowed = bool(origin and origin in allowed)

        if request.method == 'OPTIONS' and origin_allowed:
            response = HttpResponse(status=204)
        else:
            response = self.get_response(request)

        if origin_allowed:
            response['Access-Control-Allow-Origin'] = origin
            response['Access-Control-Allow-Credentials'] = 'true'
            response['Access-Control-Allow-Methods'] = 'GET, POST, PUT, PATCH, DELETE, OPTIONS'
            response['Access-Control-Allow-Headers'] = 'Authorization, Content-Type, X-CSRFToken'
            response['Access-Control-Expose-Headers'] = 'Content-Disposition, X-Integrity-SHA256'
            response['Vary'] = 'Origin'
        return response


class RateLimitMiddleware:
    """Protect backend endpoints from request bursts when RATE_LIMIT_PER_MIN > 0."""

    _hits = defaultdict(deque)
    _lock = Lock()

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        limit = int(getattr(settings, 'RATE_LIMIT_PER_MIN', 0) or 0)
        if limit > 0:
            forwarded = request.META.get('HTTP_X_FORWARDED_FOR', '')
            ip = (forwarded.split(',')[0].strip() if forwarded else request.META.get('REMOTE_ADDR')) or 'unknown'
            now = time.monotonic()
            cutoff = now - 60.0
            with self._lock:
                bucket = self._hits[ip]
                while bucket and bucket[0] < cutoff:
                    bucket.popleft()
                if len(bucket) >= limit:
                    return JsonResponse(
                        {'detail': 'Demasiadas solicitudes (Rate Limit activo). Reintenta en unos segundos.'},
                        status=429,
                    )
                bucket.append(now)
        return self.get_response(request)


class SecurityHeadersMiddleware:
    """Enforce defense-in-depth HTTP headers, anti-caching for clinical APIs, and WAF path-probe logging."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        raw_path = (request.get_full_path() or request.path or '').lower()
        if any(marker in raw_path for marker in SUSPICIOUS_PATH_MARKERS):
            registrar_auditoria(
                request,
                categoria='WAF_ALERTA',
                nivel='CRITICO',
                accion='Sondeo de ruta o parámetro malicioso bloqueado',
                detalle=f'Método {request.method} bloqueado por regla WAF en {request.path[:180]}',
            )
            if request.path.startswith('/api/'):
                response = JsonResponse(
                    {'detail': 'Ruta bloqueada por políticas de ciberseguridad (404).', 'codigo': 'WAF_BLOCK_404'},
                    status=404,
                )
            else:
                response = HttpResponse('404 - Recurso no disponible.', status=404, content_type='text/plain; charset=utf-8')
        else:
            response = self.get_response(request)

        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('X-Frame-Options', 'DENY')
        response.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.setdefault('Permissions-Policy', 'camera=(self), microphone=(), geolocation=(), payment=(self), usb=()')
        response.setdefault('Cross-Origin-Opener-Policy', 'same-origin')

        is_api = request.path.startswith('/api/')
        if is_api:
            response['Content-Security-Policy'] = (
                "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; "
                "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            )
            if '/ver-foto/' not in request.path:
                response['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
                response['Pragma'] = 'no-cache'
        else:
            response.setdefault(
                'Content-Security-Policy',
                "default-src 'self'; "
                "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
                "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://fonts.googleapis.com; "
                "font-src 'self' https://cdn.jsdelivr.net https://fonts.gstatic.com data:; "
                "img-src 'self' https: data: blob:; "
                "frame-ancestors 'none'; base-uri 'self'",
            )

        return response
