"""Server-side verification scope for the staff portal."""

import hashlib
import re
from datetime import timedelta
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework_simplejwt.tokens import RefreshToken

from .models import StaffAccess, StaffPortalSession

INACTIVITY = timedelta(minutes=10)
ABSOLUTE = timedelta(minutes=30)
SESSION_CLAIM = "staff_sid"
STAFF_PREFIX = "/api/v1/staff/"
# These routes discover access, establish a proof, or accept an invitation.
PUBLIC_STAFF_ROUTES = frozenset(
    {
        "staff-capabilities",
        "staff-portal-status",
        "staff-portal-options",
        "staff-portal-verify",
        "staff-portal-lock",
        "staff-invite-accept",
    }
)
RESOURCE_ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
SENSITIVE_POST = re.compile(
    rf"staff/(?:topups/{RESOURCE_ID}/(?:approve|review-and-approve|correct)"
    rf"|refund-parts/{RESOURCE_ID}/(?:start|report|match))/"
)


class StaffPortalError(APIException):
    status_code = 403

    def __init__(self, code, detail):
        super().__init__({"code": code, "detail": detail}, code=code)


def staff_eligible(user):
    return (
        user.is_authenticated
        and user.is_active
        and not user.is_banned
        and not user.closed_at
        and StaffAccess.objects.filter(user=user).exclude(grants=[]).exists()
    )


class PortalRefreshToken(RefreshToken):
    @classmethod
    def for_user(cls, user):
        token = super().for_user(user)
        if settings.STAFF_PORTAL_PASSKEYS and staff_eligible(user):
            now = timezone.now()
            StaffPortalSession.objects.filter(user=user, expires_at__lte=now).delete()
            session = StaffPortalSession.objects.create(
                user=user,
                expires_at=now + settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"],
            )
            # SimpleJWT refresh rotation keeps custom claims on both tokens.
            token[SESSION_CLAIM] = str(session.pk)
        return token


def revoke_staff_session(user, token=None):
    sessions = StaffPortalSession.objects.filter(user=user)
    if token is not None:
        session_id = token.get(SESSION_CLAIM)
        if not session_id:
            return
        sessions = sessions.filter(pk=session_id)
    sessions.delete()


def staff_session(user, token, *, lock=False):
    session_id = token.get(SESSION_CLAIM) if token is not None else None
    try:
        identifier = UUID(session_id) if session_id else None
    except (TypeError, ValueError):
        return None
    if identifier is None:
        return None
    sessions = StaffPortalSession.objects.filter(pk=identifier, user=user)
    if lock:
        sessions = sessions.select_for_update()
    return sessions.filter(expires_at__gt=timezone.now()).first()


def unlock_expires(session):
    if session is None or not session.verified_at or not session.last_activity_at:
        return None
    return min(
        session.verified_at + ABSOLUTE, session.last_activity_at + INACTIVITY, session.expires_at
    )


def permission_active(session, now):
    expiry = unlock_expires(session)
    return expiry is not None and expiry > now


def is_sensitive_action(path, method):
    if method == "PUT":
        return path == "staff/topup-channel/"
    return method == "POST" and SENSITIVE_POST.fullmatch(path) is not None


def action_binding(request):
    key = request.headers.get("Idempotency-Key", "")
    return hashlib.sha256(key.encode("utf-8") + b"\n" + request.body).hexdigest()


def require_staff_portal(request, user, token, *, check_action=False):
    if not settings.STAFF_PORTAL_PASSKEYS:
        return
    if not staff_eligible(user):
        raise PermissionDenied("This action requires a staff grant.")
    path = request.path_info.removeprefix("/api/v1/")
    sensitive = check_action and is_sensitive_action(path, request.method)
    with transaction.atomic():
        session = staff_session(user, token, lock=True)
        now = timezone.now()
        if not permission_active(session, now):
            if sensitive:
                raise StaffPortalError(
                    "staff_action_verification_required", "Verify this financial action."
                )
            raise StaffPortalError(
                "staff_verification_required", "Verify access to the staff portal."
            )
        if sensitive:
            grant = session.action
            expires = parse_datetime(grant.get("expires_at", ""))
            presented = request.headers.get("X-Staff-Action-Proof", "")
            if (
                not expires
                or expires <= now
                or not presented
                or not constant_time_compare(
                    hashlib.sha256(presented.encode()).hexdigest(), grant.get("proof_digest", ""),
                )
                or grant["path"] != path
                or grant["method"] != request.method
                or grant["binding"] != action_binding(request)
            ):
                raise StaffPortalError(
                    "staff_action_verification_required", "Verify this financial action."
                )
            # Consume the proof before the financial service, including on a rejected write.
            session.action = {}
        session.last_activity_at = now
        session.save(update_fields=["action", "last_activity_at"])


def requires_portal_verification(request):
    match = request.resolver_match
    return (
        settings.STAFF_PORTAL_PASSKEYS
        and request.path_info.startswith(STAFF_PREFIX)
        and (match is None or match.url_name not in PUBLIC_STAFF_ROUTES)
    )
