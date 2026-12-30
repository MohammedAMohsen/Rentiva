from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.rentals.booking import BookingConflict
from apps.rentals.models import Booking, BookingChange, Cart, MergeIntent, OperationalIssue, Quote
from apps.wallet.models import (
    Dispute,
    IndependentSettlement,
    RefundRequest,
    SettlementCase,
    TopUpCorrection,
    TopUpRequest,
    Wallet,
)

from .models import AuditEvent, Profile, StaffAccess, StaffInvitation, User
from .services import revoke_all_tokens


def closure_blockers(owner):
    blockers = []
    wallet = Wallet.objects.filter(owner=owner).first()
    if wallet:
        if wallet.available_minor or wallet.held_minor or wallet.refundable_rent_minor:
            blockers.append("wallet_balance")
        if wallet.holds.filter(remaining_minor__gt=0).exists():
            blockers.append("remaining_hold")
        if TopUpRequest.objects.filter(
            wallet=wallet, state__in=["submitted", "needs_matching", "matched"]
        ).exists():
            blockers.append("pending_topup")
        if TopUpCorrection.objects.filter(topup__wallet=wallet, remainder_minor__gt=0).exists():
            blockers.append("correction_remainder")
        if RefundRequest.objects.filter(wallet=wallet, closed_at__isnull=True).exists():
            blockers.append("pending_refund")
    if (
        Booking.objects.filter(customer=owner)
        .exclude(state__in=["closed", "cancelled", "no_show"])
        .exists()
    ):
        blockers.append("open_rental")
    if OperationalIssue.objects.filter(booking__customer=owner, closed_at__isnull=True).exists():
        blockers.append("open_inspection_or_claim")
    if (
        SettlementCase.objects.filter(booking__customer=owner)
        .exclude(current_revision__decision__isnull=False)
        .exists()
    ):
        blockers.append("undecided_settlement")
    if Dispute.objects.filter(
        revision__case__booking__customer=owner, resolved_at__isnull=True
    ).exists():
        blockers.append("open_dispute")
    if (
        IndependentSettlement.objects.filter(case__booking__customer=owner, amount_minor__gt=0)
        .exclude(state="closed")
        .exists()
    ):
        blockers.append("independent_claim")
    if (
        owner.is_staff
        or owner.is_superuser
        or StaffAccess.objects.filter(user=owner).exclude(grants=[]).exists()
    ):
        blockers.append("staff_responsibilities")
    if StaffInvitation.objects.filter(
        created_by=owner,
        accepted_at__isnull=True,
        revoked_at__isnull=True,
        expires_at__gt=timezone.now(),
    ).exists():
        blockers.append("pending_staff_invitation")
    from apps.support.models import Conversation

    if Conversation.objects.filter(assigned_to=owner).exists():
        blockers.append("support_assignments")
    return blockers


def minimize_closed_account(owner, closed_at):
    from apps.files.models import FileObject

    profile = Profile.objects.select_for_update().filter(user=owner).first()
    if profile:
        if profile.avatar_file_id:
            # Unlink under the lifecycle lock; the existing grace period still controls cleanup.
            FileObject.objects.select_for_update().get(pk=profile.avatar_file_id)
        profile.phone = profile.organization_name = profile.preferred_language = ""
        profile.theme = "system"
        profile.avatar_file = None
        profile.save(
            update_fields=[
                "phone",
                "organization_name",
                "preferred_language",
                "theme",
                "avatar_file",
                "updated_at",
            ]
        )
    Quote.objects.filter(customer=owner, confirmed_revision__isnull=True).update(
        agreement={}, phone_lines=[]
    )
    BookingChange.objects.filter(base__booking__customer=owner, result__isnull=True).update(
        requested={}, difference={}
    )
    Cart.objects.filter(owner=owner).update(start_date=None, end_date=None)
    for cart in Cart.objects.filter(owner=owner):
        cart.lines.all().delete()
    for merge in MergeIntent.objects.filter(account=owner):
        merge.guest_cart.lines.all().delete()
        Cart.objects.filter(pk=merge.guest_cart_id).update(start_date=None, end_date=None)
    MergeIntent.objects.filter(account=owner, resolved_at__isnull=True).update(
        resolved_at=closed_at
    )
    from apps.support.retention import minimize_support

    minimize_support(owner, closed_at)
    from apps.notifications.models import Event, SecurityMessage
    SecurityMessage.objects.filter(owner=owner).update(recipient="", new_email="", state_digest="")
    # A document's saved words can hold a transfer reference or a written reason.
    Event.objects.filter(notification__recipient=owner, grant="").update(facts={})
    owner.closed_at = closed_at
    owner.first_name = owner.last_name = ""
    owner.pending_email = owner.pending_email_set_at = owner.last_login = None
    owner.is_active = False
    owner.set_unusable_password()
    save_closed_identity(owner)
    revoke_all_tokens(owner)


def save_closed_identity(owner):
    while True:
        identifier = uuid4().hex
        owner.email = f"closed-{identifier}@closed.invalid"
        owner.username = f"closed_{identifier}"
        try:
            with transaction.atomic():
                owner.save(
                    update_fields=[
                        "closed_at",
                        "email",
                        "username",
                        "first_name",
                        "last_name",
                        "pending_email",
                        "pending_email_set_at",
                        "last_login",
                        "is_active",
                        "password",
                        "updated_at",
                    ]
                )
            return
        except IntegrityError:
            # A concurrently registered placeholder must not prevent closure.
            if (
                not User.objects.exclude(pk=owner.pk)
                .filter(Q(username=owner.username) | Q(email__iexact=owner.email))
                .exists()
            ):
                raise


@transaction.atomic
def close_account(actor, current_password):
    # Exclusive identity lock conflicts with owner and staff obligation paths before domain locks.
    owner = User.objects.select_for_update(no_key=True).get(pk=actor.pk)
    if not owner.is_active or owner.is_banned or owner.closed_at:
        raise PermissionDenied("This account cannot close itself.")
    if not owner.has_usable_password() or not owner.check_password(current_password):
        raise ValidationError({"current_password": "Invalid current password."})
    if not settings.DEMO_MODE:
        raise BookingConflict(
            "account_closure_unavailable",
            "Account closure requires the approved isolated retention workflow.",
        )
    StaffAccess.objects.select_for_update().filter(user=owner).first()
    Wallet.objects.select_for_update().filter(owner=owner).first()
    blockers = closure_blockers(owner)
    if blockers:
        error = BookingConflict(
            "account_closure_blocked", "Resolve the listed obligations before closing this account."
        )
        error.detail["blockers"] = blockers
        raise error
    now = timezone.now()
    from apps.assistant.retention import clear_account
    from apps.notifications.security import record_closure

    from .emails import language_for

    clear_account(owner, unlink=True)
    email, language = owner.email, language_for(owner)
    minimize_closed_account(owner, now)
    record_closure(owner, email, language)
    AuditEvent.objects.create(
        actor=owner,
        action="account.closed",
        object_ref=str(owner.pk),
        changes={"closed_at": now.isoformat()},
    )
    return owner
