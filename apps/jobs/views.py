from drf_yasg.utils import no_body, swagger_auto_schema
from rest_framework import status

from apps.authentication.permissions import IsAdminOrProjectManager, IsAPIUser
from apps.base.pagination import PAGING_PARAMETERS
from apps.base.responses import PaginatedResponse, SuccessResponse
from apps.base.views import CustomAPIView
from apps.jobs.serializers import (
    ArtworkDetailSerializer,
    ArtworkListFilterSerializer,
    ArtworkSerializer,
    ArtworkSlotSerializer,
    FileUploadedSerializer,
    FileUploadRequestSerializer,
    JobListFilterSerializer,
    JobSerializer,
    JobUpdateSerializer,
    SendBackSerializer,
    SpecFileConfirmSerializer,
    SpecFileSerializer,
)
from apps.jobs.services import ArtworkService, JobService, SpecFileService


class JobListCreateView(CustomAPIView):
    """List the jobs the user may see, or create a job."""

    def get_permissions(self):
        # Every logged-in user may list. Only an admin or a project manager creates.
        is_create = self.request.method == "POST"
        return [IsAdminOrProjectManager() if is_create else IsAPIUser()]

    @swagger_auto_schema(
        query_serializer=JobListFilterSerializer,
        manual_parameters=PAGING_PARAMETERS,
        responses={
            200: "Returns filtered jobs, newest first, with pagination.",
            401: "not_authenticated: Authentication required.",
            422: "validation_error: Invalid status, company_id or contractor_id.",
        },
    )
    def get(self, request):
        # partial=True: a filter that was not sent is left out, not given a default.
        serializer = JobListFilterSerializer(data=request.query_params, partial=True)
        serializer.is_valid(raise_exception=True)
        jobs = JobService.list_jobs(request.user, filters=serializer.validated_data)
        # A long list: no allow_all_rows, so it is always paged.
        return PaginatedResponse(
            queryset=jobs, serializer_class=JobSerializer, request=request
        )

    @swagger_auto_schema(
        request_body=JobSerializer,
        responses={
            201: "Job created.",
            400: "job_code_taken: A job with this code already exists.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            422: "validation_error: Invalid job data, unknown company or contractor.",
        },
    )
    def post(self, request):
        serializer = JobSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        job = JobService.create_job(
            created_by=request.user, **serializer.validated_data
        )
        return SuccessResponse(
            data=JobSerializer(job).data,
            message="Job created.",
            status_code=status.HTTP_201_CREATED,
        )


class JobDetailView(CustomAPIView):
    """Retrieve or partially update a job."""

    def get_permissions(self):
        is_update = self.request.method == "PATCH"
        return [IsAdminOrProjectManager() if is_update else IsAPIUser()]

    @swagger_auto_schema(
        responses={
            200: JobSerializer,
            401: "not_authenticated: Authentication required.",
            404: "not_found: Job not found, or not assigned to this contractor.",
        },
    )
    def get(self, request, pk):
        job = JobService.get_job_for_user(request.user, pk)
        return SuccessResponse(data=JobSerializer(job).data)

    @swagger_auto_schema(
        request_body=JobUpdateSerializer,
        responses={
            200: "Job updated.",
            400: "job_code_taken: A job with this code already exists.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Job not found.",
            422: "validation_error: Invalid job data.",
        },
    )
    def patch(self, request, pk):
        job = JobService.get_job_for_user(request.user, pk)
        serializer = JobUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        job = JobService.update_job(job, **serializer.validated_data)
        return SuccessResponse(data=JobSerializer(job).data, message="Job updated.")


class SpecFileListCreateView(CustomAPIView):
    """List a job's spec files, or request an S3 upload link for a new one."""

    def get_permissions(self):
        is_create = self.request.method == "POST"
        return [IsAdminOrProjectManager() if is_create else IsAPIUser()]

    @swagger_auto_schema(
        manual_parameters=PAGING_PARAMETERS,
        responses={
            200: "Returns spec files for the job, newest first, with pagination.",
            401: "not_authenticated: Authentication required.",
            404: "not_found: Job not found, or not assigned to this contractor.",
        },
    )
    def get(self, request, pk):
        job = JobService.get_job_for_user(request.user, pk)
        spec_files = SpecFileService.list_spec_files(job)
        return PaginatedResponse(
            queryset=spec_files,
            serializer_class=SpecFileSerializer,
            request=request,
        )

    @swagger_auto_schema(
        request_body=FileUploadRequestSerializer,
        responses={
            201: "Upload link created. Upload the file straight to upload_url.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Job not found.",
            422: "validation_error: Invalid file_name.",
        },
    )
    def post(self, request, pk):
        job = JobService.get_job_for_user(request.user, pk)
        serializer = FileUploadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        spec_file, upload_url = SpecFileService.start_upload(
            job=job,
            file_name=serializer.validated_data["file_name"],
            uploaded_by=request.user,
        )
        return SuccessResponse(
            data={
                "spec_file": SpecFileSerializer(spec_file).data,
                "upload_url": upload_url,
            },
            message="Upload link created.",
            status_code=status.HTTP_201_CREATED,
        )


class SpecFileUploadedView(CustomAPIView):
    """The browser finished uploading the spec file: start reading it."""

    permission_classes = [IsAdminOrProjectManager]

    @swagger_auto_schema(
        request_body=FileUploadedSerializer,
        responses={
            200: "Upload received. Reading has started.",
            400: "spec_file_already_read: This spec file has already been read.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Spec file not found.",
            422: "validation_error: Invalid file_size.",
        },
    )
    def post(self, request, pk):
        spec_file = SpecFileService.get_spec_file_for_user(request.user, pk)
        serializer = FileUploadedSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        spec_file = SpecFileService.mark_uploaded(
            spec_file, **serializer.validated_data
        )
        return SuccessResponse(
            data=SpecFileSerializer(spec_file).data,
            message="Upload received. Reading has started.",
        )


class SpecFileConfirmView(CustomAPIView):
    """Confirm a read spec file and create its artwork slots."""

    permission_classes = [IsAdminOrProjectManager]

    @swagger_auto_schema(
        request_body=SpecFileConfirmSerializer,
        responses={
            200: "Spec file confirmed and artwork slots created.",
            400: "spec_file_not_read or artwork_slot_exists.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Spec file not found.",
            422: "validation_error: Invalid slot data.",
        },
    )
    def post(self, request, pk):
        spec_file = SpecFileService.get_spec_file_for_user(request.user, pk)
        serializer = SpecFileConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        spec_file, slots = SpecFileService.confirm(
            spec_file=spec_file,
            confirmed_by=request.user,
            slots=serializer.validated_data["slots"],
        )
        return SuccessResponse(
            data={
                "spec_file": SpecFileSerializer(spec_file).data,
                "slots": ArtworkSlotSerializer(slots, many=True).data,
            },
            message="Spec file confirmed.",
        )


class ArtworkListCreateView(CustomAPIView):
    """List artworks for a slot, or request an S3 upload link for a new version."""

    @swagger_auto_schema(
        query_serializer=ArtworkListFilterSerializer,
        manual_parameters=PAGING_PARAMETERS,
        responses={
            200: "Returns artworks for the slot, newest first, with pagination.",
            401: "not_authenticated: Authentication required.",
            404: "not_found: Artwork slot not found, or not in this user's jobs.",
            422: "validation_error: Invalid status filter.",
        },
    )
    def get(self, request, pk):
        slot = ArtworkService.get_slot_for_user(request.user, pk)
        serializer = ArtworkListFilterSerializer(
            data=request.query_params, partial=True
        )
        serializer.is_valid(raise_exception=True)
        artworks = ArtworkService.list_artworks(
            request.user, filters={**serializer.validated_data, "slot_id": slot.pk}
        )
        return PaginatedResponse(
            queryset=artworks,
            serializer_class=ArtworkSerializer,
            request=request,
        )

    @swagger_auto_schema(
        request_body=FileUploadRequestSerializer,
        responses={
            201: "Upload link created. Upload the file straight to upload_url.",
            400: "artwork_version_exists: This version was already uploaded.",
            401: "not_authenticated: Authentication required.",
            404: "not_found: Artwork slot not found, or not in this user's jobs.",
            422: "validation_error: Invalid file_name.",
        },
    )
    def post(self, request, pk):
        slot = ArtworkService.get_slot_for_user(request.user, pk)
        serializer = FileUploadRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        artwork, upload_url = ArtworkService.start_upload(
            slot=slot,
            file_name=serializer.validated_data["file_name"],
            uploaded_by=request.user,
        )
        return SuccessResponse(
            data={
                "artwork": ArtworkSerializer(artwork).data,
                "upload_url": upload_url,
            },
            message="Upload link created.",
            status_code=status.HTTP_201_CREATED,
        )


class ArtworkDetailView(CustomAPIView):
    """Show one artwork with its check results."""

    @swagger_auto_schema(
        responses={
            200: ArtworkDetailSerializer,
            401: "not_authenticated: Authentication required.",
            404: "not_found: Artwork not found, or not in this user's jobs.",
        },
    )
    def get(self, request, pk):
        artwork = ArtworkService.get_artwork_with_checks(request.user, pk)
        return SuccessResponse(data=ArtworkDetailSerializer(artwork).data)


class ArtworkUploadedView(CustomAPIView):
    """The browser finished the upload: start the 18 checks."""

    @swagger_auto_schema(
        request_body=FileUploadedSerializer,
        responses={
            200: "The checks have started.",
            400: "checks_already_finished: The checks are already finished.",
            401: "not_authenticated: Authentication required.",
            404: "not_found: Artwork not found, or not in this user's jobs.",
            422: "validation_error: Invalid file_size.",
        },
    )
    def post(self, request, pk):
        artwork = ArtworkService.get_artwork_for_user(request.user, pk)
        serializer = FileUploadedSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        artwork = ArtworkService.mark_uploaded(artwork, **serializer.validated_data)
        return SuccessResponse(
            data=ArtworkSerializer(artwork).data,
            message="Upload received. The checks have started.",
        )


class ArtworkApproveView(CustomAPIView):
    """Approve an artwork."""

    permission_classes = [IsAdminOrProjectManager]

    @swagger_auto_schema(
        request_body=no_body,
        responses={
            200: "Artwork approved.",
            400: "checks_not_finished: The checks are not finished, or it is decided.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Artwork not found.",
        },
    )
    def post(self, request, pk):
        artwork = ArtworkService.get_artwork_for_user(request.user, pk)
        artwork = ArtworkService.approve(artwork, decided_by=request.user)
        return SuccessResponse(
            data=ArtworkSerializer(artwork).data, message="Artwork approved."
        )


class ArtworkSendBackView(CustomAPIView):
    """Send an artwork back to its uploader with a comment."""

    permission_classes = [IsAdminOrProjectManager]

    @swagger_auto_schema(
        request_body=SendBackSerializer,
        responses={
            200: "Artwork sent back.",
            400: "checks_not_finished: The checks are not finished, or it is decided.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Artwork not found.",
            422: "validation_error: The comment is missing.",
        },
    )
    def post(self, request, pk):
        artwork = ArtworkService.get_artwork_for_user(request.user, pk)
        serializer = SendBackSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        artwork = ArtworkService.send_back(
            artwork, decided_by=request.user, **serializer.validated_data
        )
        return SuccessResponse(
            data=ArtworkSerializer(artwork).data, message="Artwork sent back."
        )
