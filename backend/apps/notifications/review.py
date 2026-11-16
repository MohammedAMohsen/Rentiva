from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.rentals.booking import BookingConflict

from .channels import ChannelResult
from .dispatch import apply_result, delivery_row
from .eligibility import eligible, lock_context
from .models import Delivery, DeliveryAttempt, DeliveryReconciliation


@transaction.atomic
def match_delivery(actor, identifier, *, attempt_id, outcome, reason, evidence):
    lock_access(actor, "notifications.review")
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
        delivery.state, delivery.outcome = "suppressed", "ineligible"
        delivery.save(update_fields=["state", "outcome"])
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
