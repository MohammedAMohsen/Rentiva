from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import SettlementCase, SettlementDecision, SettlementRevision


@shared_task
def scan_settlement_deadlines():
    due = (
        SettlementCase.objects.filter(
            current_revision__deadline_exclusive_at__lte=timezone.now(),
            current_revision__review_due=False,
            current_revision__decision__isnull=True,
        )
        .order_by("current_revision__deadline_exclusive_at", "pk")
        .values_list("pk", flat=True)[:100]
    )
    for case_id in due:
        flag_settlement_review(str(case_id))


@shared_task
@transaction.atomic
def flag_settlement_review(case_id):
    # Publication and financial decisions serialize on the booking, not on a timer.
    from apps.rentals.models import Booking

    case = SettlementCase.objects.get(pk=case_id)
    Booking.objects.select_for_update().get(pk=case.booking_id)
    case.refresh_from_db()
    revision = SettlementRevision.objects.get(pk=case.current_revision_id)
    if (
        revision.deadline_exclusive_at <= timezone.now()
        and not SettlementDecision.objects.filter(revision=revision).exists()
    ):
        SettlementRevision.objects.filter(pk=revision.pk).update(review_due=True)


@shared_task
def scan_refund_attempts():
    from datetime import timedelta

    from .models import RefundAttempt
    from .refund_processing import recover_refund_attempt

    count = 0
    for identifier in (
        RefundAttempt.objects.filter(
            part__state="processing", started_at__lte=timezone.now() - timedelta(minutes=15)
        )
        .order_by("started_at", "pk")
        .values_list("pk", flat=True)[:100]
    ):
        count += recover_refund_attempt(identifier)
    return count
