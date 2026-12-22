"""The account endpoints.

  * CustomUserViewSet — djoser's user endpoints, extended.
  * PrivateProfileView — the authenticated caller's private profile only.
  * ThrottledTokenObtainPairView / GoogleAuthAPIView — the two ways in.

A view decides who and what; how belongs in services.py.
"""

from django.conf import settings
from django.contrib.auth.models import update_last_login
from django.db import transaction
from django.middleware.csrf import get_token
from djoser.views import UserViewSet
from drf_spectacular.utils import (
    OpenApiResponse,
    extend_schema,
    inline_serializer,
)
from rest_framework import generics, serializers, status
from rest_framework.decorators import action
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from apps.rentals.cart import link_guest_cart
from apps.rentals.cart_cookie import clear_cart_cookie, read_cart_cookie

from .access import lock_access
from .closure import close_account, closure_blockers
from .google_auth import get_or_create_user_from_google, verify_google_token
from .models import Profile, User
from .serializers import (
    ChangeEmailSerializer,
    ConfirmEmailChangeSerializer,
    GoogleAuthSerializer,
    LoginSerializer,
    LogoutSerializer,
    PrivateProfileSerializer,
    SetNewPasswordSerializer,
)
from .services import change_user_email, confirm_user_email
from .sessions import (
    CsrfProtectedSessionMixin,
    clear_refresh_cookie,
    enforce_csrf,
    read_refresh_cookie,
)
from .staff_portal_access import PortalRefreshToken


class CustomUserViewSet(UserViewSet):
    """Djoser's user endpoints plus four of our own, under /api/v1/auth/.

    Inherited, and worth knowing about because they exist whether or not
    anyone writes a line for them:

        POST   users/                      register
        POST   users/activation/           activate from the mailed link
        POST   users/resend_activation/
        POST   users/reset_password/       ask for a reset link
        POST   users/reset_password_confirm/
        POST   users/set_password/         change (needs current_password)
        GET    users/me/                   the signed-in account
        DELETE users/me/                   password-protected isolated closure

    Closure is enabled only with the approved isolated retention workflow.
    Current-password proof is retained, including for Google-only accounts:
    they must set a password first. Nothing cascades through historical data.

    The **kwargs on every custom action below is required: the API version
    arrives as a URL keyword argument.
    """

    # With USERNAME_FIELD = email, djoser's set_username / reset_username
    # become a second way to change the address that applies it immediately,
    # with no proof the new address is real — the exact hole the change-email
    # flow closes. None leaves the router nothing to register.
    set_username = None
    reset_username = None
    reset_username_confirm = None

    def get_queryset(self):
        # Staff maintenance belongs to Admin/scoped 05 endpoints, not a directory.
        return super().get_queryset().filter(pk=getattr(self.request.user, "pk", None))

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        guest_token = read_cart_cookie(request)
        if guest_token:
            enforce_csrf(request)
        response = super().create(request, *args, **kwargs)
        if guest_token and response.status_code == status.HTTP_201_CREATED:
            clear_cart_cookie(response)
        return response

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        request.user = User.objects.select_for_update().get(pk=request.user.pk)
        lock_access(request.user)
        return super().update(request, *args, **kwargs)

    @action(detail=False, methods=["POST"])
    @transaction.atomic
    def activation(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        User.objects.select_for_update().get(pk=serializer.user.pk)
        return super().activation(request, **kwargs)

    @action(detail=False, methods=["POST"])
    @transaction.atomic
    def set_password(self, request, **kwargs):
        # Revalidate current-password proof after waiting for any identity change.
        request.user = User.objects.select_for_update().get(pk=request.user.pk)
        lock_access(request.user)
        return super().set_password(request, **kwargs)

    @action(detail=False, methods=["POST"])
    @transaction.atomic
    def reset_password_confirm(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        User.objects.select_for_update().get(pk=serializer.user.pk)
        # Djoser validates the token again using the locked, current row.
        return super().reset_password_confirm(request, **kwargs)

    @extend_schema(responses={
        204: OpenApiResponse(description="Account closed and sessions revoked."),
        409: OpenApiResponse(description="Resolve blockers, or isolated closure is disabled."),
    })
    def destroy(self, request, *args, **kwargs):
        # Retain password proof but never call the inherited cascading delete.
        instance = self.get_object()
        serializer = self.get_serializer(instance, data=request.data)
        serializer.is_valid(raise_exception=True)
        close_account(instance, serializer.validated_data["current_password"])
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        clear_cart_cookie(response)
        from apps.assistant.identity import clear_guest_cookie, resolve_guest_principal
        from apps.assistant.retention import clear_guest

        guest = resolve_guest_principal(request)
        if guest:
            clear_guest(guest)
        clear_guest_cookie(response)
        return response

    @extend_schema(responses=inline_serializer(name="AccountClosureReview", fields={
        "eligible": serializers.BooleanField(),
        "blockers": serializers.ListField(child=serializers.CharField()),
    }))
    @action(detail=False, methods=["GET"], url_path="closure")
    def closure(self, request, **kwargs):
        from django.conf import settings

        blockers = closure_blockers(request.user)
        if not settings.ISOLATED_ACCOUNT_CLOSURE:
            blockers.append("account_closure_unavailable")
        return Response({"eligible": not blockers, "blockers": blockers})

    # These send mail, so they get the tight `auth` budget: on the general
    # rate a stranger could fire 120 messages a minute from our own relay,
    # which is how a sending domain gets blacklisted.
    MAIL_SENDING_ACTIONS = frozenset({
        "create",
        "resend_activation",
        "reset_password",
        "change_email",
    })

    def get_throttles(self):
        if self.action in self.MAIL_SENDING_ACTIONS or self.action == "destroy":
            self.throttle_scope = "auth"
            return [ScopedRateThrottle()]
        return super().get_throttles()

    @action(detail=False, methods=["POST"], url_path="change-email")
    @transaction.atomic
    def change_email(self, request, **kwargs):
        """Ask to change address. Nothing changes until the link is opened."""
        request.user = User.objects.select_for_update().get(pk=request.user.pk)
        lock_access(request.user)
        serializer = ChangeEmailSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        change_user_email(request.user, serializer.validated_data["email"])
        return Response({"detail": "A verification email will be sent to your new address."})

    @action(
        detail=False,
        methods=["POST"],
        # Deliberately open: whoever opens this link from their mail is not
        # signed in, and often not on the device that asked.
        authentication_classes=[],
        permission_classes=[],
        url_path="confirm-email-change",
    )
    @transaction.atomic
    def confirm_email_change(self, request, **kwargs):
        serializer = ConfirmEmailChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        User.objects.select_for_update().get(pk=serializer.validated_data["user"].pk)
        # A pending-address/token change may have won while this request waited.
        serializer = ConfirmEmailChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        confirm_user_email(serializer.validated_data["user"])
        return Response({"detail": "Email changed successfully. Please log in again."})

    @action(
        detail=False,
        methods=["POST"],
        url_path="set-new-password",
        url_name="set-new-password",
    )
    @transaction.atomic
    def set_new_password(self, request, **kwargs):
        """Give a password to an account that has none (a Google signup).

        The guard is this endpoint's whole security: with a password set,
        changing it must go through set_password, which asks for the current
        one. Without it a stolen token could lock the owner out.
        """
        request.user = User.objects.select_for_update().get(pk=request.user.pk)
        lock_access(request.user)
        if request.user.has_usable_password():
            return Response(
                {"detail": "Password is already set. Use change password instead.",
                 "code": "password_already_set"},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = SetNewPasswordSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        request.user.set_password(serializer.validated_data["new_password"])
        request.user.save(update_fields=["password"])
        from apps.notifications.security import record_security
        record_security(request.user.pk, "password_changed")
        return Response({"detail": "Password has been set successfully."})

    @extend_schema(request=serializers.Serializer, responses={205: OpenApiResponse(
        description="Owned refresh session revoked and cookie cleared."
    )})
    @action(detail=False, methods=["POST"], url_path="logout")
    @transaction.atomic
    def logout(self, request, **kwargs):
        enforce_csrf(request)
        User.objects.select_for_update(no_key=True).get(pk=request.user.pk)
        serializer = LogoutSerializer(
            data={"refresh": read_refresh_cookie(request)}, context={"request": request}
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        from apps.assistant.retention import clear_account
        clear_account(request.user)
        # 205 — "your state is stale, reset it".
        response = Response(
            {"detail": "Successfully logged out."}, status=status.HTTP_205_RESET_CONTENT
        )
        clear_refresh_cookie(response)
        clear_cart_cookie(response)
        from apps.assistant.identity import clear_guest_cookie, resolve_guest_principal
        from apps.assistant.retention import clear_guest

        guest = resolve_guest_principal(request)
        if guest:
            clear_guest(guest)
        clear_guest_cookie(response)
        return response


class PrivateProfileView(generics.RetrieveUpdateAPIView):
    """No list or user-supplied lookup: this endpoint always means the caller."""

    permission_classes = [IsAuthenticated]
    serializer_class = PrivateProfileSerializer

    def get_object(self):
        try:
            return Profile.objects.select_related("user", "avatar_file").get(user=self.request.user)
        except Profile.DoesNotExist:
            profile, _ = Profile.objects.get_or_create(user=self.request.user)
            return profile

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "no-store"
        return response


@extend_schema(responses=inline_serializer(
    name="LoginAccessToken", fields={"access": serializers.CharField()}
))
class ThrottledTokenObtainPairView(CsrfProtectedSessionMixin, TokenObtainPairView):
    """Sign in. The one endpoint where guessing pays, so it gets the tight
    `auth` scope (10/min) instead of the anonymous rate (120/min)."""

    throttle_scope = "auth"
    serializer_class = LoginSerializer

    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == status.HTTP_200_OK and read_cart_cookie(request):
            clear_cart_cookie(response)
        return response


# A plain APIView has no serializer for spectacular to read, so without this
# the endpoint is silently missing from the documentation.
@extend_schema(
    request=GoogleAuthSerializer,
    responses=OpenApiResponse(
        response=inline_serializer(
            name="BrowserAccessToken",
            fields={"access": serializers.CharField()},
        ),
        description="A JWT pair for the signed-in account.",
    ),
)
class GoogleAuthAPIView(CsrfProtectedSessionMixin, APIView):
    """Exchange a Google ID token for our own pair of JWTs."""

    permission_classes = [AllowAny]
    # Same reasoning as sign-in: a Google token is a credential.
    throttle_scope = "auth"
    throttle_classes = [ScopedRateThrottle]

    def post(self, request, **kwargs):
        serializer = GoogleAuthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload = verify_google_token(serializer.validated_data["token"])
        user = get_or_create_user_from_google(payload)
        if not user.is_active:
            # A banned account must not get in through a side door. The
            # wording is SimpleJWT's own, so this path gives away no more.
            raise AuthenticationFailed("No active account found with the given credentials")
        guest_token = read_cart_cookie(request)
        link_guest_cart(user, guest_token)
        refresh = PortalRefreshToken.for_user(user)
        update_last_login(None, user)
        response = Response({"refresh": str(refresh), "access": str(refresh.access_token)})
        if guest_token:
            clear_cart_cookie(response)
        return response


class GoogleSignInConfigView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=inline_serializer(
        name="GoogleSignInConfig",
        fields={"client_id": serializers.CharField(allow_null=True)},
    ))
    def get(self, request, **kwargs):
        return Response({"client_id": settings.GOOGLE_CLIENT_ID or None},
                        headers={"Cache-Control": "no-store"})


class CsrfBootstrapView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=inline_serializer(
        name="CsrfBootstrap", fields={"csrfToken": serializers.CharField()}
    ))
    def get(self, request, **kwargs):
        return Response({"csrfToken": get_token(request._request)})


class CookieTokenRefreshView(CsrfProtectedSessionMixin, TokenRefreshView):
    rotate_login_csrf = False
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_scope = "auth"
    throttle_classes = [ScopedRateThrottle]

    @extend_schema(request=serializers.Serializer, responses=inline_serializer(
        name="RenewedAccessToken", fields={"access": serializers.CharField()}
    ))
    def post(self, request, **kwargs):
        token = read_refresh_cookie(request)
        if not token:
            raise InvalidToken("No refresh cookie.")
        serializer = TokenRefreshSerializer(data={"refresh": token})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as error:
            raise InvalidToken(str(error)) from None
        return Response(serializer.validated_data)
