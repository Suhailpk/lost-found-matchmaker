import os
from pathlib import Path
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent


SECRET_KEY = os.environ['DJANGO_SECRET_KEY']
DEBUG = os.getenv('DJANGO_DEBUG', '0') == '1'
ALLOWED_HOSTS = ['127.0.0.1', 'localhost']
AUTH_USER_MODEL = 'accounts.User'
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': ['rest_framework.authentication.SessionAuthentication'],
    'DEFAULT_PERMISSION_CLASSES': ['rest_framework.permissions.IsAuthenticated'],
}


INSTALLED_APPS = [
    'accounts', 'organizations', 'audit', 'inventory', 'claims', 'matching', 'operations', 'rest_framework',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'matching.upload_security.MatchingUploadSecurityMiddleware',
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


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': os.getenv('POSTGRES_DB', 'matchmaker'),
        'USER': os.getenv('POSTGRES_USER', 'matchmaker'),
        'PASSWORD': os.environ['POSTGRES_PASSWORD'],
        'HOST': os.getenv('POSTGRES_HOST', '127.0.0.1'),
        'PORT': os.getenv('POSTGRES_PORT', '55432'),
    }
}

# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/5.2/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'Asia/Kolkata'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/5.2/howto/static-files/

STATIC_URL = 'static/'

# Default primary key field type
# https://docs.djangoproject.com/en/5.2/ref/settings/#default-auto-field

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# Originals and moderated derivatives are served only through inventory access checks.
PRIVATE_ITEM_IMAGE_ROOT = Path(
    os.getenv("PRIVATE_ITEM_IMAGE_ROOT") or BASE_DIR / "private" / "item-images"
)


PRIVATE_CLAIM_EVIDENCE_ROOT = Path(
    os.getenv("PRIVATE_CLAIM_EVIDENCE_ROOT") or BASE_DIR / "private" / "claim-evidence"
)

# Private ephemeral spool directory for AI matching query uploads (never web-served or in Git).
MATCHING_QUERY_TEMP_ROOT = Path(
    os.getenv("MATCHING_QUERY_TEMP_ROOT") or BASE_DIR / "private" / "matching-tmp"
)

# Phase 4.15 API & provisional operational policy defaults (strict fail-closed outside debug/pilot).
MATCHING_API_ENABLED = os.getenv("MATCHING_API_ENABLED", "1" if DEBUG else "0") == "1"
MATCHING_ALLOW_PROVISIONAL_POLICY = (
    os.getenv("MATCHING_ALLOW_PROVISIONAL_POLICY", "1" if DEBUG else "0") == "1"
)
MATCHING_ALLOW_SINGLE_PROCESS_LIMITS = (
    os.getenv("MATCHING_ALLOW_SINGLE_PROCESS_LIMITS", "1" if DEBUG else "0") == "1"
)
MATCHING_MAX_QUERY_TEXT_CHARS = 512
MATCHING_MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MATCHING_MAX_MULTIPART_BYTES = MATCHING_MAX_UPLOAD_BYTES + 256 * 1024
MATCHING_RATE_LIMIT_PER_ACCOUNT = 5
MATCHING_RATE_LIMIT_PER_IP = 20
MATCHING_RATE_LIMIT_WINDOW_SECONDS = 60
MATCHING_MAX_CONCURRENT_INFERENCE = 1
MATCHING_INFERENCE_QUEUE_TIMEOUT_SECONDS = 0.0
MATCHING_REQUEST_DEADLINE_SECONDS = 30.0
MATCHING_TEMP_TTL_SECONDS = 1800
MATCHING_TRUSTED_PROXY_COUNT = 0
MATCHING_THRESHOLD_CONFIG_PATH = os.getenv("MATCHING_THRESHOLD_CONFIG_PATH") or None


# Phase 5.4 local prototype recovery. No real delivery or production identity
# verification is configured. The optional file backend is for an explicitly
# created private local mailbox, launched with umask 077.
PASSWORD_RESET_TIMEOUT = 3600
AUTH_RECOVERY_ORIGIN = os.getenv("AUTH_RECOVERY_ORIGIN", "http://127.0.0.1:5174")
_recovery_origin = urlsplit(AUTH_RECOVERY_ORIGIN)
if (_recovery_origin.scheme not in ("http", "https")
        or _recovery_origin.hostname not in ("localhost", "127.0.0.1")
        or _recovery_origin.username or _recovery_origin.password
        or _recovery_origin.path not in ("", "/") or _recovery_origin.query or _recovery_origin.fragment):
    raise ImproperlyConfigured("Account recovery requires a trusted local frontend origin.")
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DEFAULT_FROM_EMAIL = "matchmaker@local.test"
if DEBUG and os.getenv("AUTH_LOCAL_MAIL_DIR"):
    mailbox = Path(os.environ["AUTH_LOCAL_MAIL_DIR"])
    if (not mailbox.is_absolute() or not mailbox.is_dir() or mailbox.is_symlink()
            or mailbox.stat().st_uid != os.geteuid() or mailbox.stat().st_mode & 0o077):
        raise ImproperlyConfigured("Create a private local recovery mailbox with mode 0700 before starting.")
    EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
    EMAIL_FILE_PATH = str(mailbox)
