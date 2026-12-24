import logging
from html import unescape
from smtplib import SMTPException

from django.core.mail import EmailMultiAlternatives, get_connection
from django.template.loader import render_to_string
from django.utils.html import strip_tags

from apps.base.exceptions import ExternalServiceError

logger = logging.getLogger(__name__)


class NotificationService:
    """The only code that sends a message to a user. Email only, for now."""

    @staticmethod
    def _build_email(name, recipient, context):
        """Return the email of one recipient, in HTML with a plain-text copy."""

        context = {**context, "recipient": recipient}
        folder = f"notifications/{name}"
        subject = render_to_string(f"{folder}/email_subject.txt", context).strip()
        html = render_to_string(f"{folder}/email_body.html", context)
        text = unescape(strip_tags(html)).strip()

        email = EmailMultiAlternatives(subject, text, to=[recipient.email])
        email.attach_alternative(html, "text/html")
        return email

    @classmethod
    def email_users(cls, name, recipients):
        """Email each recipient their own message, all over one connection.

        name is its folder in templates/notifications/, e.g. "login_code".
        recipients is a list of (user, context), also for one user.
        Raises ExternalServiceError if the email server is down or refuses.
        """

        emails = [
            cls._build_email(name, recipient, context)
            for recipient, context in recipients
        ]
        # Sent now, not in a task: a login code that fails must be told to the user.
        try:
            get_connection().send_messages(emails)
        except (SMTPException, OSError) as error:
            raise ExternalServiceError(f"Email not sent: {error}") from error

    @classmethod
    def email_users_if_possible(cls, name, recipients):
        """Like email_users, for a message about something that is already saved.

        A failed email is only logged. Returns True if it was sent.
        """

        try:
            cls.email_users(name, recipients)
        except ExternalServiceError:
            logger.exception("Email %s not sent", name)
            return False
        return True
