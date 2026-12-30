from django.db import transaction
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .access import lock_access
from .models import OperatingState, StaffAccess, StaffInvitation
from .operating import operating_status, publish_operating_version
from .permissions import CanManageSettings, CanManageTeam
from .staff_serializers import (
    GrantsSerializer,
    InvitationAcceptSerializer,
    InvitationCreateSerializer,
    InvitationSerializer,
    OperatingSerializer,
    OperatingStatusSerializer,
    OperatingWriteSerializer,
    StaffSerializer,
)
from .staff_services import accept_invitation, invite_staff, revoke_invitation, set_staff_grants


class TeamListView(generics.ListAPIView):
    permission_classes = [IsAuthenticated, CanManageTeam]
    serializer_class = StaffSerializer

    def get_queryset(self):
        return StaffAccess.objects.exclude(grants=[]).select_related("user")


class TeamGrantView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageTeam]
    serializer_class = GrantsSerializer

    @extend_schema(responses={
        200: StaffSerializer,
        404: OpenApiResponse(description="Not a team member. Send an invitation."),
    })
    def put(self, request, user_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        access = set_staff_grants(request.user, user_id, serializer.validated_data["grants"])
        return Response(StaffSerializer(access).data)


class InvitationListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated, CanManageTeam]
    throttle_scope = "auth"

    def get_serializer_class(self):
        if self.request.method == "POST":
            return InvitationCreateSerializer
        return InvitationSerializer

    def get_queryset(self):
        return StaffInvitation.objects.all()

    @extend_schema(request=InvitationCreateSerializer, responses={201: InvitationSerializer})
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation = invite_staff(request.user, **serializer.validated_data)
        return Response(InvitationSerializer(invitation).data, status=status.HTTP_201_CREATED)


class InvitationAcceptView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = InvitationAcceptSerializer
    throttle_scope = "auth"

    @extend_schema(responses=StaffSerializer)
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        access = accept_invitation(request.user, serializer.validated_data["reference"])
        return Response(StaffSerializer(access).data)


class InvitationRevokeView(APIView):
    permission_classes = [IsAuthenticated, CanManageTeam]

    @extend_schema(request=None, responses={
        204: None,
        409: OpenApiResponse(description="invitation_accepted: change the member's grants."),
    })
    def post(self, request, invitation_id, **kwargs):
        revoke_invitation(request.user, invitation_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class OperatingSettingsView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageSettings]
    serializer_class = OperatingWriteSerializer

    @extend_schema(responses=OperatingSerializer)
    def get(self, request, **kwargs):
        with transaction.atomic():
            lock_access(request.user, "settings.manage")
            state = OperatingState.objects.select_related("active_version__policy").get(pk=1)
            data = OperatingSerializer(state.active_version).data if state.active_version else None
            return Response(data)

    @extend_schema(responses={201: OperatingSerializer})
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        version = publish_operating_version(request.user, **serializer.validated_data)
        return Response(OperatingSerializer(version).data, status=status.HTTP_201_CREATED)


class OperatingStatusView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=OperatingStatusSerializer)
    def get(self, request, **kwargs):
        return Response(operating_status())
