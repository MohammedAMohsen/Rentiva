from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.rentals.booking import BookingConflict

from .channels import ChannelResult
from .dispatch import ROUND_ATTEMPTS, apply_result, delivery_row, enabled, suppress
from .eligibility import eligible, lock_context
from .grouping import release_group
from .kinds import STAFF_DIGEST
from .models import Delivery, DeliveryAttempt, DeliveryReconciliation
from .services import wake_after_commit


def lock_reviewer(actor, identifier):
    """Take the access rows in one step.

    A digest also needs the row of its reader, who may be this reviewer. Asking for
    that row later, after a shared lock, lets two requests wait for each other.
    """
    row = (
        Delivery.objects.filter(pk=identifier)
        .values_list("notification__recipient_id", "notification__event__kind")
        .first()
    )
    readers = [row[0]] if row and row[1].startswith("staff.") else []
    lock_access(actor, "notifications.review", targets=readers)


@transaction.atomic
def match_delivery(actor, identifier, *, attempt_id, outcome, reason, evidence):
    lock_reviewer(actor, identifier)
    if (
        outcome not in ("accepted", "temporary", "permanent")
        or not reason.strip()
        or not evidence.strip()
    ):
        raise ValidationError("Provide a definitive outcome, reason and evidence reference.")
    delivery = get_object_or_404(Delivery, pk=identifier)
    lock_context(delivery_row(identifier))
    delivery = Delivery.objects.select_for_update().get(pk=identifier)
    attempt = get_object_or_404(
        DeliveryAttempt.objects.select_for_update(), pk=attempt_id, delivery=delivery
    )
    if attempt.outcome not in ("unknown",) or delivery.attempts != attempt.number:
        raise BookingConflict(
            "delivery_already_resolved", "Only the current unknown attempt can be matched."
        )
    DeliveryReconciliation.objects.create(
        attempt=attempt,
        actor=actor,
        source="manual",
        outcome=outcome,
        reason=reason,
        evidence=evidence,
    )
    apply_result(delivery, attempt, ChannelResult(outcome, evidence), timezone.now())
    if outcome != "accepted" and not eligible(delivery_row(identifier)):
        suppress(delivery)
    AuditEvent.objects.create(
        actor=actor,
        action="notification.matched",
        object_ref=str(delivery.logical_key),
        changes={
            "attempt_id": str(attempt.pk),
            "outcome": outcome,
            "reason": reason,
            "evidence": evidence,
        },
    )
    return delivery


def next_digest_leader(delivery):
    """The stopped digest itself, or the first of its items that still needs mailing."""
    items = list(
        Delivery.objects.filter(grouped_into=delivery)
        .select_related("notification__event", "notification__recipient")
        .order_by("pk")
    )
    release_group(delivery)
    if eligible(delivery):
        return delivery
    for item in items:
        if eligible(item):
            suppress(delivery)
            item.state, item.grouped_into = Delivery.State.PENDING, None
            return item
    return None


@transaction.atomic
def resend_delivery(actor, identifier, reason):
    """Give a stopped message six more tries, after its cause was repaired."""
    lock_reviewer(actor, identifier)
    if not reason.strip():
        raise ValidationError({"reason": "Say what was repaired."})
    get_object_or_404(Delivery, pk=identifier)
    lock_context(delivery_row(identifier))
    Delivery.objects.select_for_update().get(pk=identifier)
    delivery = delivery_row(identifier)
    if delivery.state != Delivery.State.NEEDS_REVIEW:
        raise BookingConflict(
            "delivery_not_stopped", "Only a message that needs review can be sent again."
        )
    if delivery.history.filter(outcome__in=["started", "unknown"]).exists():
        raise BookingConflict(
            "delivery_match_required",
            "The last attempt may have arrived. Match its result before sending again.",
        )
    if not enabled(identifier):
        raise BookingConflict("delivery_switched_off", "Mail of this kind is switched off.")
    now, stopped_key = timezone.now(), delivery.logical_key
    # The words are prepared again: the address or the template may be what was repaired.
    delivery.payload_digest = ""
    if delivery.notification.event.kind in STAFF_DIGEST:
        # Every item is judged again: some of the work may be finished or handed over.
        delivery = next_digest_leader(delivery)
    elif not eligible(delivery, now=now):
        delivery = None
    if delivery is None:
        raise BookingConflict(
            "delivery_no_longer_valid", "The person no longer needs this message."
        )
    delivery.state, delivery.outcome = Delivery.State.PENDING, "resend_requested"
    delivery.attempt_limit = delivery.attempts + ROUND_ATTEMPTS
    delivery.due_at, delivery.available_at, delivery.review_alerted_at = now, None, None
    delivery.save(
        update_fields=[
            "payload_digest",
            "state",
            "outcome",
            "attempt_limit",
            "due_at",
            "available_at",
            "review_alerted_at",
        ]
    )
    AuditEvent.objects.create(
        actor=actor,
        action="notification.resent",
        object_ref=str(stopped_key),
        changes={"reason": reason, "attempts": delivery.attempts},
    )
    wake_after_commit(delivery)
    return delivery
