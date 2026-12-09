"""Configuración común. Todo valor sensible se lee del entorno (SEC-18, SEC-25)."""

from datetime import timedelta
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)

ENTORNO = env("ENTORNO", default="dev")

SECRET_KEY = env("SECRET_KEY", default="")
if len(SECRET_KEY) < 50:
    # SEC-18: el arranque falla si falta la clave o es débil.
    raise ImproperlyConfigured("SECRET_KEY ausente o con menos de 50 caracteres.")

DEBUG = False
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "django.contrib.postgres",
    "django_otp",
    "django_otp.plugins.otp_totp",
    "axes",
    "apps.core",
    "apps.cuentas",
    "apps.auditoria",
    "apps.catalogos",
    "apps.ciudadanos",
    "apps.tramites",
    "apps.turnos",
    "apps.examenes",
    "apps.pagos",
    "apps.licencias",
    "apps.reportes",
]

MIDDLEWARE = [
    "apps.core.middleware.SaludMiddleware",
    "apps.core.middleware.ContextoPeticionMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.CabecerasSeguridadMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django_otp.middleware.OTPMiddleware",
    "apps.core.middleware.UsuarioContextoMiddleware",
    "apps.cuentas.middleware.SeguridadCuentaMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.ErroresNegocioMiddleware",
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.permisos",
            ],
            "builtins": ["apps.core.templatetags.impulso"],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {"default": env.db("DATABASE_URL", default="postgres://impulso_app:impulso@db:5432/impulso_transporte")}
DATABASES["default"]["ATOMIC_REQUESTS"] = False
DATABASES["default"]["CONN_MAX_AGE"] = 60

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "cuentas.Usuario"

# SEC-01: Argon2id como hasher principal.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

LOGIN_URL = "/login/"
LOGIN_REDIRECT_URL = "/"

# Internacionalización (RNF-07)
LANGUAGE_CODE = "es-ar"
TIME_ZONE = env("TIME_ZONE", default="America/Argentina/Cordoba")
USE_I18N = True
USE_TZ = True
USE_THOUSAND_SEPARATOR = True
FORMAT_MODULE_PATH = ["config.formats"]

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage",
        # Los estáticos son públicos: no heredan el 0640 de los documentos privados.
        "OPTIONS": {"file_permissions_mode": 0o644, "directory_permissions_mode": 0o755},
    },
}

# Documentos privados (SEC-10, SEC-14): fuera de STATIC_ROOT y sin MEDIA_URL pública.
DOCUMENTOS_ROOT = Path(env("DOCUMENTOS_ROOT", default=str(BASE_DIR / "data" / "private")))
DOCUMENTOS_MAX_BYTES = 10 * 1024 * 1024
# En producción Nginx sirve el archivo vía X-Accel-Redirect; en desarrollo lo sirve Django.
ARCHIVOS_X_ACCEL = env.bool("ARCHIVOS_X_ACCEL", default=True)
ARCHIVOS_X_ACCEL_PREFIJO = "/protegido/"
FILE_UPLOAD_PERMISSIONS = 0o640
FILE_UPLOAD_DIRECTORY_PERMISSIONS = 0o750
DATA_UPLOAD_MAX_MEMORY_SIZE = 12 * 1024 * 1024

# Sesión (SEC-06). La inactividad efectiva la fija el parámetro SESION_INACTIVIDAD_MIN.
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 30 * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

# 2FA (SEC-02): obligatorio para Administrador y Supervisor; para el resto según esta opción.
REQUIERE_2FA_OPERATIVOS = env.bool("REQUIERE_2FA_OPERATIVOS", default=True)
OTP_TOTP_ISSUER = "Impulso Transporte"

# Bloqueo por intentos (SEC-04, SEC-05)
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_CLIENT_IP_CALLABLE = "apps.core.red.ip_cliente"
AXES_LOCKOUT_CALLABLE = "apps.cuentas.views.respuesta_bloqueo"
AXES_RESET_ON_SUCCESS = True
AXES_VERBOSE = False
AXES_ENABLE_ADMIN = False
# Solo confiar en X-Real-IP cuando la petición viene de Nginx.
CONFIAR_X_REAL_IP = env.bool("CONFIAR_X_REAL_IP", default=True)

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

EMAIL_HOST = env("EMAIL_HOST", default="")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {"contexto": {"()": "apps.core.logs.FiltroContexto"}},
    "formatters": {"json": {"()": "apps.core.logs.FormateadorJSON"}},
    "handlers": {
        "consola": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["contexto"]},
    },
    "root": {"handlers": ["consola"], "level": env("LOG_LEVEL", default="INFO")},
    "loggers": {
        "django.request": {"handlers": ["consola"], "level": "ERROR", "propagate": False},
        "axes": {"handlers": ["consola"], "level": "WARNING", "propagate": False},
    },
}
