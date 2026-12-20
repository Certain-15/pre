from config.settings.base import *

DEBUG = True
SHOW_ERROR_DETAILS = True

# Emails are printed in the terminal. Nothing is sent.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
