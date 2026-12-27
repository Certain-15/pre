from rest_framework import serializers

from apps.companies.choices import CompanyKind


class CompanySummarySerializer(serializers.Serializer):
    """The few company fields shown inside another answer, such as a job."""

    id = serializers.UUIDField()
    name = serializers.CharField()


class CompanySerializer(serializers.Serializer):
    """The fields of a company, for create, update and read. No rules here."""

    id = serializers.UUIDField(read_only=True)
    name = serializers.CharField(max_length=150)
    kind = serializers.ChoiceField(choices=CompanyKind.get_choices())
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    created_at = serializers.DateTimeField(read_only=True)
    modified_at = serializers.DateTimeField(read_only=True)


class CompanyListFilterSerializer(serializers.Serializer):
    """The filters of GET companies/. Each name is a Company field, plus search.

    Use it with partial=True, so a filter that was not sent is left out.
    """

    search = serializers.CharField(
        required=False, help_text="Search by company name or email."
    )
    kind = serializers.ChoiceField(
        required=False,
        choices=CompanyKind.get_choices(),
        help_text="Filter by company kind.",
    )
