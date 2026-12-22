from django.urls import path

from apps.authentication import views

urlpatterns = [
    path("login/", views.LoginView.as_view(), name="login"),
    path("token/refresh/", views.RefreshTokenView.as_view(), name="token-refresh"),
    path("reset-password/", views.ResetPasswordView.as_view(), name="reset-password"),
    path(
        "reset-password/confirm/",
        views.ResetPasswordConfirmView.as_view(),
        name="reset-password-confirm",
    ),
    path(
        "change-password/",
        views.ChangePasswordView.as_view(),
        name="change-password",
    ),
    path("users/", views.UserListView.as_view(), name="users"),
]
