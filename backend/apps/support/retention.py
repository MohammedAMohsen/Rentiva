from datetime import timedelta

from django.db import transaction
from django.db.models import Max, Q
from django.utils import timezone

from apps.files.models import FileObject
from apps.files.storage import private_storage
from apps.rentals.models import Booking, Inspection, OperationalIssue
from apps.wallet.models import (
    Dispute,
    FundingSource,
    IndependentSettlement,
    SettlementCase,
    SettlementDecision,
    TopUpCorrection,
    Wallet,
)
from apps.wallet.refund_retention import (
    funding_bookings,
    funding_case_evidence_retained,
    refund_evidence_retained,
)

from .models import Attachment, Conversation, SupportPreference


def booking_retained(booking):
    cases = SettlementCase.objects.filter(booking=booking)
    issues = OperationalIssue.objects.filter(booking=booking)
    disputes = Dispute.objects.filter(revision__case__in=cases)
    if (
        booking.closed_at is None
        or cases.filter(current_revision__decision__isnull=True).exists()
        or issues.filter(closed_at__isnull=True).exists()
        or disputes.filter(resolved_at__isnull=True).exists()
        or IndependentSettlement.objects.filter(case__in=cases, amount_minor__gt=0)
        .exclude(state="closed")
        .exists()
    ):
        return True
    clocks = [
        booking.closed_at,
        issues.aggregate(latest=Max("closed_at"))["latest"],
        disputes.aggregate(latest=Max("resolved_at"))["latest"],
        Inspection.objects.filter(allocation__demand__booking=booking).aggregate(
            latest=Max("recorded_at")
        )["latest"],
        SettlementDecision.objects.filter(revision__case__in=cases).aggregate(
            latest=Max("decided_at")
        )["latest"],
    ]
    return any(value and value + timedelta(days=30) > timezone.now() for value in clocks)


def _delete_stored_copies(item):
    private_storage().delete(item.source_key)
    private_storage().delete(item.storage_key)


def _cleanup_unlinked(file_id):
    item = (
        FileObject.objects.select_for_update().filter(pk=file_id, purpose="support_image").first()
    )
    # Attachment linking uses this file lock. Recheck after waiting for it.
    if item is None or Attachment.objects.filter(file=item).exists():
        return False
    if item.expires_at > timezone.now() or item.preservation_hold:
        return False
    if item.retained_until and item.retained_until > timezone.now():
        return False
    _delete_stored_copies(item)
    item.delete()
    return True


def _lock_evidence_context(conversation):
    """Lock what decides retention. None means a new booking appeared while waiting.

    The order matches domain transitions: identity, booking(s), wallet, conversation, file.
    """
    # Closure takes the exclusive identity lock before minimizing support.
    # A system cleanup must still run for banned or inactive owners.
    with transaction.get_connection().cursor() as cursor:
        cursor.execute(
            "SELECT id FROM accounts_user WHERE id = %s FOR SHARE", [conversation.owner_id]
        )
    bookings = Booking.objects.filter(pk=conversation.booking_id)
    source = None
    if conversation.topup_id:
        source = FundingSource.objects.filter(transfer__topup_id=conversation.topup_id).first()
        if source:
            bookings = funding_bookings(source.pk)
    locked_bookings = list(bookings.select_for_update().order_by("pk"))
    wallet = Wallet.objects.select_for_update().filter(owner_id=conversation.owner_id).first()
    if source and set(funding_bookings(source.pk).values_list("pk", flat=True)) - {
        booking.pk for booking in locked_bookings
    }:
        return None
    return locked_bookings, wallet, source


def _attachment_retained(item, conversation, now):
    return bool(
        item.state == "purged"
        or item.expires_at > now
        or item.preservation_hold
        or conversation.preservation_hold
        or (item.retained_until and item.retained_until > now)
        or conversation.closed_at is None
    )


def _topup_retained(topup, now):
    corrections = TopUpCorrection.objects.filter(topup=topup)
    if topup.closed_at is None or corrections.filter(remainder_minor__gt=0).exists():
        return True
    clocks = (
        topup.closed_at,
        topup.reviews.aggregate(latest=Max("reviewed_at"))["latest"],
        corrections.aggregate(latest=Max("created_at"))["latest"],
    )
    return any(value and value + timedelta(days=30) > now for value in clocks)


@transaction.atomic
def cleanup_support_file(file_id):
    attachment = (
        Attachment.objects.select_related("message__conversation").filter(file_id=file_id).first()
    )
    if attachment is None:
        return _cleanup_unlinked(file_id)
    context = _lock_evidence_context(attachment.message.conversation)
    if context is None:
        return False
    bookings, wallet, source = context
    conversation = Conversation.objects.select_for_update().get(
        pk=attachment.message.conversation_id
    )
    item = FileObject.objects.select_for_update().get(pk=file_id)
    now = timezone.now()
    if _attachment_retained(item, conversation, now):
        return False
    if wallet and refund_evidence_retained(wallet.pk, source_id=source.pk if source else None):
        return False
    if source and funding_case_evidence_retained(source.pk):
        return False
    if conversation.topup_id and _topup_retained(conversation.topup, now):
        return False
    if any(booking_retained(booking) for booking in bookings):
        return False
    latest = max(value for value in (conversation.closed_at, conversation.reviewed_at) if value)
    if not conversation.minimized_at and latest + timedelta(days=30) > now:
        return False
    _delete_stored_copies(item)
    item.state = FileObject.State.PURGED
    item.save(update_fields=["state", "updated_at"])
    return True


def minimize_support(owner, closed_at):
    SupportPreference.objects.filter(owner=owner).update(email_enabled=False, updated_at=closed_at)
    conversations = (
        Conversation.objects.select_for_update()
        .filter(owner=owner, booking__isnull=True, topup__isnull=True, preservation_hold=False)
        .order_by("pk")
    )
    for conversation in conversations:
        files = FileObject.objects.filter(attachment__message__conversation=conversation)
        if files.filter(Q(preservation_hold=True) | Q(retained_until__gt=closed_at)).exists():
            continue
        conversation.messages.update(body="", request_hash="")
        FileObject.objects.filter(attachment__message__conversation=conversation).update(
            expires_at=closed_at, state="rejected"
        )
        conversation.closed_at = conversation.minimized_at = closed_at
        conversation.state = "closed"
        conversation.save(update_fields=["closed_at", "minimized_at", "state", "updated_at"])
