from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import formats
from django.utils.translation import gettext

from apps.rentals.cancellation import grace_deadline
from apps.rentals.models import BookingChange, Revision

from .branding import email_logo_url
from .models import BOOKING_CHANGES, BOOKING_CONFIRMED


def receipt_revisions(delivery):
    event = delivery.notification.event
    revisions = Revision.objects.filter(
        booking_id=event.resource_ref,
        booking__customer_id=delivery.notification.recipient_id,
    )
    if event.kind == BOOKING_CONFIRMED and event.occurrence_ref is None:
        return revisions.filter(sequence=1, quote__isnull=False, change__isnull=True)
    if event.occurrence_ref is None or event.kind not in BOOKING_CHANGES:
        return revisions.none()
    return revisions.filter(
        change_id=event.occurrence_ref,
        change__kind=BOOKING_CHANGES[event.kind],
        change__base__booking_id=event.resource_ref,
    )


def receipt_heading(revision):
    if not revision.change_id:
        return (
            gettext("Your booking is confirmed"),
            gettext(
                "This receipt records your booking at confirmation. "
                "Open your booking for the latest details."
            ),
        )
    if not revision.agreement["items"]:
        return (
            gettext("Your booking was cancelled"),
            gettext("The equipment below was cancelled. You no longer need to pick it up."),
        )
    if revision.change.kind == BookingChange.Kind.COMPANY_INABILITY:
        return (
            gettext("Your booking was partially cancelled"),
            gettext("Some equipment is unavailable. The remaining items are listed below."),
        )
    if revision.change.kind == BookingChange.Kind.EXTEND:
        return (
            gettext("Your rental was extended"),
            gettext("The new return deadline applies to the equipment still in your care."),
        )
    return (
        gettext("Your booking was updated"),
        gettext("Here are the revised booking details and the effect on your wallet."),
    )


def wallet_rows(revision, money):
    if not revision.change_id:
        return [
            (gettext("Rent paid"), money(revision.rent_minor)),
            (gettext("Security deposit held"), money(revision.deposit_minor)),
            (
                gettext("Total deducted from available balance"),
                money(revision.rent_minor + revision.deposit_minor),
            ),
        ]

    difference = revision.change.difference
    movements = (
        ("new_rent_minor", gettext("Additional rent")),
        ("new_deposit_minor", gettext("Additional deposit held")),
        ("fee_minor", gettext("Cancellation fee retained")),
        ("rent_refund_minor", gettext("Rent refunded")),
        ("deposit_release_minor", gettext("Deposit released")),
    )
    rows = [
        (label, money(difference[key]))
        for key, label in movements
        if int(difference[key]) or (key == "fee_minor" and not revision.agreement["items"])
    ]
    if int(difference["amount_due_minor"]):
        label = gettext("Net deducted from available balance")
        amount = difference["amount_due_minor"]
    elif int(difference["wallet_credit_minor"]):
        label = gettext("Net credited to available balance")
        amount = difference["wallet_credit_minor"]
    else:
        label, amount = gettext("No change to available balance"), 0
    rows.append((label, money(amount)))
    return rows


def render_booking_receipt(delivery, language):
    revision = receipt_revisions(delivery).select_related("change__base").get()
    cancelled = not revision.agreement["items"]
    schedule = revision.change.base if cancelled else revision
    agreement = schedule.agreement
    zone = ZoneInfo(agreement["timezone"])
    start = schedule.pickup_at.astimezone(zone)
    end = datetime.fromisoformat(agreement["pickup_ends_at"]).astimezone(zone)
    due = schedule.due_at.astimezone(zone)

    def money(minor):
        value = Decimal(minor).scaleb(-revision.currency_exponent)
        return f"{value:,.{revision.currency_exponent}f} {revision.currency}"

    def equipment(items):
        for item in items:
            names = item["names"]
            package = item.get("package_labels") or {}
            yield {
                "name": names.get(language) or names.get("en") or names.get("ar") or item["model"],
                "package": package.get(language) or package.get("en") or package.get("ar"),
                "quantity": item["quantity"],
                "rent": money(item["rent_minor"]),
            }

    def quantities(lines):
        return [
            (line["model"], line["quantity"], line.get("package"), line.get("package_version"))
            for line in lines
        ]

    items = list(equipment(agreement["items"]))
    title, introduction = receipt_heading(revision)
    previous = revision.change.base if revision.change_id else None
    previous_period = ""
    previous_items = []
    if previous and not cancelled:
        old_items = previous.agreement["items"]
        if quantities(old_items) != quantities(agreement["items"]):
            previous_items = list(equipment(old_items))
        if previous.pickup_at != revision.pickup_at or previous.due_at != revision.due_at:
            previous_period = (
                f"{previous.pickup_at.astimezone(zone):%Y-%m-%d %H:%M} – "
                f"{previous.due_at.astimezone(zone):%Y-%m-%d %H:%M}"
            )
    grace_end = grace_deadline(revision) if not cancelled else None
    context = {
        "site_name": settings.SITE_NAME,
        "logo_url": email_logo_url(),
        "title": title,
        "introduction": introduction,
        "version": revision.sequence,
        "cancelled": cancelled,
        "previous_period": previous_period,
        "previous_items": previous_items,
        "wallet_rows": wallet_rows(revision, money),
        "updated": bool(previous and not cancelled),
        "extended": bool(previous and revision.change.kind == BookingChange.Kind.EXTEND),
        "lang": language,
        "dir": "rtl" if language == "ar" else "ltr",
        "align": "right" if language == "ar" else "left",
        "opposite_align": "left" if language == "ar" else "right",
        "reference": revision.booking_id,
        "grace_end": grace_end.astimezone(zone).strftime("%Y-%m-%d %H:%M:%S") if grace_end else "",
        "pickup_date": formats.date_format(start, "j F Y"),
        "pickup_time": f"{start:%H:%M} – {end:%H:%M}",
        "return_date": formats.date_format(due, "j F Y"),
        "return_time": f"{due:%H:%M}",
        "items": items,
        "rent": money(revision.rent_minor),
        "deposit": money(revision.deposit_minor),
        "has_deposit": bool(revision.deposit_minor and not previous),
        "link": (
            f"{settings.EMAIL_FRONTEND_PROTOCOL}://{settings.DOMAIN}"
            f"/account/bookings/{revision.booking_id}"
        ),
        "button": gettext("View booking"),
        "fallback": gettext("If the button does not work, copy this address into your browser:"),
        "notice": gettext("Sign in to view your booking and manage it."),
    }
    return (
        f"{title} | {settings.SITE_NAME}",
        render_to_string("notifications/booking_receipt.txt", context),
        render_to_string("notifications/booking_receipt.html", context),
    )
