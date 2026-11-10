from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .changes import OPEN_BOOKINGS, mark_no_show
from .models import Booking, BookingChange, Cart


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
        .order_by("no_show_at", "pk")
        .values_list("pk", "current_revision__sequence")[:100]
    )
    for booking_id, revision in due:
        close_booking_no_show.delay(str(booking_id), revision)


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
