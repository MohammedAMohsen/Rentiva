from django.db import DatabaseError
from drf_spectacular.utils import extend_schema
from rest_framework import generics
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.sessions import enforce_csrf

from .accounting import AssistantError
from .identity import apply_guest_cookie, resolve_guest_principal, resolve_principal
from .retention import end_session
from .serializers import (
    SessionEndedSerializer,
    SessionEndSerializer,
    SuggestionRequestSerializer,
    SuggestionResponseSerializer,
)
from .services import fallback, suggest


class SuggestionView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = SuggestionRequestSerializer
    # PostgreSQL quotas remain available independently of cache/broker availability.
    throttle_classes = []

    @extend_schema(
        responses={
            200: SuggestionResponseSerializer,
            409: SuggestionResponseSerializer,
            429: SuggestionResponseSerializer,
            503: SuggestionResponseSerializer,
        }
    )
    def post(self, request, **kwargs):
        if not request.user.is_authenticated:
            enforce_csrf(request)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        guest = resolve_guest_principal(request) if request.user.is_authenticated else None
        principal = resolve_principal(request)
        try:
            data = suggest(principal, serializer.validated_data, guest=guest)
            response = Response(SuggestionResponseSerializer(data).data)
        except AssistantError as error:
            data = fallback(str(error.detail["code"]))
            if error.limit_window is not None:
                data["limit_window"] = error.limit_window
            response = Response(data, status=error.status_code)
        except DatabaseError:
            response = Response(fallback("accounting_unavailable"), status=503)
        apply_guest_cookie(response, principal)
        return response


class SessionEndView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = SessionEndSerializer
    throttle_classes = []

    @extend_schema(responses={200: SessionEndedSerializer})
    def post(self, request, **kwargs):
        if not request.user.is_authenticated:
            enforce_csrf(request)
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        principal = resolve_principal(request)
        end_session(principal, serializer.validated_data["session_id"])
        return Response({"ended": True})
