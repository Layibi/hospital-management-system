"""Production settings."""
import os

from .base import *  # noqa: F401,F403

# Production must never serve Django's debug traceback pages.
DEBUG = False


def _csv_env(name):
    """Read a comma-separated environment variable into a list of entries."""
    return [item.strip() for item in os.environ.get(name, '').split(',') if item.strip()]


# Render publishes the service hostname as RENDER_EXTERNAL_HOSTNAME; the leading
# dot on '.onrender.com' matches any subdomain, which covers renamed services.
# Extra hosts can be supplied via the ALLOWED_HOSTS env var (comma-separated).
ALLOWED_HOSTS = [*ALLOWED_HOSTS, '.onrender.com']
if os.environ.get('RENDER_EXTERNAL_HOSTNAME'):
    ALLOWED_HOSTS.append(os.environ['RENDER_EXTERNAL_HOSTNAME'])
ALLOWED_HOSTS += _csv_env('ALLOWED_HOSTS')

# Every entry must include a scheme -- Django 4.0+ rejects bare hosts and '*'
# with system check 4_0.E001, which stops the app from booting at all.
CSRF_TRUSTED_ORIGINS = [*CSRF_TRUSTED_ORIGINS, 'https://*.onrender.com']
if os.environ.get('RENDER_EXTERNAL_URL'):
    CSRF_TRUSTED_ORIGINS.append(os.environ['RENDER_EXTERNAL_URL'].rstrip('/'))

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

# Basic production security hardening.
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
