from rest_framework.throttling import AnonRateThrottle, ScopedRateThrottle


class EmailRateThrottle(ScopedRateThrottle):
    """The limit of the view's throttle_scope, counted for each email.

    Not for each IP: many people can share one IP. A request without an email is
    counted by IP.
    """

    def get_ident(self, request):
        data = request.data
        email = data.get("email") if isinstance(data, dict) else None
        # Cut to the longest real email, so a huge one can't fill Redis.
        return str(email or "").strip().lower()[:254] or super().get_ident(request)


class IPRateThrottle(AnonRateThrottle):
    """A loose limit for each IP, so one computer can't keep the server busy."""

    scope = "ip"
