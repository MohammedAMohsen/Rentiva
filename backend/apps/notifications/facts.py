"""What each document says, read from the rows saved by the event's own transaction.

The result is stored on the event. A balance, price or name that changes later
cannot change a message or a retry. Bank accounts are stored masked, and staff
events never hold a customer's name or a transfer reference.
"""

from datetime import datetime

from django.db.models import Sum

from apps.rentals.models import (
    Allocation,
    Booking,
    Inspection,
    PriceSegment,
    ReturnRecord,
)
from apps.wallet.models import (
    Dispute,
    LedgerEntry,
    RefundDestinationReview,
    RefundPart,
    RefundRequest,
    SettlementDecision,
    SettlementRevision,
    TopUpRequest,
    Wallet,
)

from .kinds import BOOKING_RECEIPTS

# Wallet documents have no booking, so they use the headquarters clock.
HEADQUARTERS_ZONE = "Asia/Gaza"


def wallet_facts(wallet):
    return {
        "currency": wallet.currency,
        "exponent": wallet.exponent,
        "available_minor": wallet.available_minor,
        "zone": HEADQUARTERS_ZONE,
    }


def booking_facts(booking):
    revision = booking.current_revision
    facts = {
        "booking": str(booking.pk),
        "booking_number": booking.number,
        "zone": revision.agreement["timezone"],
        "currency": revision.currency,
        "exponent": revision.currency_exponent,
    }
    wallet = Wallet.objects.filter(owner_id=booking.customer_id).first()
    if wallet:
        facts["available_minor"] = wallet.available_minor
    return facts


def find_booking(booking_id):
    return (
        Booking.objects.select_related("current_revision")
        .filter(pk=booking_id, current_revision__isnull=False)
        .first()
    )


def equipment(allocation):
    model = allocation.unit.model
    return {"names": model.names, "slug": model.slug}


def topup_facts(kind, resource, occurrence):
    topup = TopUpRequest.objects.select_related("wallet").filter(public_id=resource).first()
    if topup is None:
        return {}
    facts = {
        **wallet_facts(topup.wallet),
        "amount_minor": topup.requested_minor,
        "reference": topup.submitted_reference,
    }
    if kind in ("topup.approved", "topup.corrected"):
        transfer = topup.verified_transfer
        facts.update(amount_minor=transfer.amount_minor, reference=transfer.canonical_reference)
    if kind == "topup.rejected":
        facts["reason"] = topup.rejection_reason
    if kind == "topup.corrected":
        correction = topup.correction
        facts.update(
            reversed_minor=correction.reversed_minor,
            remainder_minor=correction.remainder_minor,
            reason=correction.reason,
        )
    return facts


def refund_part_row(part):
    from apps.wallet.refund_destinations import masked_account

    return {"account": masked_account(part.destination.account), "amount_minor": part.amount_minor}


def refund_request_facts(kind, resource, occurrence):
    refund = RefundRequest.objects.select_related("wallet").filter(pk=resource).first()
    if refund is None:
        return {}
    parts = refund.parts.select_related("destination")
    if kind == "refund.needs_consent":
        parts = parts.filter(state="needs_consent")
    rows = [refund_part_row(part) for part in parts]
    return {
        **wallet_facts(refund.wallet),
        "refund": str(refund.pk),
        "amount_minor": sum(row["amount_minor"] for row in rows),
        "parts": rows,
    }


def refund_part_facts(kind, resource, occurrence):
    part = (
        RefundPart.objects.select_related("refund__wallet", "destination")
        .filter(pk=resource)
        .first()
    )
    if part is None:
        return {}
    attempt = getattr(part, "attempt", None)
    return {
        **wallet_facts(part.refund.wallet),
        "refund": str(part.refund_id),
        "amount_minor": part.amount_minor,
        "parts": [refund_part_row(part)],
        "reference": str(attempt.send_reference) if attempt else "",
        # A matching note is written for the team. A rejection reason is for the customer.
        "reason": part.reason if kind == "refund.rejected" and attempt is None else "",
    }


def refund_plan_facts(kind, resource, occurrence):
    review = RefundDestinationReview.objects.select_related("wallet").filter(pk=resource).first()
    if review is None:
        return {}
    return {
        **wallet_facts(review.wallet),
        "amount_minor": review.amount_minor,
        "change": review.change_reason,
    }


def booking_receipt_facts(kind, resource, occurrence):
    booking = find_booking(resource)
    if booking is None:
        return {}
    facts = booking_facts(booking)
    if kind == "booking.company_inability":
        facts["whole"] = not booking.current_revision.agreement["items"]
    return facts


def handover_facts(kind, resource, occurrence):
    booking = find_booking(resource)
    if booking is None:
        return {}
    from apps.rentals.operations import latest_inspections

    allocations = (
        Allocation.objects.filter(
            demand__booking=booking, active=True, handed_over_at__isnull=False
        )
        .select_related("unit__model")
        .order_by("pk")
    )
    prepared = latest_inspections([row.pk for row in allocations], Inspection.Kind.HANDOVER)
    items = []
    for allocation in allocations:
        inspection = prepared.get(allocation.pk)
        items.append(
            {
                **equipment(allocation),
                "accessories": inspection.accessories if inspection else [],
                "condition": inspection.condition if inspection else "",
            }
        )
    return {
        **booking_facts(booking),
        "due_at": booking.current_revision.due_at.isoformat(),
        "deposit_minor": booking.current_revision.deposit_minor,
        "items": items,
    }


def returned_facts(kind, resource, occurrence):
    record = (
        ReturnRecord.objects.select_related(
            "allocation__unit__model", "allocation__demand__booking__current_revision"
        )
        .filter(pk=occurrence)
        .first()
    )
    if record is None:
        return {}
    return {
        **booking_facts(record.allocation.demand.booking),
        **equipment(record.allocation),
        "allocation": record.allocation_id,
        "returned_at": record.returned_at.isoformat(),
        "due_at": record.due_at.isoformat(),
    }


def inspected_facts(kind, resource, occurrence):
    inspection = (
        Inspection.objects.select_related(
            "allocation__unit__model", "allocation__demand__booking__current_revision"
        )
        .filter(pk=occurrence)
        .first()
    )
    if inspection is None:
        return {}
    released = LedgerEntry.objects.filter(
        kind=LedgerEntry.Kind.RELEASE, operation_ref=inspection.pk
    ).aggregate(total=Sum("delta_available", default=0))["total"]
    return {
        **booking_facts(inspection.allocation.demand.booking),
        **equipment(inspection.allocation),
        "allocation": inspection.allocation_id,
        "result": inspection.result,
        "note": inspection.customer_note,
        "corrected": inspection.supersedes_id is not None,
        "released_minor": released,
    }


def late_facts(allocation):
    booking = allocation.demand.booking
    segment = (
        PriceSegment.objects.filter(
            slot_id=allocation.slot_id, line__revision=booking.current_revision
        )
        .order_by("-end_date", "-pk")
        .first()
    )
    return {
        **booking_facts(booking),
        **equipment(allocation),
        "allocation": allocation.pk,
        "due_at": allocation.due_at.isoformat(),
        "daily_minor": segment.daily_minor if segment else None,
    }


def claim_facts(revision):
    booking = revision.case.booking
    return {
        **booking_facts(booking),
        **equipment(revision.case.allocation),
        "deadline": revision.deadline_exclusive_at.isoformat(),
        "deadline_date": revision.deadline_local_date.isoformat(),
        "zone": revision.timezone,
        "total_minor": revision.total_minor,
    }


def claim_revisions():
    return SettlementRevision.objects.select_related(
        "case__booking__current_revision", "case__allocation__unit__model"
    )


def moved(kind, field, references):
    entries = LedgerEntry.objects.filter(kind=kind, operation_ref__in=references)
    return abs(entries.aggregate(total=Sum(field, default=0))["total"])


def published_claim_facts(kind, resource, occurrence):
    revision = claim_revisions().filter(pk=occurrence).first()
    if revision is None:
        return {}
    return {
        **claim_facts(revision),
        "reason": revision.reason,
        "held_minor": revision.held_minor,
        "independent_minor": revision.independent_minor,
        "released_minor": moved(LedgerEntry.Kind.RELEASE, "delta_available", [revision.pk]),
        "revised": revision.sequence > 1,
        "lines": [
            {
                "kind": line.kind,
                "amount_minor": line.amount_minor,
                # The late line is priced by the system, so it needs no written reason.
                "rationale": "" if line.kind == "late" else line.rationale,
                "days": line.facts.get("days"),
                "daily_minor": line.facts.get("daily_minor"),
            }
            for line in revision.lines.all()
        ],
    }


def disputed_claim_facts(kind, resource, occurrence):
    dispute = Dispute.objects.filter(pk=occurrence).first()
    if dispute is None:
        return {}
    return {
        **claim_facts(claim_revisions().get(pk=dispute.revision_id)),
        "amount_minor": dispute.amount_minor,
        "reason": dispute.reason,
        "released_minor": moved(LedgerEntry.Kind.RELEASE, "delta_available", [dispute.pk]),
    }


def decided_claim_facts(kind, resource, occurrence):
    decision = SettlementDecision.objects.filter(pk=occurrence).first()
    if decision is None:
        return {}
    revision = claim_revisions().get(pk=decision.revision_id)
    due = getattr(revision.case, "independent", None)
    references = [decision.pk]
    return {
        **claim_facts(revision),
        "assessed_minor": decision.assessed_minor,
        "reason": decision.rationale,
        "charged_minor": moved(LedgerEntry.Kind.SETTLEMENT, "delta_held", references),
        "released_minor": moved(LedgerEntry.Kind.RELEASE, "delta_available", references),
        "returned_minor": moved(
            LedgerEntry.Kind.SETTLEMENT_REFUND, "delta_available", references
        ),
        "due_minor": due.amount_minor if due and due.state == "due" else 0,
    }


def reminder_facts(reminder):
    facts = booking_facts(reminder.booking)
    if reminder.settlement_revision_id:
        revision = claim_revisions().get(pk=reminder.settlement_revision_id)
        return {**claim_facts(revision), "case": str(revision.case_id)}
    agreement = reminder.revision.agreement
    if reminder.kind == "pickup":
        facts["pickup_at"] = reminder.revision.pickup_at.isoformat()
        facts["pickup_ends_at"] = datetime.fromisoformat(agreement["pickup_ends_at"]).isoformat()
        return facts
    outstanding = (
        Allocation.objects.filter(
            demand__booking=reminder.booking,
            active=True,
            handed_over_at__isnull=False,
            due_at=reminder.expires_at,
        )
        .select_related("unit__model")
        .order_by("pk")
    )
    facts["due_at"] = reminder.expires_at.isoformat()
    facts["items"] = [equipment(allocation) for allocation in outstanding]
    return facts


BUILDERS = {
    **dict.fromkeys(
        ("topup.submitted", "topup.approved", "topup.rejected", "topup.corrected"), topup_facts
    ),
    **dict.fromkeys(("refund.requested", "refund.needs_consent"), refund_request_facts),
    **dict.fromkeys(
        ("refund.sent", "refund.unknown", "refund.complete", "refund.rejected"), refund_part_facts
    ),
    "refund.plan_changed": refund_plan_facts,
    **dict.fromkeys(BOOKING_RECEIPTS, booking_receipt_facts),
    "booking.handed_over": handover_facts,
    "booking.unit_returned": returned_facts,
    "booking.unit_inspected": inspected_facts,
    "settlement.published": published_claim_facts,
    "settlement.disputed": disputed_claim_facts,
    "settlement.decided": decided_claim_facts,
}


def collect_facts(kind, resource, occurrence):
    """Empty when the event has no saved row to read: the text then names the event only."""
    builder = BUILDERS.get(kind)
    return builder(kind, resource, occurrence) if builder else {}
