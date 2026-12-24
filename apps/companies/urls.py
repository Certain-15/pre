from django.urls import path

from apps.companies import views

urlpatterns = [
    path("companies/", views.CompanyListCreateView.as_view(), name="company-list"),
    path(
        "companies/<uuid:pk>/",
        views.CompanyDetailView.as_view(),
        name="company-detail",
    ),
]
