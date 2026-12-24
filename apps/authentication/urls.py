from django.urls import path

from apps.authentication import views

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path(
        "login/verify-otp/", views.VerifyLoginOTPView.as_view(), name="login-verify-otp"
    ),
    path("token/refresh/", views.RefreshTokenView.as_view(), name="token-refresh"),
    path("reset-password/", views.ResetPasswordView.as_view(), name="reset-password"),
    path(
        "reset-password/verify-otp/",
        views.VerifyResetPasswordOTPView.as_view(),
        name="reset-password-verify-otp",
    ),
    path(
        "change-password/", views.ChangePasswordView.as_view(), name="change-password"
    ),
    path("users/", views.UserListCreateView.as_view(), name="user-list"),
    path("users/<uuid:pk>/", views.UserDetailView.as_view(), name="user-detail"),
]
