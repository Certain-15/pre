import logging

from django.apps import apps
from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.http import Http404, JsonResponse
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.serializers import as_serializer_error
from rest_framework.views import exception_handler

from apps.base.responses import BaseResponse, ErrorResponse

logger = logging.getLogger(__name__)

# The only texts a user ever sees for an error on our side.
SERVER_ERROR_MESSAGE = "Something went wrong. Please try again."
SERVICE_DOWN_MESSAGE = "Service unavailable. Please try again."


class CustomException(Exception):
    """A business rule failed. The message is shown to the user as it is.

    code is the fixed word the frontend checks, e.g. "checks_not_finished".
    """

    def __init__(
        self,
        message,
        code="bad_request",
        status_code=status.HTTP_400_BAD_REQUEST,
        fields=None,
    ):
        self.message = message
        self.code = code
        self.status_code = status_code
        self.fields = fields

        super().__init__(message)

    def __str__(self):
        return str(self.message)


class ExternalServiceError(Exception):
    """An outside service is down or busy: storage, the AI tool, the email sender.

    BaseTask retries it. Its own text is server-only: the user never sees it.
    """


def custom_exception_handler(exc, context):
    """Every API error ends here and leaves as an ErrorResponse.

    Errors the user caused (wrong input, a business rule, not found, not allowed)
    are shown as they are. Errors on our side (a bug, the database, an outside
    service) are hidden: the user gets a fixed message, the log gets the real one.
    """

    request = context["request"]

    if isinstance(exc, CustomException):
        return ErrorResponse(exc.message, exc.code, exc.status_code, exc.fields)

    if isinstance(exc, ExternalServiceError):
        return hidden_error(
            exc,
            request,
            SERVICE_DOWN_MESSAGE,
            "external_service_error",
            status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    if isinstance(exc, IntegrityError):
        constraint = get_broken_constraint(exc)
        # A unique rule that has its own error code is the user's mistake.
        # Any other database error is ours: it goes on to hidden_error below.
        if constraint and constraint.violation_error_code:
            return ErrorResponse(
                constraint.get_violation_error_message(),
                constraint.violation_error_code,
                status.HTTP_400_BAD_REQUEST,
            )

    # Django's own user errors become DRF's, with DRF's generic messages
    # (a model name from a failed .get() is never shown to the user).
    if isinstance(exc, (Http404, ObjectDoesNotExist)):
        exc = NotFound()
    elif isinstance(exc, DjangoPermissionDenied):
        exc = PermissionDenied()
    elif isinstance(exc, DjangoValidationError):
        exc = ValidationError(as_serializer_error(exc))

    # DRF's errors: 401, 403, 404, 405, 415, 429, wrong JSON, validation.
    drf_response = exception_handler(exc, context)
    if drf_response is None:
        return hidden_error(
            exc,
            request,
            SERVER_ERROR_MESSAGE,
            "server_error",
            status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    if isinstance(exc, ValidationError):
        response = ErrorResponse(
            "Please fix the errors below.",
            "validation_error",
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            fields=exc.detail,
        )
    else:
        response = ErrorResponse(
            str(exc.detail), exc.default_code, drf_response.status_code
        )

    # Keep the headers DRF sets for login and for "too many requests".
    for header in ("WWW-Authenticate", "Retry-After"):
        if header in drf_response:
            response[header] = drf_response[header]
    return response


def hidden_error(exc, request, message, code, status_code):
    """An error on our side: log the real one, answer with a fixed message.

    Production never shows the real error. Only where SHOW_ERROR_DETAILS is True
    (development and staging) is it added to the answer, under "debug".
    """

    logger.error(
        "%s on %s %s", code, request.method, request.get_full_path(), exc_info=exc
    )
    real_error = f"{type(exc).__name__}: {exc}"
    # Kept on the request for the logs module, which saves it with the request.
    getattr(request, "_request", request).server_error = real_error

    debug = {"error": real_error} if settings.SHOW_ERROR_DETAILS else None
    return ErrorResponse(message, code, status_code, debug=debug)


def get_broken_constraint(exc):
    """Return the model constraint that refused the row, or None.

    Its violation_error_message and violation_error_code are the answer, so the
    API and Django admin show the same text, written once in the model.
    """

    details = getattr(exc.__cause__, "diag", None)
    name = getattr(details, "constraint_name", None)
    for model in apps.get_models():
        for constraint in model._meta.constraints:
            if constraint.name == name:
                return constraint
    return None


def not_found(request, exception):
    """handler404: a URL that matches nothing answers in the same error shape."""

    return JsonResponse(
        BaseResponse.body(
            status.HTTP_404_NOT_FOUND,
            "Not found.",
            error=ErrorResponse.error("not_found"),
        ),
        status=status.HTTP_404_NOT_FOUND,
    )


def server_error(request):
    """handler500: an error outside the API views answers in the same shape.

    Django has already logged the full trace. The user gets the fixed message.
    """

    return JsonResponse(
        BaseResponse.body(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            SERVER_ERROR_MESSAGE,
            error=ErrorResponse.error("server_error"),
        ),
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )
