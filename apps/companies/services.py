from apps.base.services import BaseService
from apps.companies.models import Company


class CompanyService(BaseService):
    """Creates, updates and lists companies."""

    # A new filter or search field is one more Company field name here.
    FILTER_FIELDS = ("kind",)
    SEARCH_FIELDS = ("name", "email")

    @classmethod
    def list_companies(cls, filters=None):
        """Return the companies, newest first, with search and filters."""

        return cls.apply_filters(Company.objects.all(), filters)

    @staticmethod
    def get_company(company_id):
        """Return the company. The API answers 404 if there is none."""

        return Company.objects.get(pk=company_id)

    @staticmethod
    def create_company(name, kind, email=""):
        """Create the company, in one insert.

        A taken name is refused by the database, and the API error handler answers
        company_name_taken (400).
        """

        return Company.objects.create(name=name, kind=kind, email=email)

    @classmethod
    def update_company(cls, company, name=None, kind=None, email=None):
        """Save the sent fields that changed. A field left as None is not touched."""

        cls.save_changes(company, name=name, kind=kind, email=email)
        return company
