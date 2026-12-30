from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.access import refuse_own_account
from apps.accounts.models import AuditEvent
from apps.notifications.services import record_result
from apps.rentals.booking import BookingConflict

from .ledger import validate_positive_minor
from .models import (
    FundingSource,
    RefundAttempt,
    RefundDestination,
    RefundMatch,
    RefundPart,
    TopUpRequest,
    Wallet,
)
from .refund_destinations import require_refunds_open
from .refund_money import finish_part
from .refunds import TERMINAL_STATES, refresh_refund_state, refund_attempt
from .services import _validate_reference


def locked_refund_part(actor, key, action, part_id, values):
    require_refunds_open()
    part = get_object_or_404(RefundPart.objects.select_related("refund__wallet"), pk=part_id)
    owner_id = part.refund.wallet.owner_id
    operation = refund_attempt(
        actor, action, key, {"part_id": part_id, **values}, finance=True, owners=[owner_id]
    )
    refuse_own_account(actor, owner_id)
    wallet = Wallet.objects.select_for_update().get(pk=part.refund.wallet_id)
    part = RefundPart.objects.select_related("refund", "destination__payee", "consent").get(
        pk=part_id
    )
    source = FundingSource.objects.select_for_update().get(pk=part.source_id, wallet=wallet)
    return operation, wallet, part, source


def complete_operation(operation, part):
    operation.refund = part.refund
    operation.part = part
    operation.save(update_fields=["refund", "part"])
    return part


@transaction.atomic
def start_refund_part(actor, key, part_id):
    operation, _, part, source = locked_refund_part(actor, key, "start", part_id, {})
    if operation.part_id:
        return part
    if hasattr(part, "attempt"):
        # Even another key can only recover the durable attempt, never send again.
        return complete_operation(operation, part)
    topup = source.transfer.topup
    if topup.state == TopUpRequest.State.CORRECTED:
        raise BookingConflict(
            "refund_source_corrected",
            "The top-up behind this part was corrected, so its money cannot be sent out. "
            "Reject this part to return the amount to the wallet. Other parts can continue.",
            topup_id=str(topup.public_id),
        )
    current = RefundDestination.objects.filter(payee=part.destination.payee).first()
    if (
        part.state != "requested"
        or current.account != part.destination.account
        or not current.available
    ):
        raise BookingConflict("refund_consent_required", "Approve a fresh preview before sending.")
    RefundAttempt.objects.create(part=part, destination=part.destination, actor=actor)
    part.state = "processing"
    part.save(update_fields=["state"])
    refresh_refund_state(part.refund)
    AuditEvent.objects.create(
        actor=actor, action="refund.attempt_reserved", object_ref=str(part.pk)
    )
    return complete_operation(operation, part)


@transaction.atomic
def report_refund_part(actor, key, part_id, outcome):
    if outcome not in ("sent", "unknown"):
        raise ValidationError({"outcome": "Choose sent or unknown."})
    operation, _, part, _ = locked_refund_part(actor, key, "report", part_id, {"outcome": outcome})
    if operation.part_id:
        return part
    attempt = get_object_or_404(RefundAttempt, part=part)
    if attempt.reported_outcome:
        if attempt.reported_outcome != outcome:
            raise BookingConflict(
                "refund_matching_required", "Match the existing outcome before any further action."
            )
        return complete_operation(operation, part)
    if part.state != "processing":
        raise BookingConflict("refund_state_conflict", "This part is not processing.")
    attempt.reported_at = timezone.now()
    attempt.reported_outcome = outcome
    attempt.save(update_fields=["reported_at", "reported_outcome"])
    part.state = outcome
    part.save(update_fields=["state"])
    refresh_refund_state(part.refund)
    record_result(f"refund.{outcome}", part.pk, part.refund.wallet.owner_id)
    return complete_operation(operation, part)


def _check_match_values(outcome, verification_reference, reason):
    if (
        outcome not in ("complete", "unsent")
        or not isinstance(reason, str)
        or not reason.strip()
        or len(reason) > 500
    ):
        raise ValidationError({"outcome": "Supply a matching outcome and a documented reason."})
    _validate_reference(verification_reference, "verification_reference")


def _check_same_result(existing, *result):
    if (existing.outcome, existing.verification_reference, existing.reason) != result:
        raise BookingConflict(
            "refund_state_conflict", "This attempt already has a different final matching result."
        )


def _record_match(attempt, **values):
    try:
        with transaction.atomic():
            RefundMatch.objects.create(attempt=attempt, **values)
    except IntegrityError:
        if RefundMatch.objects.filter(
            verification_reference=values["verification_reference"]
        ).exists():
            raise BookingConflict(
                "refund_match_reference_used", "This synthetic matching record is already used."
            ) from None
        raise


def _close_part(wallet, actor, part, source, reason, *, sent):
    """Spend or release the held money, then show the final result to the customer."""
    finish_part(wallet, actor, part, source, sent=sent)
    part.state = "complete" if sent else "rejected"
    part.reason = reason
    part.closed_at = timezone.now()
    part.save(update_fields=["state", "reason", "closed_at"])
    refresh_refund_state(part.refund)
    record_result(f"refund.{part.state}", part.pk, wallet.owner_id)


@transaction.atomic
def match_refund_part(
    actor,
    key,
    part_id,
    *,
    send_reference,
    amount_minor,
    currency,
    destination_id,
    outcome,
    verification_reference,
    reason,
):
    validate_positive_minor(amount_minor)
    values = dict(
        send_reference=send_reference,
        amount_minor=amount_minor,
        currency=currency,
        destination_id=destination_id,
        outcome=outcome,
        verification_reference=verification_reference,
        reason=reason,
    )
    _check_match_values(outcome, verification_reference, reason)
    operation, wallet, part, source = locked_refund_part(actor, key, "match", part_id, values)
    if operation.part_id:
        return part
    attempt = get_object_or_404(RefundAttempt, part=part)
    sent = (str(attempt.send_reference), part.amount_minor, wallet.currency)
    if (*sent, str(attempt.destination_id)) != (
        str(send_reference), amount_minor, currency, str(destination_id)
    ):
        raise ValidationError(
            {
                "detail": "The channel record does not match the frozen attempt, "
                "amount, currency and destination."
            }
        )
    if hasattr(attempt, "match"):
        _check_same_result(attempt.match, outcome, verification_reference, reason)
        return complete_operation(operation, part)
    if part.state not in ("processing", "sent", "unknown"):
        raise BookingConflict("refund_state_conflict", "Only a started attempt can be matched.")
    _record_match(
        attempt,
        actor=actor,
        outcome=outcome,
        verification_reference=verification_reference,
        reason=reason,
    )
    _close_part(wallet, actor, part, source, reason, sent=outcome == "complete")
    AuditEvent.objects.create(
        actor=actor, action="refund.matched", object_ref=str(part.pk), changes={"outcome": outcome}
    )
    return complete_operation(operation, part)


@transaction.atomic
def reject_refund_part(actor, key, part_id, reason):
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": "Give a customer-visible reason."})
    operation, wallet, part, source = locked_refund_part(
        actor, key, "reject", part_id, {"reason": reason}
    )
    if operation.part_id:
        return part
    if part.state in TERMINAL_STATES or hasattr(part, "attempt"):
        raise BookingConflict(
            "refund_matching_required",
            "Match a started attempt first. Only an unattempted part can be rejected directly.",
        )
    _close_part(wallet, actor, part, source, reason, sent=False)
    return complete_operation(operation, part)


@transaction.atomic
def recover_refund_attempt(attempt_id):
    from datetime import timedelta

    attempt = get_object_or_404(RefundAttempt.objects.select_related("part__refund"), pk=attempt_id)
    Wallet.objects.select_for_update().get(pk=attempt.part.refund.wallet_id)
    part = RefundPart.objects.select_related("refund").get(pk=attempt.part_id)
    if part.state != "processing" or attempt.started_at > timezone.now() - timedelta(minutes=15):
        return False
    # A worker can flag ambiguity; it cannot send, consume or release customer funds.
    part.state = "unknown"
    part.save(update_fields=["state"])
    refresh_refund_state(part.refund)
    record_result("refund.unknown", part.pk, part.refund.wallet.owner_id)
    return True
