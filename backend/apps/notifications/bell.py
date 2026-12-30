"""What one person sees in the bell."""

from django.db.models import Q

from apps.accounts.models import StaffAccess

from .kinds import MAIL_ONLY
from .models import Notification

CATEGORIES = {
    "topup": "money",
    "refund": "money",
    "booking": "booking",
    "reminder": "booking",
    "settlement": "claim",
    "support": "support",
    "security": "security",
}
GRANT_CATEGORIES = {
    "finance": "money",
    "operations": "booking",
    "support": "support",
    "support.assign": "support",
}
# The reader has something to do, or something may be wrong.
HIGH = frozenset(
    {
        "refund.needs_consent",
        "refund.plan_changed",
        "booking.late",
        "booking.company_inability",
        "settlement.published",
        "reminder.return_2",
        "reminder.objection",
        "security.password_changed",
        "security.email_change_requested",
        "staff.booking_at_risk_urgent",
        "staff.wallet_difference",
    }
)


def visible_notifications(user):
    """Own notices. A staff notice disappears with the grant it needs."""
    grants = StaffAccess.objects.filter(user=user).values_list("grants", flat=True).first() or []
    return Notification.objects.filter(
        Q(event__grant="") | Q(event__grant__in=grants), recipient=user
    ).exclude(event__kind__in=MAIL_ONLY)


def category(event):
    if event.kind.startswith("staff."):
        return GRANT_CATEGORIES.get(event.grant, "team")
    return CATEGORIES.get(event.kind.partition(".")[0], "account")
