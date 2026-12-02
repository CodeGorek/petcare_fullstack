from datetime import timedelta
from django.conf import settings
from django.utils import timezone
from rest_framework.authentication import TokenAuthentication
from rest_framework.exceptions import AuthenticationFailed


class ExpiringTokenAuthentication(TokenAuthentication):
    """Enforce maximum token lifetime so unattended clinical sessions expire safely."""

    def authenticate_credentials(self, key):
        user, token = super().authenticate_credentials(key)
        ttl_hours = int(getattr(settings, 'TOKEN_TTL_HOURS', 12) or 12)
        if ttl_hours > 0 and token.created < timezone.now() - timedelta(hours=ttl_hours):
            token.delete()
            raise AuthenticationFailed('La sesión expiró por seguridad. Inicia sesión nuevamente.')
        return (user, token)
