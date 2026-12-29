from django.contrib import admin
from django.urls import include, path
from drf_yasg import openapi
from drf_yasg.views import get_schema_view
from rest_framework.permissions import AllowAny

from apps.authentication.views import (
    DocsLoginView,
    DocsLogoutView,
    VerifyDocsLoginOTPView,
    docs_login_required,
)

docs = get_schema_view(
    openapi.Info(title="Preflight Checker API", default_version="v1"),
    public=True,
    permission_classes=[AllowAny],
    authentication_classes=[],
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path(
        "api/docs/",
        docs_login_required(docs.with_ui("swagger", cache_timeout=0)),
        name="api-docs",
    ),
    path("api/docs/login/", DocsLoginView.as_view(), name="docs-login"),
    path(
        "api/docs/login/verify-otp/",
        VerifyDocsLoginOTPView.as_view(),
        name="docs-login-verify-otp",
    ),
    path("api/docs/logout/", DocsLogoutView.as_view(), name="docs-logout"),
    path("api/v1/auth/", include("apps.authentication.urls")),
    path("api/v1/", include("apps.companies.urls")),
    path("api/v1/", include("apps.jobs.urls")),
    path("api/v1/", include("apps.preflight.urls")),
]


# A URL that matches nothing answers in the common error shape (DEBUG off only).
handler404 = "apps.base.exceptions.not_found"
# An error outside the API views answers in the same shape, without its details.
handler500 = "apps.base.exceptions.server_error"
