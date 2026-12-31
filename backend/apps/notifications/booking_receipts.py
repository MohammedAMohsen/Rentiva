from datetime import datetime
from zoneinfo import ZoneInfo

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import formats
from django.utils.translation import gettext

from apps.rentals.cancellation import grace_deadline
from apps.rentals.models import BookingChange, Revision

from .branding import email_logo_url
from .formatting import fact_money, local_deadline, local_time
from .formatting import money as format_money
from .kinds import BOOKING_CHANGES, BOOKING_CONFIRMED
from .links import page_path, site_url
from .models import Receipt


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
    if revision.change.kind == BookingChange.Kind.NO_SHOW:
        return (
            gettext("Your booking was closed because it was not picked up"),
            gettext("The pickup window passed. The equipment below is no longer reserved."),
        )
    if not revision.agreement["items"]:
        if revision.change.kind == BookingChange.Kind.COMPANY_INABILITY:
            return (
                gettext("We could not provide your booking"),
                gettext("We are sorry. We could not provide the equipment below, so we cancelled "
                        "the booking without a fee."),
            )
        return (
            gettext("Your booking was cancelled"),
            gettext("The equipment below was cancelled at your request. "
                    "This receipt shows what was returned to your wallet."),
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


def wallet_rows(revision):
    if not revision.change_id:
        return [
            (gettext("Rent paid"), money(revision, revision.rent_minor)),
            (gettext("Security deposit held"), money(revision, revision.deposit_minor)),
            (
                gettext("Total deducted from available balance"),
                money(revision, revision.rent_minor + revision.deposit_minor),
            ),
        ]

    difference = revision.change.difference
    movements = (
        ("new_rent_minor", gettext("Additional rent")),
        ("new_deposit_minor", gettext("Additional deposit held")),
        (
            "fee_minor",
            gettext("Fee for not picking up")
            if revision.change.kind == BookingChange.Kind.NO_SHOW
            else gettext("Cancellation fee retained"),
        ),
        ("rent_refund_minor", gettext("Rent refunded")),
        ("deposit_release_minor", gettext("Deposit released")),
    )
    rows = [
        (label, money(revision, difference[key]))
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
    rows.append((label, money(revision, amount)))
    return rows


def money(revision, minor):
    return format_money(minor, revision.currency, revision.currency_exponent)


def equipment_rows(revision, items, language):
    rows = []
    for item in items:
        names = item["names"]
        package = item.get("package_labels") or {}
        rows.append(
            {
                "name": names.get(language) or names.get("en") or names.get("ar") or item["model"],
                "package": package.get(language) or package.get("en") or package.get("ar"),
                "quantity": item["quantity"],
                "rent": money(revision, item["rent_minor"]),
            }
        )
    return rows


def quantities(items):
    return [
        (item["model"], item["quantity"], item.get("package"), item.get("package_version"))
        for item in items
    ]


def previous_details(revision, zone, language):
    """Show what an update replaced. A new or cancelled booking has nothing to compare."""
    items = revision.agreement["items"]
    if not revision.change_id or not items:
        return {"previous_period": "", "previous_items": []}
    previous = revision.change.base
    old_items = previous.agreement["items"]
    changed = quantities(old_items) != quantities(items)
    period = ""
    if previous.pickup_at != revision.pickup_at or previous.due_at != revision.due_at:
        period = (
            f"{local_time(previous.pickup_at, zone.key)} – {local_time(previous.due_at, zone.key)}"
        )
    return {
        "previous_period": period,
        "previous_items": equipment_rows(revision, old_items, language) if changed else [],
    }


def schedule_details(schedule, zone):
    start = schedule.pickup_at.astimezone(zone)
    end = datetime.fromisoformat(schedule.agreement["pickup_ends_at"]).astimezone(zone)
    due = schedule.due_at.astimezone(zone)
    return {
        "pickup_date": formats.date_format(start, "j F Y"),
        "pickup_time": f"{start:%H:%M} – {end:%H:%M}",
        "return_date": formats.date_format(due, "j F Y"),
        "return_time": f"{due:%H:%M}",
    }


def page_details(language):
    arabic = language == "ar"
    return {
        "site_name": settings.SITE_NAME,
        "logo_url": email_logo_url(),
        "lang": language,
        "dir": "rtl" if arabic else "ltr",
        "align": "right" if arabic else "left",
        "opposite_align": "left" if arabic else "right",
        "button": gettext("View booking"),
        "fallback": gettext("If the button does not work, copy this address into your browser:"),
        "notice": gettext("Sign in to view your booking and manage it."),
    }


def render_booking_receipt(delivery, language):
    revision = receipt_revisions(delivery).select_related("booking", "change__base").get()
    # A cancelled agreement is empty, so its receipt lists what was cancelled.
    cancelled = not revision.agreement["items"]
    updated = bool(revision.change_id and not cancelled)
    schedule = revision.change.base if cancelled else revision
    zone = ZoneInfo(schedule.agreement["timezone"])
    extended = bool(revision.change_id and revision.change.kind == BookingChange.Kind.EXTEND)
    no_show = bool(revision.change_id and revision.change.kind == BookingChange.Kind.NO_SHOW)
    # Equipment already handed over cannot be cancelled, so an extension has no such deadline.
    grace_end = grace_deadline(revision) if not (cancelled or extended) else None
    title, introduction = receipt_heading(revision)
    event = delivery.notification.event
    rows = wallet_rows(revision)
    if "available_minor" in event.facts:
        rows.append(
            (gettext("Available balance after this"), fact_money(event.facts, "available_minor"))
        )
    receipt = Receipt.objects.filter(event=event).first()
    context = {
        **page_details(language),
        **schedule_details(schedule, zone),
        **previous_details(revision, zone, language),
        "title": title,
        "introduction": introduction,
        "version": revision.sequence,
        "cancelled": cancelled,
        "wallet_rows": rows,
        "receipt_number": receipt.number if receipt else "",
        "updated": updated,
        "extended": extended,
        "no_show": no_show,
        "reference": revision.booking.number,
        "grace_end": local_deadline(grace_end, zone.key) if grace_end else "",
        "items": equipment_rows(revision, schedule.agreement["items"], language),
        "rent": money(revision, revision.rent_minor),
        "deposit": money(revision, revision.deposit_minor),
        "has_deposit": bool(revision.deposit_minor and not revision.change_id),
        "link": site_url(page_path(event)),
    }
    return (
        f"{title} | {settings.SITE_NAME}",
        render_to_string("notifications/booking_receipt.txt", context),
        render_to_string("notifications/booking_receipt.html", context),
    )
