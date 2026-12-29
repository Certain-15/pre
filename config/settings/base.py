"""Settings shared by every environment. The other files change only a few lines."""

import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

# os.environ["X"]: a line missing in .env stops the start and names the line.
SECRET_KEY = os.environ["SECRET_KEY"]
ALLOWED_HOSTS = os.environ["ALLOWED_HOSTS"].split(",")

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# Dates are saved in UTC. The frontend shows them in the user's own time.
TIME_ZONE = "UTC"
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# Production keeps this value: the user never sees the real error.
SHOW_ERROR_DETAILS = False

INSTALLED_APPS = [
    "apps.authentication.apps.PreflightAdminConfig",  # Django admin with our login
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_yasg",
    "apps.base",
    "apps.authentication",
    "apps.notifications",
    "apps.companies",
    "apps.jobs",
    "apps.preflight",
    # each module adds its own line here when it is built
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # module 7 (logs) adds its own line here, last
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],  # adds the log out button to the API docs
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["DB_NAME"],
        "USER": os.environ["DB_USER"],
        "PASSWORD": os.environ["DB_PASSWORD"],
        "HOST": os.environ["DB_HOST"],
        "PORT": os.environ["DB_PORT"],
    }
}

# The cache also counts wrong passwords, so every server must share one Redis.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": os.environ["REDIS_URL"],
    }
}

CELERY_BROKER_URL = os.environ["CELERY_BROKER_URL"]
# A worker that stops halfway gives its task back, and another worker runs it.
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True

FILES_BUCKET = os.environ["FILES_BUCKET"]

DEFAULT_FROM_EMAIL = os.environ["DEFAULT_FROM_EMAIL"]
EMAIL_HOST = os.environ["EMAIL_HOST"]
EMAIL_PORT = int(os.environ["EMAIL_PORT"])
EMAIL_HOST_USER = os.environ["EMAIL_HOST_USER"]
EMAIL_HOST_PASSWORD = os.environ["EMAIL_HOST_PASSWORD"]
EMAIL_USE_TLS = True

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    # every API needs a logged-in user unless the view says otherwise
    "DEFAULT_PERMISSION_CLASSES": ["apps.authentication.permissions.IsAPIUser"],
    "EXCEPTION_HANDLER": "apps.base.exceptions.custom_exception_handler",
    "DEFAULT_PAGINATION_CLASS": "apps.base.pagination.CustomLimitOffsetPagination",
    "DEFAULT_THROTTLE_RATES": {
        "auth": "5/min",  # each email: login, and every code check
        "otp": "1/min",  # each email: password reset codes
        "ip": "60/min",  # each IP: all of these together, and the Django admin login
    },
    # how many load balancers stand in front of the app: 0 on your own machine
    "NUM_PROXIES": 0,
}

# Django's own rules for a strong password
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

# the "Authorize" button of the API docs page
SWAGGER_SETTINGS = {
    "USE_SESSION_AUTH": False,
    "SECURITY_DEFINITIONS": {
        "Bearer": {"type": "apiKey", "name": "Authorization", "in": "header"}
    },
}

# Every line goes to the terminal, in every environment.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "standard": {"format": "%(asctime)s %(levelname)s %(name)s: %(message)s"}
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "standard"}
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    # Django's own setting prints only when DEBUG is on. This one always prints.
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False}
    },
}

# Set before the first migration. It is very hard to change later.
AUTH_USER_MODEL = "authentication.User"

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=1),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "CHECK_REVOKE_TOKEN": True,  # a new password ends every old login
}

SESSION_EXPIRE_AT_BROWSER_CLOSE = True

OTP = {
    "LENGTH": 6,
    "LOGIN_MINUTES": 5,
    "RESET_MINUTES": 15,
    "MAX_TRIES": 5,
}

LOGIN_BLOCK = {"MAX_FAILURES": 5, "MINUTES": 15}

# Every login: which roles may use it, and if only superusers with Django admin access
# may. After the password, all of them email a code.
LOGINS = {
    "api": {"roles": ["admin", "project_manager", "contractor"]},
    "admin": {"roles": ["admin"], "superuser": True},
    "docs": {"roles": ["admin"]},
}
