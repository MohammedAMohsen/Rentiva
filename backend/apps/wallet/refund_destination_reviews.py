"""Track destination verification and honor a customer's exact refund authorization."""

from uuid import uuid5

from django.db import transaction
from django.db.models import BigIntegerField, Case, F, OuterRef, Q, Subquery, Sum, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.notifications.services import record_result
from apps.rentals.booking import BookingConflict

from .ledger import validate_positive_minor
from .models import (
    FundingSource,
    RefundDestination,
    RefundDestinationReview,
    RefundPreview,
    RefundRequest,
)
from .refund_destinations import require_refunds_open
from .refunds import (
    genuine_sources,
    latest_destinations,
    lock_refund_wallet,
    preview_part,
    require_refundable,
    reserve_refund,
)


def review_sources(*, available_only=True):
    latest_destination = RefundDestination.objects.filter(
        payee__source_id=OuterRef("pk")
    ).order_by("-version")
    queryset = genuine_sources(FundingSource.objects.all())
    if available_only:
        queryset = queryset.filter(available_minor__gt=0)
    return queryset.annotate(
        current_destination_id=Subquery(latest_destination.values("pk")[:1]),
        destination_available=Subquery(latest_destination.values("available")[:1]),
    )


def _wallet_total(sources):
    return Coalesce(
        Subquery(
            sources.filter(wallet_id=OuterRef("wallet_id"))
            .order_by()
            .values("wallet_id")
            .annotate(total=Sum("available_minor"))
            .values("total")
        ),
        Value(0),
        output_field=BigIntegerField(),
    )


def review_rows():
    return RefundDestinationReview.objects.select_related("wallet").annotate(
        refundable_minor=_wallet_total(genuine_sources(FundingSource.objects.all())),
        verified_minor=_wallet_total(review_sources().filter(destination_available=True)),
    ).annotate(
        state=Case(
            When(refund__isnull=False, then=Value("refund_requested")),
            When(~Q(change_reason=""), then=F("change_reason")),
            When(refundable_minor__lt=F("amount_minor"), then=Value("balance_changed")),
            When(authorization__isnull=False, then=Value("needs_review")),
            When(verified_minor__gte=F("amount_minor"), then=Value("ready")),
            default=Value("needs_review"),
        )
    )


def sources_to_review(review):
    if review.state != "needs_review":
        return []
    if review.authorization_id:
        return list(
            review_sources(available_only=False).filter(
                wallet=review.wallet,
                pk__in=[row["source_id"] for row in review.authorization.parts],
            ).filter(Q(destination_available=False) | Q(destination_available__isnull=True))
            .select_related("transfer__topup")
            .order_by("available_since", "pk")
        )
    remaining = review.amount_minor - review.verified_minor
    sources = []
    candidates = (
        review_sources().filter(wallet=review.wallet)
        .filter(Q(destination_available=False) | Q(destination_available__isnull=True))
        .select_related("transfer__topup")
        .order_by("available_since", "pk")
    )
    for source in candidates:
        sources.append(source)
        remaining -= source.available_minor
        if remaining <= 0:
            break
    return sources


@transaction.atomic
def request_destination_review(owner, amount_minor):
    require_refunds_open()
    lock_access(owner)
    validate_positive_minor(amount_minor)
    wallet = lock_refund_wallet(owner)
    existing = review_rows().filter(wallet=wallet, amount_minor=amount_minor, refund__isnull=True)
    review = existing.first()
    if review:
        return review, False
    require_refundable(wallet, amount_minor)
    verified = review_sources().filter(wallet=wallet, destination_available=True).aggregate(
        total=Sum("available_minor", default=0)
    )["total"]
    if verified >= amount_minor:
        raise BookingConflict("refund_review_ready", "Review the now available refund preview.")
    review = RefundDestinationReview.objects.create(wallet=wallet, amount_minor=amount_minor)
    notify_review_waiting(review)
    AuditEvent.objects.create(
        actor=owner, action="refund.destination_review_requested", object_ref=str(review.pk)
    )
    return review_rows().get(pk=review.pk), True


@transaction.atomic
def authorize_destination_review(owner, preview_id):
    require_refunds_open()
    lock_access(owner)
    wallet = lock_refund_wallet(owner)
    snapshot = get_object_or_404(RefundPreview, pk=preview_id, wallet=wallet, refund__isnull=True)
    if not any(row.get("requires_verification") for row in snapshot.parts):
        raise BookingConflict("refund_preview_changed", "Review the current refund plan.")
    prior = review_rows().filter(authorization=snapshot).first()
    if prior is not None:
        return prior, False
    if snapshot.consumed_at or snapshot.expires_at <= timezone.now():
        raise BookingConflict("refund_preview_changed", "Review a fresh refund plan.")
    same_amount = review_rows().filter(wallet=wallet, amount_minor=snapshot.amount_minor)
    accepted_since_preview = same_amount.filter(
        authorization__consumed_at__gte=snapshot.created_at, change_reason="",
    ).first()
    if accepted_since_preview:
        return accepted_since_preview, False
    if RefundRequest.objects.filter(
        wallet=wallet, amount_minor=snapshot.amount_minor, created_at__gte=snapshot.created_at,
    ).exists():
        raise BookingConflict(
            "refund_already_requested", "A refund for this amount already exists.",
        )
    existing = same_amount.filter(refund__isnull=True).first()
    if existing and existing.authorization_id and not existing.change_reason:
        raise BookingConflict("refund_authorization_pending", "This amount is already authorized.")
    review = existing or RefundDestinationReview(
        wallet=wallet, amount_minor=snapshot.amount_minor,
    )
    review.authorization = snapshot
    review.change_reason = ""
    review.save()
    snapshot.consumed_at = timezone.now()
    snapshot.save(update_fields=["consumed_at"])
    AuditEvent.objects.create(
        actor=owner, action="refund.authorized", object_ref=str(review.pk),
        changes={"preview_id": str(snapshot.pk)},
    )
    finish_authorization(wallet, owner, review)
    current = review_rows().get(pk=review.pk)
    if existing is None and current.state == "needs_review":
        notify_review_waiting(current)
    return current, existing is None


def finish_authorization(wallet, owner, review):
    """Check the customer's exact plan while holding the wallet lock."""
    snapshot = review.authorization
    source_ids = [row["source_id"] for row in snapshot.parts]
    sources = {
        source.pk: source for source in
        genuine_sources(wallet.sources)
        .select_for_update(of=("self",))
        .filter(pk__in=source_ids)
        .order_by("pk")
    }
    plan = []
    if wallet.available_minor < snapshot.amount_minor or any(
        row["source_id"] not in sources
        or sources[row["source_id"]].available_minor < int(row["amount_minor"])
        for row in snapshot.parts
    ):
        review.change_reason = RefundDestinationReview.Change.BALANCE
    else:
        latest = latest_destinations(source_ids)
        known = RefundDestination.objects.in_bulk(
            [row["destination_id"] for row in snapshot.parts if row["destination_id"]]
        )
        for row in snapshot.parts:
            destination = latest.get(row["source_id"])
            if not destination or not destination.available:
                continue
            original = known.get(row["destination_id"])
            account = original.account if original else destination.payee.original_account
            if account != destination.account:
                review.change_reason = RefundDestinationReview.Change.DESTINATION
                break
            plan.append(preview_part(row["source_id"], row["amount_minor"], destination))
    if review.change_reason:
        review.save(update_fields=["change_reason"])
        tell_customer_plan_changed(review)
    elif len(plan) == len(snapshot.parts):
        preview = RefundPreview.objects.create(
            wallet=wallet, amount_minor=snapshot.amount_minor, parts=plan,
            expires_at=timezone.now(),
        )
        review.refund = reserve_refund(wallet, owner, preview)
        review.save(update_fields=["refund"])


def close_corrected_authorizations(topup):
    """Ask for new consent when a correction removed money the customer agreed to use."""
    source_id = FundingSource.objects.values_list("pk", flat=True).get(transfer__topup=topup)
    for review in RefundDestinationReview.objects.filter(
        wallet=topup.wallet, refund__isnull=True, authorization__isnull=False, change_reason="",
    ).select_related("authorization"):
        if any(row["source_id"] == source_id for row in review.authorization.parts):
            review.change_reason = RefundDestinationReview.Change.BALANCE
            review.save(update_fields=["change_reason"])
            tell_customer_plan_changed(review)


def tell_customer_plan_changed(review):
    """The approved plan stopped. Without this the customer would keep waiting for the money."""
    record_result(
        "refund.plan_changed",
        review.pk,
        review.wallet.owner_id,
        occurrence_ref=uuid5(review.pk, f"plan-changed:{review.authorization_id}"),
    )


def notify_review_waiting(review):
    from apps.notifications.staff import notify_staff

    wallet = review.wallet
    notify_staff(
        "staff.refund_review_waiting",
        review.pk,
        "finance",
        facts={
            "currency": wallet.currency,
            "exponent": wallet.exponent,
            "amount_minor": review.amount_minor,
        },
        exclude=[wallet.owner_id],
    )


def complete_wallet_authorizations(wallet):
    owner = wallet.owner
    if not owner.is_active or owner.is_banned or owner.closed_at:
        return
    for review in RefundDestinationReview.objects.filter(
        wallet=wallet, refund__isnull=True, authorization__isnull=False, change_reason="",
    ).select_related("authorization").order_by("authorization__consumed_at", "pk"):
        finish_authorization(wallet, owner, review)
