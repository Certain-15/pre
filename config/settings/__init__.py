"""Loads .env, then the one settings file named by DJANGO_ENV."""

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

# A value already set on the server wins over .env.
load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")

DJANGO_ENV = os.getenv("DJANGO_ENV")

if DJANGO_ENV == "development":
    from config.settings.development import *
elif DJANGO_ENV == "staging":
    from config.settings.staging import *
elif DJANGO_ENV == "production":
    from config.settings.production import *
else:
    raise ImproperlyConfigured("DJANGO_ENV must be development, staging or production")
