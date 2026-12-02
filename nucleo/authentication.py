from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed


def registrar_latido_usuario(user):
    """Update real-time presence timestamp (throttled to at most once every 8 seconds per user)."""
    if not user or not getattr(user, 'is_authenticated', False):
        return
    try:
        from usuarios.models import PerfilColaborador

        ahora = timezone.now()
        perfil, created = PerfilColaborador.objects.get_or_create(
            usuario=user,
            defaults={'ultima_actividad': ahora},
        )
        if not created and (not perfil.ultima_actividad or (ahora - perfil.ultima_actividad).total_seconds() >= 8):
            PerfilColaborador.objects.filter(pk=perfil.pk).update(ultima_actividad=ahora)
    except Exception:
        pass


class ExpiringTokenAuthentication(TokenAuthentication):
    """Enforce maximum token lifetime and record real-time online presence heartbeats."""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        ttl_hours = int(getattr(settings, 'TOKEN_TTL_HOURS', 12) or 12)
        if ttl_hours > 0 and token.created < timezone.now() - timedelta(hours=ttl_hours):
            token.delete()
            raise AuthenticationFailed('La sesión expiró por seguridad. Inicia sesión nuevamente.')
        registrar_latido_usuario(user)
        return (user, token)
