from apps.base.choices import ChoiceEnum


class RoleChoices(ChoiceEnum):
    """Roles assigned to users."""

    ADMIN = ("admin", "Admin")
    PROJECT_MANAGER = ("project_manager", "Project Manager")
    CONTRACTOR = ("contractor", "Contractor")


class OTPPurposeChoices(ChoiceEnum):
    """Supported purposes for one-time passwords."""

    RESET_PASSWORD = ("reset_password", "Reset Password")
