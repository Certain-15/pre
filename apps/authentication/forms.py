import logging
from contextlib import contextmanager

from django import forms
from django.contrib.admin.forms import AdminAuthenticationForm

from apps.authentication.models import User
from apps.authentication.services import AuthService, PasswordService
from apps.authentication.throttling import IPRateThrottle
from apps.base.exceptions import (
    SERVICE_DOWN_MESSAGE,
    CustomException,
    ExternalServiceError,
)

logger = logging.getLogger(__name__)


@contextmanager
def show_service_errors():
    """Show the errors of a service on the form, as the API handler does in JSON."""

    try:
        yield
    except CustomException as error:
        raise forms.ValidationError(error.message, code=error.code) from error
    except ExternalServiceError as error:
        logger.warning("Outside service failed on a Django admin login: %s", error)
        raise forms.ValidationError(
            SERVICE_DOWN_MESSAGE, code="external_service_error"
        ) from error


class AdminLoginForm(AdminAuthenticationForm):
    """Django admin login step 1, through AuthService like every login."""

    def clean(self):
        email = self.cleaned_data.get("username")
        password = self.cleaned_data.get("password")
        if email and password:
            if not IPRateThrottle().allow_request(self.request, view=None):
                raise forms.ValidationError(
                    "Too many attempts. Try again in a minute.", code="throttled"
                )
            with show_service_errors():
                AuthService.request_login(email, password, login="admin")
        return self.cleaned_data


class AdminVerifyOTPForm(forms.Form):
    """Django admin login step 2: the emailed code."""

    otp = forms.CharField(
        label="Code",
        widget=forms.TextInput(
            attrs={
                "autocomplete": "one-time-code",
                "inputmode": "numeric",
                "autofocus": True,
            }
        ),
    )

    def __init__(self, *args, request, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request

    def clean(self):
        code = self.cleaned_data.get("otp")
        if code:
            email = self.request.session["admin_login_email"]
            with show_service_errors():
                self.user = AuthService.verify_login_otp(email, code, login="admin")
        return self.cleaned_data

    def get_user(self):
        return self.user


class UserAdminForm(forms.ModelForm):
    """The user fields and a password, with the service's password rules.

    The saved password is never shown. Left empty on an edit, it stays the same.
    """

    new_password = forms.CharField(
        label="Password",
        required=False,
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    class Meta:
        model = User
        fields = (
            "email",
            "first_name",
            "last_name",
            "role",
            "is_active",
            "is_superuser",
            "is_staff",
        )
        labels = {"is_superuser": "Is superuser", "is_staff": "Django admin access"}
        help_texts = {
            "is_superuser": "Can manage users. Always gets the Admin role.",
            "is_staff": "Only for superusers. Untick it to keep one out.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Allowed by default: unticked only for a superuser whose access is turned off.
        user = self.instance
        self.initial["is_staff"] = user.is_staff or not user.is_superuser
        self.fields["new_password"].help_text = (
            "Empty makes one. The user gets it by email."
            if self.instance._state.adding
            else "Empty keeps the current password."
        )

    def clean_email(self):
        # Emails are stored lowercase, so "already exists" must look for that.
        return self.cleaned_data["email"].lower()

    def clean(self):
        cleaned_data = super().clean()
        new_password = cleaned_data.get("new_password")
        if new_password:
            # The rules refuse a password that looks like the name or the email.
            names = ("email", "first_name", "last_name")
            user = User(**{name: cleaned_data.get(name, "") for name in names})
            PasswordService.validate_new_password(user, new_password)
        return cleaned_data
