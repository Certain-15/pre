from django.apps import AppConfig


class BaseConfig(AppConfig):
    name = "apps.base"

    def ready(self):
        # Importing the file registers its check with Django.
        from apps.base import checks  # noqa: F401
