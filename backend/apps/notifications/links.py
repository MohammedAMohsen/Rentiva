"""The site page each event opens. Mail and the bell never point at the API."""

from django.conf import settings

ACCOUNT = "/account"
STAFF = "/staff"


def booking_page(event):
    return f"/account/bookings/{event.resource_ref}"


def claim_page(event):
    # A claim has no page of its own yet. It belongs to a booking, which has one.
    booking = event.facts.get("booking")
    return f"/account/bookings/{booking}" if booking else "/account/bookings"


def refund_page(event):
    refund = event.facts.get("refund")
    return f"/account/wallet/refunds/{refund}" if refund else "/account/wallet/refunds"


def staff_booking_page(event):
    return f"/staff/bookings/{event.resource_ref}"


def fixed(path):
    return lambda event: path


PAGES = {
    "refund.plan_changed": lambda event: f"/account/wallet/refunds/reviews/{event.resource_ref}",
    "reminder.objection": claim_page,
    "staff.topup_waiting": lambda event: f"/staff/finance/topups/{event.resource_ref}",
    "staff.refund_waiting": lambda event: f"/staff/finance/refunds/{event.resource_ref}",
    "staff.refund_matching": lambda event: f"/staff/finance/refunds/{event.resource_ref}",
    "staff.refund_review_waiting": (
        lambda event: f"/staff/finance/refunds/reviews/{event.resource_ref}"
    ),
    "staff.claim_disputed": fixed("/staff/finance"),
    "staff.claim_due": fixed("/staff/finance"),
    "staff.wallet_difference": fixed("/staff/finance"),
    "staff.booking_confirmed": staff_booking_page,
    "staff.booking_changed": staff_booking_page,
    "staff.booking_late": staff_booking_page,
    "staff.inspection_overdue": staff_booking_page,
    "staff.booking_at_risk": staff_booking_page,
    "staff.booking_at_risk_urgent": staff_booking_page,
    "staff.daily_operations": fixed("/staff/today"),
}
# Support and mail review have no pages yet, so they open the nearest home page.
PREFIX_PAGES = {
    "booking": booking_page,
    "reminder": booking_page,
    "topup": lambda event: f"/account/wallet/topups/{event.resource_ref}",
    "refund": refund_page,
    "settlement": claim_page,
    "support": fixed(ACCOUNT),
    "security": fixed("/account/security"),
    "staff": fixed(STAFF),
}


def page_path(event):
    page = PAGES.get(event.kind) or PREFIX_PAGES.get(event.kind.partition(".")[0])
    return page(event) if page else ACCOUNT


def site_url(path):
    return f"{settings.EMAIL_FRONTEND_PROTOCOL}://{settings.DOMAIN}{path}"
