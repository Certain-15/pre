from apps.base.choices import ChoiceEnum


class JobStatus(ChoiceEnum):
    OPEN = ("open", "Open")
    CLOSED = ("closed", "Closed")


class SpecFileStatus(ChoiceEnum):
    UPLOADING = ("uploading", "Uploading")
    READING = ("reading", "Reading")
    READ = ("read", "Read")
    READ_FAILED = ("read_failed", "Read failed")
    CONFIRMED = ("confirmed", "Confirmed")


class ArtworkStatus(ChoiceEnum):
    UPLOADING = ("uploading", "Uploading")
    CHECKING = ("checking", "Checking")
    CHECKED = ("checked", "Checked")
    CHECK_FAILED = ("check_failed", "Check failed")
    APPROVED = ("approved", "Approved")
    SENT_BACK = ("sent_back", "Sent back")
