"""
Django settings for Drinks and Wins project.
Beverage e-commerce and informational website.
"""

import os
from pathlib import Path

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

IS_VERCEL = 'VERCEL' in os.environ or 'VERCEL_ENV' in os.environ

# SECRET_KEY must come from the environment in production. The old
# committed fallback value has been removed: it was public (the repo is
# public), so it must never be used again. On Vercel, a missing key is a
# hard error so the site never silently runs with a known key. Locally,
# a clearly labelled dev-only key is used instead.
SECRET_KEY = os.environ.get('SECRET_KEY')
if not SECRET_KEY:
    if IS_VERCEL:
        from django.core.exceptions import ImproperlyConfigured
        raise ImproperlyConfigured(
            'SECRET_KEY is not set. Set it in the Vercel environment '
            'variables; the site will not start without it.')
    SECRET_KEY = 'dev-only-insecure-key-do-not-use-in-production'

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.environ.get('DEBUG', 'False').lower() in {'1', 'true', 'yes', 'on'}

if not DEBUG:
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'config.settings')

DEFAULT_HOSTS = ['localhost', '127.0.0.1']
VERCEL_HOST = os.environ.get('VERCEL_URL') or os.environ.get('VERCEL_PROJECT_PRODUCTION_URL') or os.environ.get('VERCEL_BRANCH_URL')
if VERCEL_HOST:
    DEFAULT_HOSTS.append(VERCEL_HOST.replace('https://', '').replace('http://', ''))

ALLOWED_HOSTS = [host.strip() for host in os.environ.get('ALLOWED_HOSTS', ','.join(DEFAULT_HOSTS)).split(',') if host.strip()]
ALLOWED_HOSTS.extend(['.vercel.app', '.app.github.dev', '.now.sh'])
ALLOWED_HOSTS = list(dict.fromkeys(ALLOWED_HOSTS))

CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in os.environ.get('CSRF_TRUSTED_ORIGINS', '').split(',') if origin.strip()]
CSRF_TRUSTED_ORIGINS.extend(['https://the-hangover-ne58.vercel.app'])
if VERCEL_HOST:
    vercel_origin = f'https://{VERCEL_HOST.replace("https://", "").replace("http://", "")}'
    if vercel_origin not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(vercel_origin)
CSRF_TRUSTED_ORIGINS = list(dict.fromkeys(CSRF_TRUSTED_ORIGINS))


# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.humanize',
    'django.contrib.sitemaps',
    'whitenoise.runserver_nostatic',
    # Project apps
    'main',
    'products',
    'cart',
    'orders',
    'accounts',
    'payments',
    'delivery',
    'policies',
    'support',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'main.middleware.ContentSecurityPolicyMiddleware',
    'accounts.middleware.LoginRateLimitMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.media',
                'cart.context_processors.cart_total',
                'main.context_processors.site_settings',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'

# Database configuration - Supports DATABASE_URL for Postgres/MySQL in production
DATABASE_URL = os.environ.get('DATABASE_URL')
if DATABASE_URL:
    try:
        import dj_database_url
        DATABASES = {
            'default': dj_database_url.config(
                default=DATABASE_URL,
                conn_max_age=600,
                conn_health_checks=True,
            )
        }
    except ImportError:
        DB_PATH = BASE_DIR / 'db.sqlite3'
        DATABASES = {
            'default': {
                'ENGINE': 'django.db.backends.sqlite3',
                'NAME': DB_PATH,
            }
        }
else:
    if IS_VERCEL:
        DB_PATH = Path('/tmp/db.sqlite3')
        if not DB_PATH.exists() and (BASE_DIR / 'db.sqlite3').exists():
            try:
                import shutil
                shutil.copy2(BASE_DIR / 'db.sqlite3', DB_PATH)
            except Exception as e:
                print(f"[vercel] DB copy error: {e}")
    else:
        DB_PATH = BASE_DIR / 'db.sqlite3'

    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': DB_PATH,
        }
    }

# Authentication Backends - support username or email, case-insensitive
AUTHENTICATION_BACKENDS = [
    'accounts.backends.EmailOrUsernameModelBackend',
    'django.contrib.auth.backends.ModelBackend',
]

# Session configuration - signed_cookies for serverless compatibility
SESSION_ENGINE = 'django.contrib.sessions.backends.signed_cookies'
SESSION_COOKIE_AGE = 1209600  # 2 weeks
SESSION_COOKIE_SECURE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SECURE = False
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')


# Cache configuration
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
        'LOCATION': 'unique-snowflake',
    }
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

# Static files (CSS, JavaScript, Images)
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']

if IS_VERCEL:
    STATIC_ROOT = Path('/tmp/staticfiles')
else:
    STATIC_ROOT = BASE_DIR / 'staticfiles'

STATICFILES_STORAGE = 'whitenoise.storage.CompressedStaticFilesStorage'
WHITENOISE_USE_FINDERS = True


# Media files (user-uploaded product images)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Upload limits: the only file uploads are product images in admin.
# 5 MB is plenty for a product photo and stops oversized uploads.
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
DATA_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Logging: console only. On Vercel the function logs capture stdout;
# locally the same output appears in the runserver terminal. No log
# file is written, so no request data accumulates on disk.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'simple': {
            'format': '[{levelname}] {name}: {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
    },
    'loggers': {
        'django': {
            'handlers': ['console'],
            'level': 'INFO',
        },
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'django.security': {
            'handlers': ['console'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}

# Login redirect URLs (for Django auth)
LOGIN_REDIRECT_URL = 'main:home'
LOGOUT_REDIRECT_URL = 'main:home'
LOGIN_URL = 'accounts:login'

# Payments (see the payments app)
# PAYMENTS_MODE: 'demo' (default) uses clearly labelled simulated
# payments. 'production' requires an approved provider; simulated
# payments are refused there. Real UPI payments do not need
# PAYMENTS_MODE to change: when an order has no restricted products
# and the real QR image below is installed, that order is payable
# by real UPI even while the rest of the site stays in demo mode.
PAYMENTS_MODE = os.environ.get('PAYMENTS_MODE', 'demo').lower()
# Static path of the real UPI QR image, shown on the payment page
# for orders with no restricted products. The image is the store
# owner's own UPI QR; it must never be generated from a demo payload.
REAL_UPI_QR_STATIC_PATH = os.environ.get(
    'REAL_UPI_QR_STATIC_PATH', 'payments/upi-qr.png')
# REAL_UPI_ENABLED: real UPI payments are off unless this is
# set to 1. Real money must never start being collected just
# because the QR image file exists; this is the explicit switch
# (set it in Vercel Production when the store goes live with
# real payments) and the kill switch (unset it to go back to demo).
REAL_UPI_ENABLED = os.environ.get(
    'REAL_UPI_ENABLED', '').strip().lower() in ('1', 'true', 'yes')
PAYMENTS_QR_EXPIRY_MINUTES = int(os.environ.get('PAYMENTS_QR_EXPIRY_MINUTES', '30'))
# PAYMENT_VERIFICATION_NOTE: what customers are told about manual UTR
# verification on the payment page. It must stay honest: verification
# is done by a person checking the merchant account, so this wording
# promises no time and no automatic confirmation. Change the text
# (for example to add real service hours) with the
# PAYMENT_VERIFICATION_NOTE environment variable — no code change.
PAYMENT_VERIFICATION_NOTE = os.environ.get(
    'PAYMENT_VERIFICATION_NOTE',
    'Verification is manual: a member of the store team checks your '
    'transaction reference against the merchant account. Use the '
    '"Check Payment Status" button on this page to see the result, '
    'or write to support@thehangover.in with your order number.')
PAYMENTS_MAX_QUANTITY_PER_ITEM = int(os.environ.get('PAYMENTS_MAX_QUANTITY_PER_ITEM', '10'))

# Age restriction: the minimum age for restricted products (wine).
# 20 is the site rule until the legal requirement per delivery
# state is verified. Change with the MINIMUM_AGE environment variable.
MINIMUM_AGE = int(os.environ.get('MINIMUM_AGE', '20'))

# Owner dashboard access: only the account with this email may open
# the owner/product-manager dashboard (/accounts/dashboard/ and the
# product-management pages). Change with the OWNER_EMAIL environment
# variable. No password is stored here — sign-in still goes through
# Django's normal login.
OWNER_EMAIL = os.environ.get('OWNER_EMAIL', 'himanthd06@gmail.com').strip()

# Public site address, used for canonical URLs and social previews.
CANONICAL_HOST = os.environ.get(
    'CANONICAL_HOST', 'https://the-hangover-ne58.vercel.app')

# Production security: only on Vercel (HTTPS). Local development keeps
# plain-HTTP cookies so http://127.0.0.1:8000/ keeps working.
if IS_VERCEL:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = 'DENY'
    # HSTS: the live site is HTTPS-only (Vercel). One year, including
    # subdomains of the site host. Preload is NOT enabled: it is a
    # one-way door that needs the owner's explicit decision.
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = False

# security.W021 (HSTS preload) is silenced on purpose: submitting the
# domain to the browser preload list is permanent and irreversible,
# so it needs the owner's explicit decision, not a default.
SILENCED_SYSTEM_CHECKS = ['security.W021']
