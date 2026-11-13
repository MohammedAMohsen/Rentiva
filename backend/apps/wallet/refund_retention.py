from datetime import timedelta

from django.db.models import Max
from django.utils import timezone

from .models import RefundPart


def refund_evidence_retained(wallet_id, *, source_id=None):
    parts = RefundPart.objects.filter(refund__wallet_id=wallet_id)
    if source_id is not None:
        parts = parts.filter(source_id=source_id)
    if parts.filter(closed_at__isnull=True).exists():
        return True
    latest = parts.aggregate(latest=Max("closed_at"))["latest"]
    return bool(latest and latest + timedelta(days=30) > timezone.now())


def funding_bookings(source_id):
    from apps.rentals.models import Booking

    from .models import FundAllocation

    return Booking.objects.filter(
        pk__in=FundAllocation.objects.filter(source_id=source_id, segment__isnull=False).values(
            "segment__line__revision__booking_id"
        )
    )


def funding_case_evidence_retained(source_id):
    """Follow immutable funding allocations; wallet is locked by the purge caller."""
    from apps.rentals.models import Inspection, OperationalIssue

    from .models import Dispute, IndependentSettlement, SettlementCase
    from .settlement_models import SettlementDecision

    bookings = funding_bookings(source_id)
    cases = SettlementCase.objects.filter(booking__in=bookings)
    if (
        bookings.filter(closed_at__isnull=True).exists()
        or cases.filter(current_revision__decision__isnull=True).exists()
        or Dispute.objects.filter(revision__case__in=cases, resolved_at__isnull=True).exists()
        or IndependentSettlement.objects.filter(case__in=cases, amount_minor__gt=0)
        .exclude(state="closed")
        .exists()
        or OperationalIssue.objects.filter(booking__in=bookings, closed_at__isnull=True).exists()
    ):
        return True
    clocks = [
        bookings.aggregate(latest=Max("closed_at"))["latest"],
        OperationalIssue.objects.filter(booking__in=bookings).aggregate(latest=Max("closed_at"))[
            "latest"
        ],
        Inspection.objects.filter(
            allocation__demand__booking__in=bookings, kind="return", supersedes__isnull=False
        ).aggregate(latest=Max("recorded_at"))["latest"],
        SettlementDecision.objects.filter(revision__case__in=cases).aggregate(
            latest=Max("decided_at")
        )["latest"],
        Dispute.objects.filter(revision__case__in=cases).aggregate(latest=Max("resolved_at"))[
            "latest"
        ],
    ]
    return any(value and value + timedelta(days=30) > timezone.now() for value in clocks)
