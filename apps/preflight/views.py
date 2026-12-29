from drf_yasg.utils import swagger_auto_schema

from apps.authentication.permissions import IsAdmin
from apps.base.responses import SuccessResponse
from apps.base.views import CustomAPIView
from apps.preflight.serializers import RuleSerializer
from apps.preflight.services import RuleService


class RuleDetailView(CustomAPIView):
    """Read or change the pass marks."""

    permission_classes = [IsAdmin]

    @swagger_auto_schema(
        responses={
            200: RuleSerializer,
            401: "not_authenticated, token_not_valid or authentication_failed.",
            403: "permission_denied: Not an Admin.",
        },
    )
    def get(self, request):
        rules = RuleService.get_rules()
        return SuccessResponse(data=RuleSerializer(rules).data)

    @swagger_auto_schema(
        request_body=RuleSerializer,
        responses={
            200: RuleSerializer,
            401: "not_authenticated, token_not_valid or authentication_failed.",
            403: "permission_denied: Not an Admin.",
            422: "validation_error: A pass mark is not a number, or is 0 or less.",
        },
    )
    def patch(self, request):
        serializer = RuleSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        rules = RuleService.update_rules(**serializer.validated_data)
        return SuccessResponse(
            data=RuleSerializer(rules).data, message="Pass marks saved."
        )
