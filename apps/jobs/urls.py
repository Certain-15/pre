from django.urls import path

from apps.jobs import views

urlpatterns = [
    path("jobs/", views.JobListCreateView.as_view(), name="job-list"),
    path("jobs/<uuid:pk>/", views.JobDetailView.as_view(), name="job-detail"),
    path(
        "jobs/<uuid:pk>/spec-files/",
        views.SpecFileListCreateView.as_view(),
        name="spec-file-list",
    ),
    path(
        "spec-files/<uuid:pk>/uploaded/",
        views.SpecFileUploadedView.as_view(),
        name="spec-file-uploaded",
    ),
    path(
        "spec-files/<uuid:pk>/confirm/",
        views.SpecFileConfirmView.as_view(),
        name="spec-file-confirm",
    ),
    path(
        "artwork-slots/<uuid:pk>/artworks/",
        views.ArtworkListCreateView.as_view(),
        name="artwork-list",
    ),
    path(
        "artworks/<uuid:pk>/", views.ArtworkDetailView.as_view(), name="artwork-detail"
    ),
    path(
        "artworks/<uuid:pk>/uploaded/",
        views.ArtworkUploadedView.as_view(),
        name="artwork-uploaded",
    ),
    path(
        "artworks/<uuid:pk>/approve/",
        views.ArtworkApproveView.as_view(),
        name="artwork-approve",
    ),
    path(
        "artworks/<uuid:pk>/send-back/",
        views.ArtworkSendBackView.as_view(),
        name="artwork-send-back",
    ),
]
