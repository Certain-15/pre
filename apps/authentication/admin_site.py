from django.contrib import admin
from django.contrib.auth.views import LoginView, redirect_to_login
from django.shortcuts import redirect
from django.urls import path

from apps.authentication.forms import AdminLoginForm, AdminVerifyOTPForm
from apps.authentication.services import UserService


class AdminLoginView(LoginView):
    """Django admin login step 1: check the password and send the code."""

    form_class = AdminLoginForm
    template_name = "admin/login.html"

    def form_valid(self, form):
        # Step 2 reads the email only from here, so it can't be used on its own.
        self.request.session["admin_login_email"] = form.cleaned_data["username"]
        return redirect_to_login(self.get_redirect_url(), "admin:login-verify-otp")


class AdminVerifyOTPView(LoginView):
    """Django admin login step 2: check the code and log the superuser in."""

    form_class = AdminVerifyOTPForm
    template_name = "admin/login_otp.html"
    next_page = "admin:index"

    def dispatch(self, request, *args, **kwargs):
        if "admin_login_email" not in request.session:
            return redirect("admin:login")
        return super().dispatch(request, *args, **kwargs)

    def form_valid(self, form):
        del self.request.session["admin_login_email"]
        return super().form_valid(form)


class PreflightAdminSite(admin.AdminSite):
    """Django admin, only for superusers, with the emailed code after the password."""

    def has_permission(self, request):
        return UserService.has_django_admin_access(request.user)

    def get_urls(self):
        verify_otp_url = path(
            "login/verify-otp/", self.verify_login_otp, name="login-verify-otp"
        )
        return [verify_otp_url, *super().get_urls()]

    def login(self, request, extra_context=None):
        return self._render_login_step(request, AdminLoginView)

    def verify_login_otp(self, request):
        return self._render_login_step(request, AdminVerifyOTPView)

    def _render_login_step(self, request, view):
        """Show a login step in the admin layout, or the home if already logged in."""

        if request.method == "GET" and self.has_permission(request):
            return redirect("admin:index")

        request.current_app = self.name
        context = {
            **self.each_context(request),
            "title": "Log in",
            "app_path": request.get_full_path(),
            "username": request.user.get_username(),
        }
        return view.as_view(extra_context=context)(request)
