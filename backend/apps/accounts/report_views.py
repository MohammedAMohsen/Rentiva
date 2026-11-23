from django.db import transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated

from .access import lock_access
from .models import AuditEvent
from .permissions import CanExportFinance, CanViewReports
from .report_serializers import ReportPageSerializer, ReportQuerySerializer, ReportRowSerializer
from .reports import export_finance, report_rows


class ReportView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanViewReports]
    serializer_class = ReportRowSerializer
    queryset = AuditEvent.objects.none()

    @extend_schema(
        parameters=[
            ReportQuerySerializer,
            OpenApiParameter(
                "page", OpenApiTypes.INT, description="Page within the filtered report."
            ),
        ],
        responses=ReportPageSerializer,
    )
    def get(self, request, **kwargs):
        query = ReportQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        with transaction.atomic():
            lock_access(request.user, "reports.view")
            rows, zone = report_rows(query.validated_data)
            page = self.paginate_queryset(rows)
            response = self.get_paginated_response(self.get_serializer(page, many=True).data)
            from django.utils import timezone

            response.data["generated_at"] = timezone.now().isoformat()
            response.data["timezone"] = zone
            response.data["start_date"] = str(query.validated_data["start_date"])
            response.data["end_date"] = str(query.validated_data["end_date"])
            return response


class ReportExportView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanViewReports, CanExportFinance]
    serializer_class = ReportQuerySerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("start_date", OpenApiTypes.DATE, required=True),
            OpenApiParameter("end_date", OpenApiTypes.DATE, required=True),
        ],
        responses={(200, "text/csv"): bytes},
    )
    def get(self, request, **kwargs):
        query = self.get_serializer(data={**request.query_params.dict(), "kind": "finance"})
        query.is_valid(raise_exception=True)
        return export_finance(request.user, query.validated_data)
