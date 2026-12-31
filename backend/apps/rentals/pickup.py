import re
from datetime import timedelta
from hmac import compare_digest
from secrets import randbelow
from unicodedata import normalize

from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac
from rest_framework.exceptions import Throttled, ValidationError

from apps.accounts.models import AuditEvent
from apps.notifications.services import record_result
from apps.wallet.ledger import LedgerBalanceError, adjust_refundable_rent, lock_booking_wallet

from .booking import BookingConflict
from .closures import current_closures
from .models import Booking, PickupCode
from .operations import (
    active_allocations,
    lock_operation_booking,
    lock_operation_units,
    ready_preparation,
    verify_assignment,
)

PICKUP_VALIDITY = timedelta(minutes=30)
FAILURE_WINDOW = timedelta(minutes=15)
MAX_FAILURES = 5


def _digest(booking_id, issued_at, code):
    return salted_hmac(
        "rentiva.pickup-code", f"{booking_id}:{issued_at.isoformat()}:{code}", algorithm="sha256"
    ).hexdigest()


@transaction.atomic
def issue_pickup_code(
    actor, booking_id, sequence, prepared_at, acknowledge_condition, *, recipient_name=""
):
    booking = lock_operation_booking(actor, booking_id, staff=False)
    if acknowledge_condition is not True:
        raise ValidationError({"acknowledge_condition": "Acknowledge the prepared record."})
    if (
        booking.current_revision.sequence != sequence
        or booking.prepared_at is None
        or booking.prepared_at != prepared_at
    ):
        raise BookingConflict("preparation_changed", "Review the current preparation record.")
    if booking.state != Booking.State.PREPARING:
        raise BookingConflict("pickup_unavailable", "This booking cannot issue a pickup code.")
    ready_preparation(booking, lock_operation_units(booking))
    now = timezone.now()
    if booking.no_show_at is None or booking.no_show_at <= now:
        raise BookingConflict("pickup_unavailable", "This booking cannot issue a pickup code.")
    current = PickupCode.objects.filter(booking=booking).first()
    saved_name = booking.current_revision.agreement["contact"]["name"].strip()
    if (
        saved_name
        and recipient_name
        and (_recipient_name(recipient_name) != _recipient_name(saved_name))
    ):
        raise ValidationError({"recipient_name": "Use the recipient on the saved agreement."})
    registered_name = saved_name or recipient_name.strip()
    if not registered_name or len(registered_name) > 301:
        raise ValidationError({"recipient_name": "Register a recipient name for pickup."})
    code = f"{randbelow(100_000_000):08d}"
    while current and compare_digest(current.digest, _digest(booking.pk, current.issued_at, code)):
        code = f"{randbelow(100_000_000):08d}"
    expiry = now + PICKUP_VALIDITY
    PickupCode.objects.update_or_create(
        booking=booking,
        defaults={
            "digest": _digest(booking.pk, now, code),
            "recipient_name": "" if saved_name else registered_name,
            "prepared_at": prepared_at,
            "issued_at": now,
            "expires_at": expiry,
            "used_at": None,
        },
    )
    return {"code": code, "expires_at": expiry}


def _recipient_name(value):
    return " ".join(normalize("NFKC", value).casefold().split())


def _check_credential(booking, code, recipient_name, now):
    credential = PickupCode.objects.filter(booking=booking).first()
    invalid = BookingConflict("pickup_code_invalid", "The pickup details could not be verified.")
    if not credential:
        return None, invalid
    window = credential.failed_since
    if window is None or now >= window + FAILURE_WINDOW:
        credential.failed_since = now
        credential.failures = 0
    if credential.failures >= MAX_FAILURES:
        return None, Throttled(wait=(window + FAILURE_WINDOW - now).total_seconds())
    if (
        not isinstance(code, str)
        or not re.fullmatch(r"[0-9]{8}", code)
        or not isinstance(recipient_name, str)
        or not _recipient_name(recipient_name)
        or credential.prepared_at != booking.prepared_at
        or credential.used_at
        or credential.expires_at <= now
        or not compare_digest(credential.digest, _digest(booking.pk, credential.issued_at, code))
        or _recipient_name(recipient_name)
        != _recipient_name(
            credential.recipient_name or booking.current_revision.agreement["contact"]["name"]
        )
    ):
        credential.failures += 1
        credential.save(update_fields=["failed_since", "failures"])
        return None, invalid
    return credential, None


def handover_booking(actor, booking_id, sequence, code, recipient_name, identity_checked):
    # Failed checks commit the counter without committing any physical or financial effect.
    with transaction.atomic():
        booking = lock_operation_booking(actor, booking_id, check_closure=True)
        if (
            booking.current_revision.sequence != sequence
            or booking.state != Booking.State.PREPARING
        ):
            raise BookingConflict(
                "booking_state_conflict", "Review the current booking before pickup."
            )
        units = lock_operation_units(booking)
        revision = booking.current_revision
        wallet = lock_booking_wallet(booking.customer)
        now = timezone.now()
        if booking.no_show_at is None or not revision.pickup_at <= now < booking.no_show_at:
            raise BookingConflict(
                "pickup_unavailable", "Pickup is outside its saved operating window."
            )
        if current_closures().filter(period__contains=now).exists():
            raise BookingConflict("pickup_closed", "The headquarters is closed for pickup.")
        credential, failure = _check_credential(booking, code, recipient_name, now)
        if not failure:
            _finish_handover(
                actor, booking, revision, credential, units, wallet, now, identity_checked
            )
    if failure:
        raise failure
    return booking


def _finish_handover(actor, booking, revision, credential, units, wallet, now, identity_checked):
    allocations = ready_preparation(booking, units)
    requires_id = any(row.unit.model.requires_pickup_id for row in allocations)
    if requires_id and identity_checked is not True:
        raise BookingConflict("visual_id_required", "Record the required visual identity check.")
    verify_assignment(
        booking, [(row.slot_id, row.unit.model_id, row.period, row.unit_id) for row in allocations]
    )
    if revision.rent_minor and wallet is None:
        raise LedgerBalanceError("The booking wallet is missing.")
    adjust_refundable_rent(wallet, -revision.rent_minor)
    active_allocations(booking).update(handed_over_at=now, due_at=revision.due_at)
    credential.digest = ""
    credential.used_at = now
    credential.save(update_fields=["digest", "used_at"])
    booking.state = Booking.State.HANDED_OVER
    booking.no_show_at = None
    booking.save(update_fields=["state", "no_show_at"])
    AuditEvent.objects.create(
        actor=actor,
        action="booking.handed_over",
        object_ref=f"booking:{booking.pk}",
        changes={"visual_id_checked": True} if requires_id else {},
    )
    record_result("booking.handed_over", booking.pk, booking.customer_id)
