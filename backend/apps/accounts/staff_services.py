from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from .access import GRANTS, MANAGER_GRANTS, lock_access
from .models import (
    AuditEvent,
    OperatingState,
    StaffAccess,
    StaffInvitation,
    StaffPasskeyPermit,
    StaffPortalSession,
    User,
)

INVITATION_SALT = "rentiva.staff-invitation"


class InvitationAccepted(APIException):
    status_code = 409
    default_code = "invitation_accepted"
    default_detail = "This invitation was accepted. Change the member's grants in the team instead."


def validate_grants(grants):
    if not isinstance(grants, list) or any(value not in GRANTS for value in grants):
        raise ValidationError({"grants": ["Choose only supported staff grants."]})
    if len(set(grants)) != len(grants):
        raise ValidationError({"grants": ["Duplicate grants are not allowed."]})
    return sorted(grants)


@transaction.atomic
def set_staff_grants(actor, user_id, grants):
    grants = validate_grants(grants)
    lock_access(actor, "team.manage", targets=[user_id])
    if actor.pk == user_id:
        raise PermissionDenied("Ask another authorized manager to change your grants.")
    # Joining takes an invitation the person accepts. The same answer for a
    # customer and for no account keeps this from being a customer directory.
    access = StaffAccess.objects.filter(user_id=user_id).exclude(grants=[]).first()
    if access is None:
        raise NotFound()
    previous = access.grants
    access.grants = grants
    if set(previous) - set(grants):
        access.withdrawn_at = timezone.now()
        cancel_pending_invitations(access.user)
    access.save(update_fields=["grants", "withdrawn_at", "updated_at"])
    if previous != grants:
        StaffPortalSession.objects.filter(user_id=user_id).delete()
        if "team.manage" in previous and "team.manage" not in grants:
            StaffPasskeyPermit.objects.filter(issued_by_id=user_id).delete()
    AuditEvent.objects.create(
        actor=actor,
        action="staff.grants_changed",
        object_ref=str(user_id),
        changes={"before": previous, "after": grants},
    )
    from apps.notifications.staff import notify_grants_changed

    notify_grants_changed(user_id, set(previous), set(grants))
    return access


def cancel_pending_invitations(user):
    """Cancel invitations to every address this person has held.

    A former address is free for a new signup, and the withdrawal date on this
    account would not stop that second account from accepting.
    """
    from apps.notifications.models import SecurityMessage

    emails = {user.email}
    # change_email goes to an address nobody has confirmed, maybe a stranger's.
    emails.update(
        SecurityMessage.objects.filter(owner=user)
        .exclude(kind="change_email")
        .values_list("recipient", flat=True)
    )
    # An address changed in the admin leaves no message, but may have joined here.
    emails.update(
        StaffInvitation.objects.filter(accepted_by=user).values_list("email", flat=True)
    )
    StaffInvitation.objects.filter(
        email__in=[email.lower() for email in emails],
        accepted_at__isnull=True,
        revoked_at__isnull=True,
    ).update(revoked_at=timezone.now())


@transaction.atomic
def invite_staff(actor, email, grants):
    grants = validate_grants(grants)
    lock_access(actor, "team.manage")
    if email.lower() == actor.email.lower():
        raise PermissionDenied("You cannot invite yourself to additional grants.")
    invitation = StaffInvitation.objects.create(
        email=email.lower(),
        grants=grants,
        created_by=actor,
        expires_at=timezone.now() + timedelta(seconds=settings.STAFF_INVITATION_SECONDS),
    )
    AuditEvent.objects.create(
        actor=actor,
        action="staff.invited",
        object_ref=str(invitation.public_id),
        changes={"grants": grants},
    )
    from .staff_tasks import enqueue_invitation

    transaction.on_commit(lambda: enqueue_invitation(invitation.pk))
    return invitation


def invitation_reference(invitation):
    return signing.dumps({"invitation": str(invitation.public_id)}, salt=INVITATION_SALT)


@transaction.atomic
def accept_invitation(actor, reference):
    try:
        payload = signing.loads(
            reference,
            salt=INVITATION_SALT,
            max_age=settings.STAFF_INVITATION_SECONDS,
        )
        invitation = StaffInvitation.objects.get(public_id=payload["invitation"])
    except (signing.BadSignature, KeyError, ValueError, StaffInvitation.DoesNotExist):
        raise ValidationError({"reference": ["Invalid or expired invitation."]}) from None
    # The inviter's current authority, recipient identity and target grants are
    # locked together: revoking the inviter also stops outstanding invitations.
    lock_access(invitation.created_by, "team.manage", targets=[actor.pk])
    if invitation.created_by_id == actor.pk:
        raise PermissionDenied("An invitation cannot change its issuer's own grants.")
    current = User.objects.get(pk=actor.pk)
    invitation = StaffInvitation.objects.select_for_update().get(pk=invitation.pk)
    if (
        not current.is_active
        or current.is_banned
        or current.email.lower() != invitation.email.lower()
    ):
        raise NotFound()
    if invitation.accepted_at or invitation.revoked_at or invitation.expires_at <= timezone.now():
        raise ValidationError({"reference": ["Invalid or expired invitation."]})
    access = StaffAccess.objects.get(user=current)
    # Otherwise an older invitation would return what a manager withdrew.
    if access.withdrawn_at and invitation.created_at <= access.withdrawn_at:
        raise ValidationError({"reference": ["Invalid or expired invitation."]})
    previous = access.grants
    access.grants = sorted(set(previous) | set(invitation.grants))
    access.save(update_fields=["grants", "updated_at"])
    if set(previous) != set(access.grants):
        StaffPortalSession.objects.filter(user=current).delete()
    invitation.accepted_at = timezone.now()
    invitation.accepted_by = current
    invitation.save(update_fields=["accepted_at", "accepted_by"])
    AuditEvent.objects.create(
        actor=current,
        action="staff.invitation_accepted",
        object_ref=str(invitation.public_id),
        changes={"grants": invitation.grants},
    )
    from apps.notifications.staff import notify_grants_changed

    notify_grants_changed(current.pk, set(previous), set(access.grants))
    return access


@transaction.atomic
def revoke_invitation(actor, invitation_id):
    lock_access(actor, "team.manage")
    invitation = (
        StaffInvitation.objects.select_for_update()
        .filter(
            public_id=invitation_id,
        )
        .first()
    )
    if invitation is None:
        raise NotFound()
    if invitation.accepted_at:
        raise InvitationAccepted()
    invitation.revoked_at = timezone.now()
    invitation.save(update_fields=["revoked_at"])
    AuditEvent.objects.create(
        actor=actor,
        action="staff.invitation_revoked",
        object_ref=str(invitation.public_id),
    )


@transaction.atomic
def bootstrap_manager(email):
    user = User.objects.get(email__iexact=email)
    lock_access(user, targets=[user.pk])
    # Serialize bootstrap itself, including two different candidate accounts.
    OperatingState.objects.select_for_update().get_or_create(pk=1)
    if StaffAccess.objects.filter(grants__contains=["team.manage"]).exists():
        raise ValidationError("A manager already exists; use the staff invitation workflow.")
    access = StaffAccess.objects.get(user=user)
    access.grants = list(MANAGER_GRANTS)
    access.save(update_fields=["grants", "updated_at"])
    AuditEvent.objects.create(
        actor=user,
        action="staff.manager_bootstrapped",
        object_ref=str(user.pk),
        changes={"grants": list(MANAGER_GRANTS)},
    )
    return access
