from django.urls import path

from apps.preflight import views

urlpatterns = [
    path("preflight/rules/", views.RuleDetailView.as_view(), name="rule-detail"),
]
