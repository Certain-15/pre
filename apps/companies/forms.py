from django import forms

from apps.companies.models import Company


class CompanyAdminForm(forms.ModelForm):
    """Company fields for Django admin. Rules live in the model and CompanyService."""

    class Meta:
        model = Company
        fields = ("name", "kind", "email")
