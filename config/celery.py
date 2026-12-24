import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

app = Celery("preflight_checker")

# Every setting that starts with CELERY_ in config/settings/ is used here.
app.config_from_object("django.conf:settings", namespace="CELERY")

# Finds tasks.py in every app of INSTALLED_APPS.
app.autodiscover_tasks()
