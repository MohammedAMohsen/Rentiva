from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import StaffAccess
from .portal import customer_dashboard
from .portal_serializers import CapabilitiesSerializer, DashboardSerializer


class DashboardView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = DashboardSerializer

    def get(self, request, **kwargs):
        return Response(self.get_serializer(customer_dashboard(request.user)).data)


class StaffCapabilitiesView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CapabilitiesSerializer

    @extend_schema(responses=CapabilitiesSerializer)
    def get(self, request, **kwargs):
        access = StaffAccess.objects.filter(user=request.user).first()
        grants = sorted(access.grants) if access else []
        routes = []
        for grant, route in (
            ("operations", "/staff/today/"),
            ("operations", "/staff/calendar/"),
            ("catalog.manage", "/staff/catalog/"),
            ("support", "/conversations/"),
            ("support.assign", "/staff/conversations/"),
            ("finance", "/staff/topups/"),
            ("finance", "/staff/refunds/"),
            ("finance", "/staff/settlements/"),
            ("reports.view", "/staff/reports/"),
            ("settings.manage", "/staff/settings/"),
            ("team.manage", "/staff/team/"),
            ("notifications.review", "/staff/deliveries/"),
        ):
            if grant in grants:
                routes.append(route)
        if "reports.view" in grants and "finance.export" in grants:
            routes.append("/staff/reports/export/")
        return Response({"grants": grants, "routes": routes})
