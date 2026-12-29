from django import forms

from apps.preflight.models import Rule
from apps.preflight.services import RuleService


class RuleAdminForm(forms.ModelForm):
    """The pass marks, with the service's rule on them."""

    class Meta:
        model = Rule
        fields = ("min_ppi", "size_tolerance_in", "large_image_gb")

    def clean(self):
        cleaned_data = super().clean()
        # Raised here, the error is shown beside the field.
        RuleService.validate_pass_marks(**cleaned_data)
        return cleaned_data
