import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .balance_check import check_wallets
from .models import RefundAttempt, SettlementCase, SettlementDecision, SettlementRevision

logger = logging.getLogger(__name__)


@shared_task
def check_wallet_balances():
    return check_wallets()


def due_settlements():
    return (
        SettlementCase.objects.filter(
            current_revision__deadline_exclusive_at__lte=timezone.now(),
            current_revision__review_due=False,
            current_revision__decision__isnull=True,
        )
        .order_by("current_revision__deadline_exclusive_at", "pk")
        .values_list("pk", flat=True)[:100]
    )


@shared_task
def scan_settlement_deadlines():
    for case_id in due_settlements():
        try:
            flag_settlement_review(str(case_id))
        except Exception:
            # The next scan retries it. The cases behind it must not wait.
            logger.exception("Settlement case %s was not flagged for review.", case_id)


@shared_task
@transaction.atomic
def flag_settlement_review(case_id):
    # Publication and financial decisions serialize on the booking, not on a timer.
    from apps.notifications.staff import notify_claim_due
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
        notify_claim_due(case, revision)


@shared_task
def scan_refund_attempts():
    from .refund_processing import recover_refund_attempt

    count = 0
    for identifier in (
        RefundAttempt.objects.filter(
            part__state="processing", started_at__lte=timezone.now() - timedelta(minutes=15)
        )
        .order_by("started_at", "pk")
        .values_list("pk", flat=True)[:100]
    ):
        try:
            count += recover_refund_attempt(identifier)
        except Exception:
            logger.exception("Refund attempt %s was not moved to matching.", identifier)
    return count
