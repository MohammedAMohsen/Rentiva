"""Every event kind, and the rule that decides how it reaches a person."""

from django.conf import settings

BOOKING_CONFIRMED = "booking.confirmed"
BOOKING_CHANGES = {
    "booking.changed": "amend",
    "booking.extended": "extend",
    "booking.cancelled": "cancel",
    "booking.company_inability": "company_inability",
    "booking.no_show": "no_show",
}
BOOKING_RECEIPTS = frozenset({BOOKING_CONFIRMED, *BOOKING_CHANGES})

# One message for the booking covers what happened to its units in ten minutes.
UNIT_EVENTS = frozenset({"booking.unit_returned", "booking.unit_inspected", "booking.late"})
RETURN_REMINDERS = frozenset({"reminder.return_24", "reminder.return_2"})

# Read by the customer on the site. The step before or after each one is mailed.
BELL_ONLY = frozenset({"topup.submitted", "refund.sent", "refund.unknown"})
# Links that sign a person in or prove an address belong in the mailbox only.
MAIL_ONLY = frozenset(
    {
        "security.activation",
        "security.reset_password",
        "security.change_email",
        "security.account_closed",
    }
)

STAFF_URGENT = frozenset(
    {
        "staff.booking_at_risk_urgent",
        "staff.wallet_difference",
        "staff.grants_changed",
        "staff.daily_operations",
    }
)
STAFF_DIGEST = frozenset(
    {
        "staff.topup_waiting",
        "staff.refund_waiting",
        "staff.refund_review_waiting",
        "staff.refund_matching",
        "staff.claim_disputed",
        "staff.claim_due",
        "staff.booking_confirmed",
        "staff.booking_changed",
        "staff.booking_late",
        "staff.inspection_overdue",
        "staff.booking_at_risk",
        "staff.support_new",
        "staff.support_message",
        "staff.mail_review",
        "staff.invitation_failed",
    }
)

# Account security mail has no switch: it always goes out.
MAIL_SWITCHES = {
    "BOOKING_CONFIRMATION_EMAIL_ENABLED": {BOOKING_CONFIRMED},
    "BOOKING_CHANGE_EMAIL_ENABLED": set(BOOKING_CHANGES),
    "HANDOVER_EMAIL_ENABLED": {"booking.handed_over", *UNIT_EVENTS},
    "MONEY_EMAIL_ENABLED": {
        "topup.approved",
        "topup.rejected",
        "topup.corrected",
        "refund.requested",
        "refund.complete",
        "refund.rejected",
        "refund.needs_consent",
        "refund.plan_changed",
    },
    "CLAIM_EMAIL_ENABLED": {"settlement.published", "settlement.disputed", "settlement.decided"},
    "SUPPORT_EMAIL_ENABLED": {"support.reply"},
    "STAFF_EMAIL_ENABLED": STAFF_URGENT | STAFF_DIGEST,
    "REMINDERS_ENABLED": {"reminder.pickup", "reminder.objection", *RETURN_REMINDERS},
}

# Each of these moved or reserved money, so its document carries a receipt number.
RECEIPT_KINDS = BOOKING_RECEIPTS | {
    "topup.approved",
    "topup.corrected",
    "refund.requested",
    "refund.complete",
    "refund.rejected",
    "settlement.published",
    "settlement.disputed",
    "settlement.decided",
}


def is_security(kind):
    return kind.startswith("security.")


def mailed_kinds():
    """The kinds a server may send now, account security aside."""
    return {
        kind
        for switch, kinds in MAIL_SWITCHES.items()
        if getattr(settings, switch)
        for kind in kinds
    }


def mail_switched_on(kind):
    return is_security(kind) or kind in mailed_kinds()


def reminders_enabled():
    return settings.DEMO_MODE or settings.REMINDERS_ENABLED
