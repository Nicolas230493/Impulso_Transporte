from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403
from .base import ALLOWED_HOSTS, ENTORNO, env

DEBUG = False
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("ALLOWED_HOSTS debe definirse explícitamente en producción.")
if ENTORNO == "dev":
    raise ImproperlyConfigured("config.settings.prod no puede usarse con ENTORNO=dev.")

# SEC-16: HTTPS obligatorio. Nginx termina TLS y reenvía X-Forwarded-Proto.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
SECURE_REDIRECT_EXEMPT = [r"^salud/$"]
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
