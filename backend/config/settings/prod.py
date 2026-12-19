"""Production settings (Render)."""
from .base import *  # noqa: F401,F403

DEBUG = False

# Render terminates TLS at the proxy; trust the forwarded scheme.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True

# Never run in production with the development fallback key.
if SECRET_KEY == "insecure-dev-key-change-me":  # noqa: F405
    from django.core.exceptions import ImproperlyConfigured
    raise ImproperlyConfigured("Set SECRET_KEY (or use config.settings.production with DJANGO_SECRET_KEY).")
