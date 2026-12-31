from celery import shared_task
from django.db import transaction
from django.db.models import Exists, OuterRef
from django.utils import timezone

from .changes import OPEN_BOOKINGS, mark_no_show
from .closures import closed_periods, overlaps_saved_pickup, saved_pickup_window
from .models import (
    Allocation,
    Booking,
    BookingChange,
    Cart,
    Inspection,
    OperationalIssue,
    ReturnRecord,
)
from .returns import update_unit_issue


@shared_task
def cleanup_guest_carts():
    with transaction.atomic():
        expired = list(
            Cart.objects.select_for_update(skip_locked=True)
            .filter(guest_digest__isnull=False, expires_at__lte=timezone.now())
            .order_by("expires_at", "pk")
            .values_list("pk", flat=True)[:500]
        )
        deleted, counts = Cart.objects.filter(pk__in=expired).delete()
        return counts.get("rentals.Cart", 0) if deleted else 0


@shared_task
def close_booking_no_show(booking_id, revision):
    return mark_no_show(booking_id, revision)


@shared_task
def scan_booking_no_shows():
    due = (
        Booking.objects.filter(
            state__in=OPEN_BOOKINGS,
            no_show_at__lte=timezone.now(),
        )
        .alias(saved_pickup_window=saved_pickup_window())
        .filter(~overlaps_saved_pickup(closed_periods()))
        .order_by("no_show_at", "pk")
        .values_list("pk", "current_revision__sequence")[:100]
    )
    for booking_id, revision in due:
        close_booking_no_show.delay(str(booking_id), revision)


@shared_task
def scan_operational_issues():
    now = timezone.now()
    late = OperationalIssue.objects.filter(
        allocation_id=OuterRef("pk"), kind=OperationalIssue.Kind.LATE, closed_at__isnull=True,
    )
    late_ids = Allocation.objects.filter(
        active=True, handed_over_at__isnull=False, due_at__lt=now,
    ).filter(~Exists(late)).order_by("due_at", "pk").values_list("pk", flat=True)[:100]
    inspected = Inspection.objects.filter(
        allocation_id=OuterRef("allocation_id"), kind=Inspection.Kind.RETURN,
    )
    overdue = OperationalIssue.objects.filter(
        allocation_id=OuterRef("allocation_id"), kind=OperationalIssue.Kind.INSPECTION_OVERDUE,
        closed_at__isnull=True,
    )
    inspection_ids = ReturnRecord.objects.filter(inspect_by__lt=now).filter(
        ~Exists(inspected), ~Exists(overdue),
    ).order_by("inspect_by", "pk").values_list("allocation_id", flat=True)[:100]
    for allocation_id in late_ids:
        update_unit_issue(allocation_id, OperationalIssue.Kind.LATE)
    for allocation_id in inspection_ids:
        update_unit_issue(allocation_id, OperationalIssue.Kind.INSPECTION_OVERDUE)
    from apps.notifications.staff import scan_threatened_bookings

    scan_threatened_bookings()


@shared_task
@transaction.atomic
def cleanup_change_previews():
    expired = list(
        BookingChange.objects.select_for_update(of=("self",), skip_locked=True)
        .filter(expires_at__lte=timezone.now(), result__isnull=True)
        .order_by("expires_at", "pk")
        .values_list("pk", flat=True)[:500]
    )
    if not expired:
        return 0
    # The result can have been committed just before the lock was acquired.
    _, counts = BookingChange.objects.filter(pk__in=expired, result__isnull=True).delete()
    return counts.get("rentals.BookingChange", 0)
