"""
Django settings for Krikbuzz Live (`config` project).
"""

from datetime import timedelta
import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables from backend/.env if present
load_dotenv(BASE_DIR / '.env')


def _env_bool(var_name: str, *, default: bool = False) -> bool:
    raw = os.environ.get(var_name)
    if raw is None or raw.strip() == '':
        return default
    return raw.strip().lower() in ('1', 'true', 'yes', 'on')


def _split_env_list(var_name: str, default: str = '') -> list[str]:
    raw = os.environ.get(var_name, default)
    return [item.strip() for item in raw.split(',') if item.strip()]


# Default DEBUG to False so production deployments fail safe if DJANGO_DEBUG is omitted.
DEBUG = _env_bool('DJANGO_DEBUG', default=False)

_raw_secret_key = (os.environ.get('DJANGO_SECRET_KEY') or '').strip()
_is_insecure_secret = (
    not _raw_secret_key
    or _raw_secret_key.startswith('django-insecure-')
    or 'replace-with' in _raw_secret_key.lower()
)

if not DEBUG:
    if _is_insecure_secret:
        raise RuntimeError(
            'A secure DJANGO_SECRET_KEY environment variable is required when DEBUG=False.'
        )
    SECRET_KEY = _raw_secret_key
else:
    # Local development generates a transient random key if none is configured rather than hardcoding one.
    SECRET_KEY = _raw_secret_key if not _is_insecure_secret else get_random_secret_key()


if DEBUG:
    ALLOWED_HOSTS = _split_env_list('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1')
    CORS_ALLOWED_ORIGINS = _split_env_list(
        'CORS_ALLOWED_ORIGINS',
        'http://localhost:5173,http://127.0.0.1:5173',
    )
    CSRF_TRUSTED_ORIGINS = _split_env_list(
        'CSRF_TRUSTED_ORIGINS',
        'http://localhost:5173,http://127.0.0.1:5173',
    )
else:
    ALLOWED_HOSTS = _split_env_list('DJANGO_ALLOWED_HOSTS', '')
    if not ALLOWED_HOSTS or '*' in ALLOWED_HOSTS:
        raise RuntimeError(
            'DJANGO_ALLOWED_HOSTS must list explicit hostnames (and not "*") when DEBUG=False.'
        )
    CORS_ALLOWED_ORIGINS = _split_env_list('CORS_ALLOWED_ORIGINS', '')
    CSRF_TRUSTED_ORIGINS = _split_env_list('CSRF_TRUSTED_ORIGINS', '')

CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_CREDENTIALS = True


# Application definition

INSTALLED_APPS = [
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Third-party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'corsheaders',
    'channels',
    # Local apps
    'accounts',
    'matches',
    'predictions',
    'chat',
    'ai_services',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'
ASGI_APPLICATION = 'config.asgi.application'


# Database (PostgreSQL via environment variables)
_db_password = os.environ.get('DB_PASSWORD', '')
if not DEBUG and not _db_password:
    raise RuntimeError('DB_PASSWORD environment variable is required when DEBUG=False.')

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.environ.get('DB_NAME', 'krikbuzz_live'),
        'USER': os.environ.get('DB_USER', 'postgres'),
        'PASSWORD': _db_password,
        'HOST': os.environ.get('DB_HOST', '127.0.0.1'),
        'PORT': os.environ.get('DB_PORT', '5432'),
    }
}


# Cache & Channels layer: Redis in production (or when USE_REDIS=True); in-memory locally without Redis.
REDIS_URL = (os.environ.get('REDIS_URL') or '').strip()
USE_REDIS = (not DEBUG) or _env_bool('USE_REDIS', default=False)

if USE_REDIS:
    if not REDIS_URL:
        if not DEBUG:
            raise RuntimeError('REDIS_URL environment variable is required when DEBUG=False.')
        REDIS_URL = 'redis://127.0.0.1:6379/0'
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.redis.RedisCache',
            'LOCATION': REDIS_URL,
        }
    }
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {
                'hosts': [REDIS_URL],
            },
        },
    }
else:
    CACHES = {
        'default': {
            'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
            'LOCATION': 'krikbuzz-local-cache',
        }
    }
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',
        },
    }


# Django REST Framework, throttling & SimpleJWT
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.AllowAny',
    ),
    'DEFAULT_THROTTLE_RATES': {
        'auth_signup': os.environ.get('THROTTLE_AUTH_SIGNUP', '10/hour'),
        'auth_login': os.environ.get('THROTTLE_AUTH_LOGIN', '20/minute'),
        'ai_ask': os.environ.get('THROTTLE_AI_ASK', '20/hour'),
        'ai_summary': os.environ.get('THROTTLE_AI_SUMMARY', '20/hour'),
    },
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(
        minutes=int(os.environ.get('JWT_ACCESS_TOKEN_LIFETIME_MINUTES', '60'))
    ),
    'REFRESH_TOKEN_LIFETIME': timedelta(
        days=int(os.environ.get('JWT_REFRESH_TOKEN_LIFETIME_DAYS', '7'))
    ),
    'AUTH_HEADER_TYPES': ('Bearer',),
}


# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True


# Static files (WhiteNoise for production static serving)
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'
STATIC_ROOT.mkdir(parents=True, exist_ok=True)
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': (
            'whitenoise.storage.CompressedStaticFilesStorage'
            if not DEBUG
            else 'django.contrib.staticfiles.storage.StaticFilesStorage'
        ),
    },
}


# Production HTTPS, cookie, HSTS, and reverse-proxy security settings
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    USE_X_FORWARDED_HOST = True
    SECURE_SSL_REDIRECT = _env_bool('DJANGO_SECURE_SSL_REDIRECT', default=True)
    SESSION_COOKIE_SECURE = _env_bool('DJANGO_SESSION_COOKIE_SECURE', default=True)
    CSRF_COOKIE_SECURE = _env_bool('DJANGO_CSRF_COOKIE_SECURE', default=True)
    SECURE_HSTS_SECONDS = int(os.environ.get('DJANGO_SECURE_HSTS_SECONDS', '31536000'))
    SECURE_HSTS_INCLUDE_SUBDOMAINS = _env_bool(
        'DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS',
        default=True,
    )
    SECURE_HSTS_PRELOAD = _env_bool('DJANGO_SECURE_HSTS_PRELOAD', default=True)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_REFERRER_POLICY = 'same-origin'


AUTH_USER_MODEL = 'accounts.User'

# AI Services (Gemini)
GEMINI_API_KEY = os.environ.get('GEMINI_API_KEY', '')
GEMINI_MODEL = os.environ.get('GEMINI_MODEL', 'gemini-2.5-flash')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'
