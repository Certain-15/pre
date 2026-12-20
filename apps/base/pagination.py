from drf_yasg import openapi
from rest_framework.pagination import LimitOffsetPagination

# The paging parameters of every list, for the API docs.
PAGING_PARAMETERS = [
    openapi.Parameter(name, openapi.IN_QUERY, type=kind, description=description)
    for name, kind, description in (
        ("limit", openapi.TYPE_INTEGER, "Number of rows per page."),
        ("offset", openapi.TYPE_INTEGER, "Number of rows to skip first."),
        ("pagination", openapi.TYPE_BOOLEAN, "Send false to get every row."),
    )
]


class CustomLimitOffsetPagination(LimitOffsetPagination):
    """Pages for every list: ?limit= and ?offset=, or ?pagination=false for all."""

    default_limit = 10
    max_limit = 100

    def paginate_queryset(self, queryset, request, view=None):
        """Return one page of rows, or None when the caller asked for every row."""

        pagination = request.query_params.get("pagination", "true")
        if pagination.strip().lower() == "false":
            return None

        return super().paginate_queryset(queryset, request, view=view)

    def get_pagination(self):
        """Return the "pagination" part of the answer for the page just cut."""

        return {
            "count": self.count,
            "limit": self.limit,
            "offset": self.offset,
            "next": self.get_next_link(),
            "previous": self.get_previous_link(),
        }
