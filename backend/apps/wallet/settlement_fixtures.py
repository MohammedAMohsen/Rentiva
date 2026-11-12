from unittest.mock import patch
from uuid import uuid4

from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import next_rental_day
from apps.rentals.models import Allocation
from apps.rentals.operations import prepare_booking
from apps.rentals.pickup import handover_booking, issue_pickup_code
from apps.rentals.quotes import create_phone_quote
from apps.rentals.returns import inspect_return, receive_unit


def inspected_booking(owner, ops, model, unit):
    day = next_rental_day()
    quote = create_phone_quote(
        ops, owner.pk, day, day, [{"model": model.slug, "quantity": 1}], {"kind": "personal"}
    )
    revision, _ = confirm_booking(owner, quote.public_id, quote.revision, uuid4().hex)
    slot = revision.lines.get().pricesegment_set.get().slot
    with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
        booking = prepare_booking(
            ops,
            revision.booking_id,
            1,
            {slot.pk: {"unit_id": unit.pk, "accessories": ["Case"], "condition": "Good"}},
        )
        credential = issue_pickup_code(owner, booking.pk, 1, booking.prepared_at, True)
        handover_booking(
            ops, booking.pk, 1, credential["code"], revision.agreement["contact"]["name"], False
        )
    allocation = Allocation.objects.get(demand__booking=booking)
    with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
        receive_unit(ops, booking.pk, allocation.pk)
        inspection = inspect_return(
            ops,
            booking.pk,
            allocation.pk,
            {
                "result": "damaged",
                "accessories": ["Case"],
                "condition": "Cracked case",
                "customer_note": "Repair estimate needed",
                "team_note": "Private shelf note",
            },
        )
    return revision, allocation, inspection
