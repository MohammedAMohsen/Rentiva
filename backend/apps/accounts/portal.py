from zoneinfo import ZoneInfo

from django.db.models import Count, Q
from django.utils import timezone

from apps.notifications.models import Notification
from apps.rentals.booking_views import current_bookings
from apps.rentals.models import Booking
from apps.support.models import Message
from apps.wallet.models import Wallet
from apps.wallet.settlement_models import SettlementCase

from .operating import current_operating_version, operating_status


def portal_metadata(version=None):
    version = version or current_operating_version()
    configuration = version.configuration if version else {}
    zone = configuration.get("calendar", {}).get("timezone")
    currency = configuration.get("currency", {})
    now = timezone.now()
    return {
        "generated_at": now,
        "timezone": zone,
        "local_date": now.astimezone(ZoneInfo(zone)).date() if zone else None,
        "currency": currency.get("code"),
        "currency_exponent": currency.get("exponent"),
    }


def customer_dashboard(owner):
    bookings = current_bookings(owner).defer("agreement")
    counts = bookings.aggregate(
        upcoming=Count("pk", filter=Q(booking__state__in=["confirmed", "preparing"])),
        active=Count(
            "pk", filter=Q(booking__state__in=["handed_over", "partial_return", "inspection"])
        ),
    )
    wallet = Wallet.objects.filter(owner=owner).first()
    # Count visible replies, never internal notes or delivery/receipt guesses.
    replies = Message.objects.filter(
        conversation__owner=owner,
        from_staff=True,
        internal=False,
    ).exclude(receipts__viewer=owner)
    cases = SettlementCase.objects.filter(
        booking__customer=owner,
        current_revision__isnull=False,
        current_revision__decision__isnull=True,
    )
    rows = bookings.filter(
        booking__state__in=[
            Booking.State.CONFIRMED,
            Booking.State.PREPARING,
            Booking.State.HANDED_OVER,
            Booking.State.PARTIAL_RETURN,
            Booking.State.INSPECTION,
        ]
    ).order_by("due_at", "booking_id")[:5]
    return {
        **portal_metadata(),
        **counts,
        "unread_notifications": Notification.objects.filter(
            recipient=owner, read_at__isnull=True
        ).count(),
        "unseen_support_replies": replies.count(),
        "open_settlements": cases.count(),
        "bookings": rows,
        "wallet": {
            "currency": wallet.currency if wallet else None,
            "exponent": wallet.exponent if wallet else None,
            "available_minor": wallet.available_minor if wallet else 0,
            "held_minor": wallet.held_minor if wallet else 0,
        },
        "operating_status": operating_status(),
    }
