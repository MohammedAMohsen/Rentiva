"""Is the work behind a staff notice still waiting? A digest never lists finished work."""

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import StaffInvitation
from apps.rentals.models import Allocation, Booking, OperationalIssue
from apps.support.models import Conversation
from apps.wallet.models import (
    Dispute,
    RefundPart,
    SettlementRevision,
    TopUpRequest,
)

from .models import BookingThreat


def topup_waits(event):
    return TopUpRequest.objects.filter(
        public_id=event.resource_ref, state__in=["submitted", "needs_matching", "matched"]
    ).exists()


def refund_waits(event):
    return RefundPart.objects.filter(refund=event.resource_ref, state="requested").exists()


def refund_needs_matching(event):
    return RefundPart.objects.filter(refund=event.resource_ref, state="unknown").exists()


def refund_review_waits(event):
    from apps.wallet.refund_destination_reviews import review_rows

    return review_rows().filter(pk=event.resource_ref, state="needs_review").exists()


def dispute_waits(event):
    return Dispute.objects.filter(
        revision__case=event.resource_ref, resolved_at__isnull=True
    ).exists()


def decision_waits(event):
    return SettlementRevision.objects.filter(
        case=event.resource_ref,
        case__current_revision__review_due=True,
        case__current_revision__decision__isnull=True,
    ).exists()


def equipment_is_late(event):
    return Allocation.objects.filter(
        demand__booking=event.resource_ref,
        active=True,
        handed_over_at__isnull=False,
        due_at__lt=timezone.now(),
    ).exists()


def inspection_waits(event):
    return OperationalIssue.objects.filter(
        booking=event.resource_ref, kind="inspection_overdue", closed_at__isnull=True
    ).exists()


def booking_is_threatened(event):
    # The scan ends a threat within a minute of its repair.
    return BookingThreat.objects.filter(
        booking=event.resource_ref, ended_at__isnull=True
    ).exists()


def booking_is_open(event):
    return Booking.objects.filter(
        pk=event.resource_ref, state__in=["confirmed", "preparing"]
    ).exists()


def conversation_has_no_agent(event):
    return (
        Conversation.objects.filter(pk=event.resource_ref)
        .exclude(state="closed")
        .filter(
            Q(assigned_to__isnull=True)
            | ~Q(assigned_to__staffaccess__grants__contains=["support"])
        )
        .exists()
    )


def customer_waits_for(event, agent_id):
    """After a reassignment the work belongs to the new agent, not to the old one."""
    return Conversation.objects.filter(
        pk=event.resource_ref, state="open", assigned_to=agent_id
    ).exists()


def mail_waits(event):
    from .staff import failed_deliveries

    return failed_deliveries().exists()


def invitation_waits(event):
    return StaffInvitation.objects.filter(
        public_id=event.resource_ref,
        delivery_state="needs_review",
        revoked_at__isnull=True,
        accepted_at__isnull=True,
    ).exists()


CHECKS = {
    "staff.topup_waiting": topup_waits,
    "staff.refund_waiting": refund_waits,
    "staff.refund_matching": refund_needs_matching,
    "staff.refund_review_waiting": refund_review_waits,
    "staff.claim_disputed": dispute_waits,
    "staff.claim_due": decision_waits,
    "staff.booking_late": equipment_is_late,
    "staff.inspection_overdue": inspection_waits,
    "staff.booking_at_risk": booking_is_threatened,
    "staff.booking_confirmed": booking_is_open,
    "staff.support_new": conversation_has_no_agent,
    "staff.mail_review": mail_waits,
    "staff.invitation_failed": invitation_waits,
}


def still_waits(notice):
    """A changed booking has no check: the change itself is the news."""
    event = notice.event
    if event.kind == "staff.support_message":
        return customer_waits_for(event, notice.recipient_id)
    check = CHECKS.get(event.kind)
    return check(event) if check else True
