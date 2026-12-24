from apps.base.choices import ChoiceEnum


class RoleChoices(ChoiceEnum):
    """Available roles for users."""

    ADMIN = ("admin", "Admin")
    PROJECT_MANAGER = ("project_manager", "Project Manager")
    CONTRACTOR = ("contractor", "Contractor")


class OTPPurpose(ChoiceEnum):
    """Available choices for OTP purpose."""

    LOGIN = ("login", "Login")
    RESET_PASSWORD = ("reset_password", "Reset Password")
