from rest_framework.renderers import TemplateHTMLRenderer


class DocsLoginRenderer(TemplateHTMLRenderer):
    """Renders the Login form and converts errors returned in JSON
    to be displayed by template."""

    template_name = "docs/login.html"
    exception_template_names = ["docs/login.html"]

    def render(self, data, accepted_media_type=None, renderer_context=None):
        request = renderer_context["request"]
        response = renderer_context["response"]
        error = None

        # catch serializer errors on the email or code field and custom exceptions
        if isinstance(data, dict) and response.status_code >= 400:
            fields = data.get("error", {}).get("fields", {})
            field_errors = fields.get("email") or fields.get("otp") or [None]
            error = field_errors[0] or data.get("status", {}).get("message")

        context = {
            "email": request.data.get("email", ""),
            "next": request.data.get("next") or request.query_params.get("next", ""),
            "error": error,
        }
        return super().render(context, accepted_media_type, renderer_context)


class DocsVerifyOTPRenderer(DocsLoginRenderer):
    """The same page with the code instead of the email and password."""

    template_name = "docs/login_otp.html"
    exception_template_names = ["docs/login_otp.html"]
