from django.apps import AppConfig
from django.contrib.admin import apps as admin_apps


class AuthenticationConfig(AppConfig):
    name = "apps.authentication"


class PreflightAdminConfig(admin_apps.AdminConfig):
    """Django admin with PreflightAdminSite, so every @admin.register uses it."""

    default = False  # INSTALLED_APPS names it; "apps.authentication" is the one above
    default_site = "apps.authentication.admin_site.PreflightAdminSite"
