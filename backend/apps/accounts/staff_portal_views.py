from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from . import staff_passkeys
from .staff_portal_access import StaffPortalError, is_sensitive_action


class PortalStatusSerializer(serializers.Serializer):
    state = serializers.CharField()
    expires_at = serializers.DateTimeField(allow_null=True)
    origin = serializers.URLField(allow_null=True)


class ActionTargetSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=("POST", "PUT"))
    path = serializers.CharField(max_length=150)
    binding = serializers.RegexField(r"\A[0-9a-f]{64}\Z")

    def validate(self, attrs):
        if not is_sensitive_action(attrs["path"], attrs["method"]):
            raise serializers.ValidationError("Choose an eligible financial action.")
        return attrs


class BeginSerializer(serializers.Serializer):
    ceremony = serializers.ChoiceField(choices=("portal", "enroll", "action"), source="purpose")
    code = serializers.CharField(required=False, max_length=128, write_only=True)
    target = ActionTargetSerializer(required=False)

    def validate(self, attrs):
        if attrs["purpose"] == "enroll" and not attrs.get("code"):
            raise serializers.ValidationError({"code": "Enter the enrollment code."})
        if (attrs["purpose"] == "action") != bool(attrs.get("target")):
            raise serializers.ValidationError({"target": "An action requires a target."})
        return attrs


class ChallengeSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    public_key = serializers.DictField()


class VerifySerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    credential = serializers.DictField()


class VerifiedSerializer(serializers.Serializer):
    state = serializers.CharField()
    expires_at = serializers.DateTimeField(allow_null=True)
    proof = serializers.CharField(allow_null=True)


class StaffPortalView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "staff_verification"

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


class StaffPortalStatusView(StaffPortalView):
    serializer_class = PortalStatusSerializer
    throttle_scope = None

    @extend_schema(responses=PortalStatusSerializer)
    def get(self, request, **kwargs):
        return Response(staff_passkeys.portal_status(request.user, request.auth))


class StaffPortalOptionsView(StaffPortalView):
    serializer_class = BeginSerializer

    @extend_schema(responses=ChallengeSerializer)
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            staff_passkeys.begin(
                request.user,
                request.auth,
                request.headers.get("Origin"),
                **serializer.validated_data,
            )
        )


class StaffPortalVerifyView(StaffPortalView):
    serializer_class = VerifySerializer

    @extend_schema(responses=VerifiedSerializer)
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = staff_passkeys.verify(
            request.user,
            request.auth,
            request.headers.get("Origin"),
            **serializer.validated_data,
        )
        if result is None:
            raise StaffPortalError(
                "staff_verification_failed", "The verification was invalid or expired."
            )
        return Response(result)


class StaffPortalLockView(StaffPortalView):
    serializer_class = serializers.Serializer

    @extend_schema(responses={204: None})
    def post(self, request, **kwargs):
        staff_passkeys.lock_portal(request.user, request.auth, request.headers.get("Origin"))
        return Response(status=204)
