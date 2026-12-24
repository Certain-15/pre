from drf_yasg.utils import swagger_auto_schema
from rest_framework import status

from apps.authentication.permissions import IsAdminOrProjectManager
from apps.base.pagination import ALL_ROWS_PARAMETER, PAGING_PARAMETERS
from apps.base.responses import PaginatedResponse, SuccessResponse
from apps.base.views import CustomAPIView
from apps.companies.serializers import CompanyListFilterSerializer, CompanySerializer
from apps.companies.services import CompanyService


class CompanyListCreateView(CustomAPIView):
    """List the companies, or add one."""

    permission_classes = [IsAdminOrProjectManager]

    @swagger_auto_schema(
        query_serializer=CompanyListFilterSerializer,
        manual_parameters=[*PAGING_PARAMETERS, ALL_ROWS_PARAMETER],
        responses={
            200: "Returns filtered companies, newest first, with pagination.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            422: "validation_error: Invalid kind filter.",
        },
    )
    def get(self, request):
        # partial=True: a filter that was not sent is left out, not given a default.
        serializer = CompanyListFilterSerializer(
            data=request.query_params, partial=True
        )
        serializer.is_valid(raise_exception=True)
        companies = CompanyService.list_companies(filters=serializer.validated_data)
        return PaginatedResponse(
            queryset=companies,
            serializer_class=CompanySerializer,
            request=request,
            # a short list, for dropdowns: ?pagination=false gives every row
            allow_all_rows=True,
        )

    @swagger_auto_schema(
        request_body=CompanySerializer,
        responses={
            201: "Company created.",
            400: "company_name_taken: A company with this name already exists.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            422: "validation_error: Invalid company data.",
        },
    )
    def post(self, request):
        serializer = CompanySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        company = CompanyService.create_company(**serializer.validated_data)
        return SuccessResponse(
            data=CompanySerializer(company).data,
            message="Company created.",
            status_code=status.HTTP_201_CREATED,
        )


class CompanyDetailView(CustomAPIView):
    """Partially update an existing company."""

    permission_classes = [IsAdminOrProjectManager]

    @swagger_auto_schema(
        request_body=CompanySerializer,
        responses={
            200: "Company updated.",
            400: "company_name_taken: A company with this name already exists.",
            401: "not_authenticated: Authentication required.",
            403: "permission_denied: Not an Admin or a Project Manager.",
            404: "not_found: Company not found.",
            422: "validation_error: Invalid company data.",
        },
    )
    def patch(self, request, pk):
        company = CompanyService.get_company(pk)
        serializer = CompanySerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        company = CompanyService.update_company(company, **serializer.validated_data)
        return SuccessResponse(
            data=CompanySerializer(company).data,
            message="Company updated.",
        )
