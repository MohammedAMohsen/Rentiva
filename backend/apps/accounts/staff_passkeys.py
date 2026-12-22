"""Passkey ceremonies and operator-authorized enrollment for Rentiva staff."""

import hashlib
import json
import secrets
from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import PermissionDenied
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, parse_authentication_credential_json
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from .access import has_grant, lock_access
from .models import AuditEvent, StaffPasskey, StaffPasskeyPermit
from .staff_portal_access import (
    StaffPortalError,
    permission_active,
    revoke_staff_session,
    staff_eligible,
    staff_session,
    unlock_expires,
)

CHALLENGE_TTL = timedelta(minutes=2)
ACTION_TTL = timedelta(minutes=1)
ENROLLMENT_TTL = timedelta(minutes=15)
UV = UserVerificationRequirement.REQUIRED


def _permit_digest(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _audit(actor, action, subject, **changes):
    AuditEvent.objects.create(
        actor=actor,
        action=action,
        object_ref=f"user:{subject.pk}",
        changes=changes,
    )


@transaction.atomic
def issue_enrollment(operator, user, *, recovery=False):
    lock_access(operator, "team.manage", targets=(user.pk,))
    if not staff_eligible(user):
        raise PermissionDenied("Choose an active staff account.")
    now = timezone.now()
    if recovery:
        StaffPasskey.objects.filter(user=user, revoked_at__isnull=True).update(revoked_at=now)
        revoke_staff_session(user)
    code = secrets.token_urlsafe(32)
    StaffPasskeyPermit.objects.update_or_create(
        user=user,
        defaults={
            "issued_by": operator,
            "digest": _permit_digest(code),
            "expires_at": now + ENROLLMENT_TTL,
        },
    )
    _audit(
        operator, "staff.passkey.recovery" if recovery else "staff.passkey.enrollment_issued", user
    )
    return code


def _credentials(user):
    return StaffPasskey.objects.filter(user=user, revoked_at__isnull=True)


def _verify_origin(origin):
    if not settings.STAFF_PORTAL_ORIGIN or not settings.STAFF_PORTAL_RP_ID:
        raise StaffPortalError(
            "staff_verification_unavailable", "Staff verification is unavailable."
        )
    if origin != settings.STAFF_PORTAL_ORIGIN:
        raise StaffPortalError("staff_origin_required", "Use the configured staff portal origin.")


def portal_status(user, token):
    if not settings.STAFF_PORTAL_PASSKEYS:
        return {"state": "disabled", "expires_at": None, "origin": None}
    if not staff_eligible(user):
        raise PermissionDenied("This action requires a staff grant.")
    session = staff_session(user, token)
    if session is None:
        state = "login_required"
    elif permission_active(session, timezone.now()):
        state = "ready"
    elif _credentials(user).exists():
        state = "locked"
    else:
        state = "enrollment_required"
    return {
        "state": state,
        "expires_at": unlock_expires(session) if state == "ready" else None,
        "origin": settings.STAFF_PORTAL_ORIGIN or None,
    }


def _locked_session(user, token):
    lock_access(user)
    if not staff_eligible(user):
        raise PermissionDenied("This action requires a staff grant.")
    session = staff_session(user, token, lock=True)
    if session is None:
        raise StaffPortalError("staff_login_required", "Sign in again to verify staff access.")
    return session


def _check_enabled():
    if not settings.STAFF_PORTAL_PASSKEYS:
        raise StaffPortalError(
            "staff_verification_unavailable", "Staff verification is unavailable."
        )


@transaction.atomic
def begin(user, token, origin, *, purpose, code="", target=None):
    _check_enabled()
    _verify_origin(origin)
    session = _locked_session(user, token)
    descriptors = [
        PublicKeyCredentialDescriptor(id=bytes(credential_id))
        for credential_id in _credentials(user).values_list("credential_id", flat=True)
    ]
    pending = {"id": str(uuid4()), "purpose": purpose}
    if purpose == "enroll":
        digest = _permit_digest(code)
        if not StaffPasskeyPermit.objects.filter(
            user=user,
            digest=digest,
            expires_at__gt=timezone.now(),
        ).exists():
            raise StaffPortalError(
                "staff_enrollment_invalid", "The enrollment code is invalid or expired."
            )
        pending["permit"] = digest
        options = generate_registration_options(
            rp_id=settings.STAFF_PORTAL_RP_ID,
            rp_name="Rentiva",
            user_id=f"rentiva-staff:{user.pk}".encode(),
            user_name=user.email,
            exclude_credentials=descriptors,
            authenticator_selection=AuthenticatorSelectionCriteria(user_verification=UV),
        )
    else:
        if not descriptors:
            raise StaffPortalError(
                "staff_enrollment_required", "Register an approved staff passkey first."
            )
        if target:
            pending["target"] = target
        options = generate_authentication_options(
            rp_id=settings.STAFF_PORTAL_RP_ID,
            allow_credentials=descriptors,
            user_verification=UV,
        )
    public_key = json.loads(options_to_json(options))
    pending.update(
        challenge=public_key["challenge"], expires_at=(timezone.now() + CHALLENGE_TTL).isoformat()
    )
    session.challenge = pending
    session.save(update_fields=["challenge"])
    return {"challenge_id": pending["id"], "public_key": public_key}


@transaction.atomic
def verify(user, token, origin, *, challenge_id, credential):
    _check_enabled()
    _verify_origin(origin)
    session = _locked_session(user, token)
    pending = session.challenge
    if pending.get("id") != str(challenge_id):
        return None
    # Persist consumption even when the authenticator response is rejected.
    session.challenge = {}
    session.save(update_fields=["challenge"])
    if parse_datetime(pending["expires_at"]) <= timezone.now():
        return None
    expected = {
        "expected_challenge": base64url_to_bytes(pending["challenge"]),
        "expected_rp_id": settings.STAFF_PORTAL_RP_ID,
        "expected_origin": settings.STAFF_PORTAL_ORIGIN,
        "require_user_verification": True,
    }
    try:
        if pending["purpose"] == "enroll":
            return _register(user, credential, expected, pending["permit"])
        asserted = parse_authentication_credential_json(credential)
        if asserted.response.user_handle not in (None, f"rentiva-staff:{user.pk}".encode()):
            return None
        key = _credentials(user).select_for_update().filter(credential_id=asserted.raw_id).first()
        if key is None:
            return None
        proof = verify_authentication_response(
            credential=asserted,
            credential_public_key=bytes(key.public_key),
            credential_current_sign_count=key.sign_count,
            **expected,
        )
    except (WebAuthnException, ValueError, TypeError, KeyError, OverflowError):
        return None

    key.sign_count = proof.new_sign_count
    key.save(update_fields=["sign_count"])
    now = timezone.now()
    session.verified_at = session.last_activity_at = now
    session.action = {}
    response = {"state": "ready", "expires_at": unlock_expires(session), "proof": None}
    if pending["purpose"] == "action":
        action_proof = secrets.token_urlsafe(24)
        response["proof"] = action_proof
        session.action = {
            **pending["target"],
            "proof_digest": hashlib.sha256(action_proof.encode()).hexdigest(),
            "expires_at": (now + ACTION_TTL).isoformat(),
        }
    session.save(update_fields=["verified_at", "last_activity_at", "action"])
    _audit(user, "staff.passkey.verified", user, purpose=pending["purpose"])
    return response


def _register(user, credential, expected, digest):
    permit = (
        StaffPasskeyPermit.objects.select_for_update()
        .filter(
            user=user,
            digest=digest,
            expires_at__gt=timezone.now(),
        )
        .first()
    )
    if permit is None or not has_grant(permit.issued_by, "team.manage"):
        return None
    result = verify_registration_response(credential=credential, **expected)
    if not 1 <= len(result.credential_id) <= 1023:
        return None
    _, created = StaffPasskey.objects.get_or_create(
        credential_id=result.credential_id,
        defaults={
            "user": user,
            "public_key": result.credential_public_key,
            "sign_count": result.sign_count,
        },
    )
    if not created:
        return None
    permit.delete()
    _audit(user, "staff.passkey.enrolled", user)
    return {"state": "enrolled", "expires_at": None, "proof": None}


@transaction.atomic
def lock_portal(user, token, origin):
    _check_enabled()
    _verify_origin(origin)
    session = _locked_session(user, token)
    session.verified_at = session.last_activity_at = None
    session.action = session.challenge = {}
    session.save(update_fields=["verified_at", "last_activity_at", "action", "challenge"])
