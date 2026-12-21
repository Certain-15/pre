from drf_yasg import openapi
from rest_framework.pagination import LimitOffsetPagination

# The paging parameters of every list, for the API docs.
PAGING_PARAMETERS = [
    openapi.Parameter(
        name, openapi.IN_QUERY, type=openapi.TYPE_INTEGER, description=description
    )
    for name, description in (
        ("limit", "Number of rows per page."),
        ("offset", "Number of rows to skip first."),
    )
]

# Only a short list that allows every row adds this one:
# manual_parameters=[*PAGING_PARAMETERS, ALL_ROWS_PARAMETER]
ALL_ROWS_PARAMETER = openapi.Parameter(
    "pagination",
    openapi.IN_QUERY,
    type=openapi.TYPE_BOOLEAN,
    description="Send false to get every row.",
)


class CustomLimitOffsetPagination(LimitOffsetPagination):
    """Pages for every list: ?limit= and ?offset=.

    ?pagination=false gives every row, but only on a list made with
    allow_all_rows=True. Any other list ignores it and stays paged.
    """

    default_limit = 10
    max_limit = 100

    def __init__(self, allow_all_rows=False):
        # True only for a short list, like a dropdown: every row in one answer.
        self.allow_all_rows = allow_all_rows

    def paginate_queryset(self, queryset, request, view=None):
        """Return one page of rows, or None when a short list asked for every row."""

        pagination = request.query_params.get("pagination", "true")
        if self.allow_all_rows and pagination.strip().lower() == "false":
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
