from apps.base.choices import ChoiceEnum


class CompanyKind(ChoiceEnum):
    """What a company is to us."""

    CLIENT = ("client", "Client")
