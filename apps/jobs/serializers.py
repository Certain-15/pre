from rest_framework import serializers

from apps.authentication.serializers import UserSummarySerializer
from apps.companies.serializers import CompanySummarySerializer
from apps.jobs.choices import ArtworkStatus, JobStatus

# MODULE 5, preflight. Is it built? Then remove the # from the lines below.
# from apps.preflight.serializers import CheckRunSerializer


class JobSerializer(serializers.Serializer):
    """The fields of a job, to add and read it. No rules here."""

    id = serializers.UUIDField(read_only=True)
    job_code = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=200)
    # Only the IDs come in. JobService checks the company and the contractor.
    company_id = serializers.UUIDField(write_only=True)
    contractor_id = serializers.UUIDField(write_only=True)
    company = CompanySummarySerializer(read_only=True)
    contractor = UserSummarySerializer(read_only=True)
    status = serializers.CharField(read_only=True)
    created_at = serializers.DateTimeField(read_only=True)


class JobUpdateSerializer(serializers.Serializer):
    """The job fields that can be updated via PATCH."""

    job_code = serializers.CharField(max_length=50, required=False)
    name = serializers.CharField(max_length=200, required=False)
    status = serializers.ChoiceField(choices=JobStatus.get_choices(), required=False)


class JobListFilterSerializer(serializers.Serializer):
    """The filters of GET jobs/. Each name is a Job field, plus search.

    Use it with partial=True, so a filter that was not sent is left out.
    """

    search = serializers.CharField(
        required=False, help_text="Search by job code or name."
    )
    status = serializers.ChoiceField(
        required=False,
        choices=JobStatus.get_choices(),
        help_text="Filter jobs by status.",
    )
    company_id = serializers.UUIDField(
        required=False, help_text="Filter jobs by company."
    )
    contractor_id = serializers.UUIDField(
        required=False, help_text="Filter jobs by contractor."
    )


class SpecFileSerializer(serializers.Serializer):
    """How a spec file is shown."""

    id = serializers.UUIDField(read_only=True)
    file_name = serializers.CharField(read_only=True)
    file_size = serializers.IntegerField(read_only=True)
    status = serializers.CharField(read_only=True)
    read_method = serializers.CharField(read_only=True)
    read_values = serializers.JSONField(read_only=True)
    uploaded_by = UserSummarySerializer(read_only=True)
    confirmed_by = UserSummarySerializer(read_only=True, allow_null=True)
    confirmed_at = serializers.DateTimeField(read_only=True, allow_null=True)
    created_at = serializers.DateTimeField(read_only=True)


class FileUploadRequestSerializer(serializers.Serializer):
    """Sent to start a direct S3 upload for a spec file or an artwork."""

    file_name = serializers.CharField(max_length=255)


class FileUploadedSerializer(serializers.Serializer):
    """Sent after the browser finishes uploading a file to S3."""

    file_size = serializers.IntegerField(min_value=0, required=False)


class ArtworkSlotSerializer(serializers.Serializer):
    """Fields of an artwork slot created when confirming a spec file."""

    id = serializers.UUIDField(read_only=True)
    number = serializers.IntegerField(min_value=1)
    label = serializers.CharField(max_length=100, required=False, allow_blank=True)
    width_in = serializers.DecimalField(max_digits=9, decimal_places=3)
    height_in = serializers.DecimalField(max_digits=9, decimal_places=3)
    bleed_in = serializers.DecimalField(max_digits=6, decimal_places=3)
    scale = serializers.IntegerField(min_value=1, required=False, default=1)
    colours = serializers.ListField(
        child=serializers.CharField(max_length=100), required=False, default=list
    )


class SpecFileConfirmSerializer(serializers.Serializer):
    """The confirmed artwork slots for a read spec file."""

    slots = ArtworkSlotSerializer(many=True, allow_empty=False)


class ArtworkListFilterSerializer(serializers.Serializer):
    """The filters of GET artwork-slots/{id}/artworks/."""

    status = serializers.ChoiceField(
        required=False,
        choices=ArtworkStatus.get_choices(),
        help_text="Filter artworks by status.",
    )


class ArtworkSerializer(serializers.Serializer):
    """How an artwork is shown."""

    id = serializers.UUIDField()
    version = serializers.IntegerField()
    file_name = serializers.CharField()
    status = serializers.CharField()
    comment = serializers.CharField()
    uploaded_by = UserSummarySerializer()
    decided_at = serializers.DateTimeField()
    created_at = serializers.DateTimeField()


class ArtworkDetailSerializer(ArtworkSerializer):
    """One artwork with its newest check results. Empty before the first run."""

    # MODULE 5, preflight. Is it built? Then remove the # from the lines below.
    # latest_run = CheckRunSerializer()


class SendBackSerializer(serializers.Serializer):
    """What is sent to send an artwork back."""

    comment = serializers.CharField(help_text="What the uploader has to change.")
