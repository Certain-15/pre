from rest_framework import status
from rest_framework.response import Response

from apps.base.pagination import CustomLimitOffsetPagination


class BaseResponse(Response):
    """Parent of every API answer. It builds the "status" part, the same for all."""

    def __init__(self, status_code, message, **parts):
        super().__init__(self.body(status_code, message, **parts), status=status_code)

    @staticmethod
    def body(status_code, message, **parts):
        """Return the answer as a dict: "status" first, then the given parts."""

        return {"status": {"code": status_code, "message": message}, **parts}


class SuccessResponse(BaseResponse):
    """One thing: create, update, open one, or an action.

    {"status": {"code": 201, "message": "Company created."}, "data": {...}}
    """

    def __init__(self, data=None, message=None, status_code=status.HTTP_200_OK):
        super().__init__(status_code, message, data=data)


class PaginatedResponse(BaseResponse):
    """A list. One page is read from the database and only that page is serialized.

    {"status": {...}, "data": [...],
     "pagination": {"count", "limit", "offset", "next", "previous"}}
    allow_all_rows=True only for a short list, like a dropdown: there
    ?pagination=false gives every row, and "pagination" is null.
    """

    def __init__(
        self, queryset, serializer_class, request, message=None, allow_all_rows=False
    ):
        paginator = CustomLimitOffsetPagination(allow_all_rows=allow_all_rows)
        page = paginator.paginate_queryset(queryset, request)
        rows = queryset if page is None else page

        super().__init__(
            status.HTTP_200_OK,
            message,
            data=serializer_class(rows, many=True).data,
            pagination=None if page is None else paginator.get_pagination(),
        )


class ErrorResponse(BaseResponse):
    """An error. Only the error handler builds it: views and services raise.

    {"status": {"code": 400, "message": "..."}, "error": {"code": "..."}}
    "error" also has "fields" for wrong input, and "debug" outside production.
    """

    def __init__(self, message, code, status_code, fields=None, debug=None):
        super().__init__(status_code, message, error=self.error(code, fields, debug))

    @staticmethod
    def error(code, fields=None, debug=None):
        """Return the "error" part. code is the fixed word the frontend checks."""

        error = {"code": code}
        if fields is not None:
            error["fields"] = fields
        if debug is not None:
            error["debug"] = debug
        return error
