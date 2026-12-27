from django import forms

from apps.jobs.models import Job


class JobAdminForm(forms.ModelForm):
    """The job fields that can change. The rules are in JobService."""

    class Meta:
        model = Job
        fields = ("job_code", "name", "status")
