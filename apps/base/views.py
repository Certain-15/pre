from rest_framework.views import APIView


class CustomAPIView(APIView):
    """Parent of every API view.

    A view answers only with SuccessResponse or PaginatedResponse. It never builds
    an error: it lets the error rise, and the error handler answers.
    """
