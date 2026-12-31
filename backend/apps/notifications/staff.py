"""Tell the team about work that waits for it.

Each event reaches everyone who holds its grant, except the person the work is
about: nobody decides about their own money. Most mail waits for the half-hourly
digest. Urgent kinds go out at once.
"""

from datetime import timedelta
from uuid import NAMESPACE_URL, uuid4, uuid5

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import OperatingState, User
from apps.rentals.models import Booking

from .models import BookingThreat, Delivery, Event
from .services import announce

URGENT_WINDOW = timedelta(hours=24)
REVIEW_GAP = timedelta(minutes=30)
SUMMARY_HOUR = 8
SUMMARY_ROWS = 20
BOOKING_CHANGED = frozenset(
    {"booking.changed", "booking.extended", "booking.cancelled", "booking.no_show"}
)


def occurrence(kind, *parts):
    """A stable reference, so repeating a scan never repeats its event."""
    return uuid5(NAMESPACE_URL, ":".join(["rentiva", kind, *map(str, parts)]))


def grant_holders(grant, *, exclude=()):
    return list(
        User.objects.filter(
            is_active=True,
            is_banned=False,
            closed_at__isnull=True,
            staffaccess__grants__contains=[grant],
        )
        .exclude(pk__in=exclude)
        .order_by("pk")
        .values_list("pk", flat=True)
    )


@transaction.atomic
def notify_staff(
    kind,
    resource_ref,
    grant,
    *,
    occurrence_ref=None,
    facts=None,
    exclude=(),
    recipients=None,
):
    """Return True when a new event was created."""
    if recipients is None:
        recipients = grant_holders(grant, exclude=exclude)
    if not recipients:
        return False
    event, created = Event.objects.get_or_create(
        kind=kind,
        resource_ref=resource_ref,
        occurrence_ref=occurrence_ref,
        defaults={"grant": grant, "facts": facts or {}},
    )
    if created:
        announce(event, recipients)
    return created


def money_facts(facts, *keys):
    kept = ("booking_number", "currency", "exponent", *keys)
    return {key: facts[key] for key in kept if key in facts}


def booking_times(booking):
    revision = booking.current_revision
    return {
        "booking_number": booking.number,
        "zone": revision.agreement["timezone"],
        "pickup_at": revision.pickup_at.isoformat(),
        "due_at": revision.due_at.isoformat(),
    }


def follow_customer_event(event, customer_id):
    """The staff side of an event the customer was just told about."""
    kind, resource, facts = event.kind, event.resource_ref, event.facts
    if not facts:
        return
    if kind == "topup.submitted":
        notify_staff(
            "staff.topup_waiting",
            resource,
            "finance",
            facts=money_facts(facts, "amount_minor"),
            exclude=[customer_id],
        )
    elif kind == "refund.requested":
        notify_staff(
            "staff.refund_waiting",
            resource,
            "finance",
            facts=money_facts(facts, "amount_minor"),
            exclude=[customer_id],
        )
    elif kind == "refund.unknown":
        notify_staff(
            "staff.refund_matching",
            facts["refund"],
            "finance",
            occurrence_ref=occurrence("staff.refund_matching", resource),
            facts=money_facts(facts, "amount_minor"),
            exclude=[customer_id],
        )
    elif kind == "settlement.disputed":
        notify_staff(
            "staff.claim_disputed",
            resource,
            "finance",
            occurrence_ref=occurrence("staff.claim_disputed", event.occurrence_ref),
            facts=money_facts(facts, "amount_minor", "names", "slug"),
            exclude=[customer_id],
        )
    elif kind == "booking.confirmed" or kind in BOOKING_CHANGED:
        follow_booking(event, customer_id)


def follow_booking(event, customer_id):
    booking = Booking.objects.select_related("current_revision").get(pk=event.resource_ref)
    kind = "staff.booking_confirmed"
    reference = None
    facts = booking_times(booking)
    if event.kind != "booking.confirmed":
        kind = "staff.booking_changed"
        reference = occurrence(kind, event.occurrence_ref)
        facts["change"] = event.kind
    notify_staff(
        kind,
        booking.pk,
        "operations",
        occurrence_ref=reference,
        facts=facts,
        exclude=[customer_id],
    )


def notify_late(allocation):
    """One notice covers every unit of the booking that was due at the same time."""
    booking = allocation.demand.booking
    due = allocation.due_at.isoformat()
    notify_staff(
        "staff.booking_late",
        booking.pk,
        "operations",
        occurrence_ref=occurrence("staff.booking_late", booking.pk, due),
        facts={**booking_times(booking), "due_at": due},
        exclude=[booking.customer_id],
    )


def notify_inspection_overdue(allocation, inspect_by):
    booking = allocation.demand.booking
    due = inspect_by.isoformat()
    notify_staff(
        "staff.inspection_overdue",
        booking.pk,
        "operations",
        occurrence_ref=occurrence("staff.inspection_overdue", booking.pk, due),
        facts={**booking_times(booking), "inspect_by": due},
        exclude=[booking.customer_id],
    )


def notify_claim_due(case, revision):
    from .facts import claim_facts

    facts = claim_facts(revision)
    notify_staff(
        "staff.claim_due",
        case.pk,
        "finance",
        occurrence_ref=occurrence("staff.claim_due", revision.pk),
        facts=money_facts(facts, "total_minor", "names", "slug"),
        exclude=[case.booking.customer_id],
    )


def question_round(conversation):
    """What must change before the same person is told again about the conversation.

    One question makes one notice. An answer, a closing or reopening, and a new
    assignment each start another.
    """
    answered = (
        conversation.messages.filter(from_staff=True, internal=False)
        .order_by("-seq")
        .values_list("seq", flat=True)
        .first()
    )
    return conversation.pk, answered or 0, conversation.reviewed_at, conversation.visibility_version


def notify_customer_waits(conversation):
    """The assigned agent answers. Without one, whoever assigns conversations acts."""
    from apps.accounts.access import has_grant

    agent = conversation.assigned_to
    if agent and has_grant(agent, "support"):
        kind, grant, recipients = "staff.support_message", "support", [agent.pk]
    else:
        kind, grant, recipients = "staff.support_new", "support.assign", None
    notify_staff(
        kind,
        conversation.pk,
        grant,
        occurrence_ref=occurrence(kind, *question_round(conversation)),
        recipients=recipients,
        exclude=[conversation.owner_id],
    )


def track_threats(bookings, now):
    """Open a spell for each newly threatened booking, and end the spells that passed.

    A booking that could not be checked in time keeps the state it had. Otherwise a
    slow minute and a fast one in turn would repeat the alert.
    """
    with transaction.atomic():
        BookingThreat.objects.filter(ended_at__isnull=True).exclude(
            booking__in=[booking.pk for booking in bookings]
        ).update(ended_at=now)
        for booking in bookings:
            if (
                booking.unproved
                and BookingThreat.objects.filter(booking=booking).exists()
            ):
                continue
            BookingThreat.objects.get_or_create(
                booking=booking, ended_at=None, defaults={"started_at": now}
            )
    return dict(
        BookingThreat.objects.filter(
            ended_at__isnull=True, booking__in=[booking.pk for booking in bookings]
        ).values_list("booking_id", "pk")
    )


def scan_threatened_bookings():
    """Announce each booking that may not get its equipment.

    The first notice joins the digest. A booking still threatened a day before
    pickup gets an urgent one of its own. A repaired booking that breaks again
    starts over.
    """
    from apps.rentals.threats import threatened_now

    now = timezone.now()
    bookings = {booking.pk: booking for booking in threatened_now(now)}
    threats = track_threats(list(bookings.values()), now)
    for booking_id, threat in threats.items():
        booking = bookings[booking_id]
        urgent = booking.current_revision.pickup_at <= now + URGENT_WINDOW
        kind = "staff.booking_at_risk_urgent" if urgent else "staff.booking_at_risk"
        notify_staff(
            kind,
            booking.pk,
            "operations",
            occurrence_ref=occurrence(kind, threat, booking.current_revision_id),
            facts=booking_times(booking),
            exclude=[booking.customer_id],
        )


def failed_deliveries():
    # A failed alert about failed mail would announce itself for ever.
    return Delivery.objects.filter(state=Delivery.State.NEEDS_REVIEW).exclude(
        notification__event__kind="staff.mail_review"
    )


@transaction.atomic
def scan_failed_mail():
    """One notice for all mail that stopped since the last one, at most every half hour."""
    now = timezone.now()
    if Event.objects.filter(
        kind="staff.mail_review", created_at__gt=now - REVIEW_GAP
    ).exists():
        return
    waiting = list(
        failed_deliveries()
        .filter(review_alerted_at__isnull=True)
        .select_for_update(skip_locked=True, of=("self",))
        .order_by("pk")
    )
    if not waiting:
        return
    reference = occurrence("staff.mail_review", waiting[0].pk, now.isoformat())
    if notify_staff(
        "staff.mail_review",
        reference,
        "notifications.review",
        occurrence_ref=reference,
        facts={"count": len(waiting)},
    ):
        Delivery.objects.filter(pk__in=[row.pk for row in waiting]).update(review_alerted_at=now)


def notify_invitation_failed(invitation):
    notify_staff(
        "staff.invitation_failed",
        invitation.public_id,
        "team.manage",
        facts={"email": invitation.email},
    )


def notify_grants_changed(user_id, before, after):
    """The employee learns what they may do now. It needs no grant to read."""
    if before != after:
        notify_staff(
            "staff.grants_changed",
            uuid4(),
            "",
            facts={"added": sorted(after - before), "removed": sorted(before - after)},
            recipients=[user_id],
        )


def send_operations_summary():
    """Tomorrow's pickups and today's problems, once a day after opening time."""
    from apps.rentals.calendar import RentalCalendar

    state = OperatingState.objects.select_related("active_version").filter(pk=1).first()
    version = state.active_version if state else None
    if version is None or not version.configuration.get("calendar"):
        return False
    calendar = RentalCalendar.from_configuration(version.configuration)
    now = timezone.now()
    local = now.astimezone(calendar.zone)
    reference = occurrence("staff.daily_operations", local.date())
    if local.hour < SUMMARY_HOUR or Event.objects.filter(occurrence_ref=reference).exists():
        return False
    facts = summary_facts(now, local.date() + timedelta(days=1), calendar)
    # An empty morning sends nothing.
    if not any(facts[section]["count"] for section in ("pickups", "returns", "late", "at_risk")):
        return False
    return notify_staff(
        "staff.daily_operations", reference, "operations", occurrence_ref=reference, facts=facts
    )


def summary_facts(now, tomorrow, calendar):
    from datetime import time

    from apps.rentals.threats import threatened_now

    start = calendar.instant(tomorrow, time())
    end = calendar.instant(tomorrow + timedelta(days=1), time())
    bookings = Booking.objects.select_related("current_revision").order_by(
        "current_revision__pickup_at", "pk"
    )
    out = bookings.filter(state__in=["handed_over", "partial_return"])
    return {
        "date": tomorrow.isoformat(),
        "zone": calendar.zone.key,
        "pickups": summary_section(
            bookings.filter(
                state__in=["confirmed", "preparing"],
                current_revision__pickup_at__gte=start,
                current_revision__pickup_at__lt=end,
            ),
            "pickup_at",
        ),
        "returns": summary_section(
            out.filter(current_revision__due_at__gte=start, current_revision__due_at__lt=end),
            "due_at",
        ),
        "late": summary_section(out.filter(current_revision__due_at__lt=now), "due_at"),
        "at_risk": summary_section(threatened_now(now), "pickup_at"),
    }


def summary_section(bookings, moment):
    rows = [
        {
            "booking": str(booking.pk),
            "booking_number": booking.number,
            "time": getattr(booking.current_revision, moment).isoformat(),
        }
        for booking in bookings
    ]
    return {"count": len(rows), "rows": rows[:SUMMARY_ROWS]}
