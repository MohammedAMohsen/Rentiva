import json
import re
from datetime import timedelta
from hashlib import sha256

from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.notifications.services import record_result
from apps.rentals.booking import BOOKING_KEY_PATTERN, BookingConflict

from .ledger import validate_positive_minor
from .models import (
    FundingSource,
    RefundDestination,
    RefundDestinationReview,
    RefundOperation,
    RefundPreview,
    RefundRequest,
    TopUpRequest,
    Wallet,
)
from .refund_destinations import masked_account, require_refunds_open
from .refund_money import reserve_part

TERMINAL_STATES = ("complete", "rejected")


def genuine_sources(sources):
    """Leave out top-ups that were corrected: their transfer did not prove real money."""
    return sources.exclude(transfer__topup__state=TopUpRequest.State.CORRECTED)


def require_refundable(wallet, amount):
    if wallet.available_minor < amount:
        raise BookingConflict(
            "insufficient_funds", "The available balance cannot cover this refund."
        )
    refundable = genuine_sources(wallet.sources).aggregate(
        total=Sum("available_minor", default=0)
    )["total"]
    if refundable < amount:
        raise BookingConflict(
            "refund_source_corrected",
            "Part of the balance came from a corrected top-up and cannot be sent out.",
            refundable_minor=str(refundable),
        )


def refund_attempt(actor, action, key, values, *, finance=False, owners=()):
    if not isinstance(key, str) or not re.fullmatch(BOOKING_KEY_PATTERN, key):
        raise ValidationError(
            {"Idempotency-Key": "Use 1–128 letters, digits, underscores or hyphens."}
        )
    digest = sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()
    operation, _ = RefundOperation.objects.get_or_create(
        actor=actor, action=action, key=key, defaults={"digest": digest}
    )
    operation = RefundOperation.objects.select_for_update().get(pk=operation.pk)
    lock_access(actor, "finance" if finance else None, owners=owners)
    if operation.digest != digest:
        raise BookingConflict("idempotency_conflict", "This key belongs to different inputs.")
    return operation


def lock_refund_wallet(owner):
    wallet = get_object_or_404(Wallet.objects.select_for_update(), owner=owner)
    if (wallet.currency, wallet.exponent) != ("USD", 2):
        raise BookingConflict("refund_channel_unavailable", "This currency needs finance review.")
    return wallet


def latest_destinations(source_ids):
    return {
        row.payee.source_id: row
        for row in RefundDestination.objects.filter(payee__source_id__in=source_ids)
        .select_related("payee")
        .order_by("payee_id", "-version")
        .distinct("payee_id")
    }


def preview_part(source_id, amount, destination):
    return {
        "source_id": source_id,
        "part_id": None,
        "amount_minor": str(amount),
        "destination_id": str(destination.pk) if destination else None,
        "version": destination.version if destination else None,
        "masked_destination": masked_account(destination.account) if destination else "",
    }


def available_plan(wallet, amount, *, include_unverified=False):
    # The wallet lock already keeps a correction from changing the top-up state.
    sources = list(
        genuine_sources(wallet.sources)
        .select_for_update(of=("self",))
        .filter(available_minor__gt=0)
        .order_by("pk")
    )
    destinations = latest_destinations([row.pk for row in sources])
    sources.sort(key=lambda row: (row.available_since, row.pk))
    parts = []
    pending = []
    remaining = amount
    for source in sources:
        destination = destinations.get(source.pk)
        if destination is None or not destination.available:
            if include_unverified:
                pending.append((source, destination))
            continue
        portion = min(remaining, source.available_minor)
        parts.append(preview_part(source.pk, portion, destination))
        remaining -= portion
        if not remaining:
            break
    for source, destination in pending:
        if not remaining:
            break
        portion = min(remaining, source.available_minor)
        row = preview_part(source.pk, portion, destination)
        row["requires_verification"] = True
        parts.append(row)
        remaining -= portion
    return parts, remaining


def consent_plan(refund):
    parts = list(
        refund.parts.filter(state__in=["requested", "needs_consent"]).select_related("source")
    )
    destinations = latest_destinations([part.source_id for part in parts])
    if any(not destinations[part.source_id].available for part in parts):
        raise BookingConflict(
            "refund_destination_unavailable",
            "Finance must verify an available destination for the original payee.",
        )
    return [
        {
            "part_id": str(part.pk),
            "source_id": part.source_id,
            "amount_minor": str(part.amount_minor),
            "destination_id": str(destinations[part.source_id].pk),
            "version": destinations[part.source_id].version,
            "masked_destination": masked_account(destinations[part.source_id].account),
        }
        for part in parts
    ]


@transaction.atomic
def preview_refund(owner, amount_minor=None, *, refund_id=None):
    require_refunds_open()
    lock_access(owner)
    wallet = lock_refund_wallet(owner)
    refund = None
    if refund_id:
        refund = get_object_or_404(RefundRequest, pk=refund_id, wallet=wallet)
        parts = consent_plan(refund)
        amount_minor = sum(int(row["amount_minor"]) for row in parts)
        if not amount_minor:
            raise BookingConflict("refund_state_conflict", "There are no unsent parts to review.")
    else:
        validate_positive_minor(amount_minor)
        require_refundable(wallet, amount_minor)
        parts, remaining = available_plan(wallet, amount_minor, include_unverified=True)
        pending = [row for row in parts if row.get("requires_verification")]
        if remaining:
            raise BookingConflict(
                "insufficient_funds", "The funding sources cannot cover this refund.",
            )
        if pending:
            authorization = RefundPreview.objects.create(
                wallet=wallet, amount_minor=amount_minor, parts=parts,
                expires_at=timezone.now() + timedelta(minutes=15),
            )
            return {
                "state": "needs_review",
                "currency": wallet.currency,
                "exponent": wallet.exponent,
                "amount_minor": str(amount_minor),
                "unverified_minor": str(sum(int(row["amount_minor"]) for row in pending)),
                "parts": [row for row in parts if not row.get("requires_verification")],
                "preview_id": None,
                "expires_at": None,
                "authorization_preview_id": authorization.pk,
                "authorization_expires_at": authorization.expires_at,
            }
    preview = RefundPreview.objects.create(
        wallet=wallet,
        refund=refund,
        amount_minor=amount_minor,
        parts=parts,
        expires_at=timezone.now() + timedelta(minutes=15),
    )
    return {
        "state": "ready",
        "preview_id": preview.pk,
        "amount_minor": str(amount_minor),
        "unverified_minor": "0",
        "currency": wallet.currency,
        "exponent": wallet.exponent,
        "parts": parts,
        "expires_at": preview.expires_at,
        "authorization_preview_id": None,
        "authorization_expires_at": None,
    }


def current_preview(wallet, preview_id, refund=None):
    preview = get_object_or_404(RefundPreview, pk=preview_id, wallet=wallet, refund=refund)
    if preview.consumed_at or preview.expires_at <= timezone.now():
        raise BookingConflict("refund_preview_changed", "Review a fresh refund preview.")
    if refund:
        plan = consent_plan(refund)
    else:
        plan, remaining = available_plan(wallet, preview.amount_minor)
        if remaining:
            raise BookingConflict("refund_preview_changed", "Review source eligibility again.")
    if plan != preview.parts:
        raise BookingConflict(
            "refund_preview_changed", "Review the current funds and destination versions."
        )
    return preview


def reserve_refund(wallet, owner, preview):
    refund = RefundRequest.objects.create(
        wallet=wallet, preview=preview, amount_minor=preview.amount_minor
    )
    for row in preview.parts:
        source = FundingSource.objects.get(pk=row["source_id"], wallet=wallet)
        destination = RefundDestination.objects.get(pk=row["destination_id"], payee__source=source)
        reserve_part(wallet, owner, refund, source, destination, preview, int(row["amount_minor"]))
    preview.consumed_at = timezone.now()
    preview.save(update_fields=["consumed_at"])
    record_result("refund.requested", refund.pk, owner.pk)
    return refund


@transaction.atomic
def request_refund(owner, key, preview_id):
    require_refunds_open()
    operation = refund_attempt(owner, "request", key, {"preview_id": preview_id})
    if operation.refund_id:
        return operation.refund, False
    wallet = lock_refund_wallet(owner)
    existing = RefundRequest.objects.filter(wallet=wallet, preview_id=preview_id).first()
    if existing:
        operation.refund = existing
        operation.save(update_fields=["refund"])
        return existing, False
    preview = current_preview(wallet, preview_id)
    reviews = RefundDestinationReview.objects.filter(
        wallet=wallet, amount_minor=preview.amount_minor,
    )
    completed = reviews.filter(
        authorization__isnull=False, refund__created_at__gte=preview.created_at,
    ).select_related("refund").first()
    if completed:
        operation.refund = completed.refund
        operation.save(update_fields=["refund"])
        return completed.refund, False
    reviews = reviews.filter(refund__isnull=True)
    if reviews.filter(authorization__isnull=False, change_reason="").exists():
        raise BookingConflict("refund_authorization_pending", "This amount is already authorized.")
    refund = reserve_refund(wallet, owner, preview)
    reviews.update(refund=refund)
    operation.refund = refund
    operation.save(update_fields=["refund"])
    return refund, True


@transaction.atomic
def consent_refund(owner, key, refund_id, preview_id):
    require_refunds_open()
    operation = refund_attempt(
        owner, "consent", key, {"refund_id": refund_id, "preview_id": preview_id}
    )
    if operation.refund_id:
        return operation.refund
    wallet = lock_refund_wallet(owner)
    refund = get_object_or_404(RefundRequest, pk=refund_id, wallet=wallet)
    preview = current_preview(wallet, preview_id, refund)
    for row in preview.parts:
        part = refund.parts.get(pk=row["part_id"], state__in=["requested", "needs_consent"])
        part.destination_id = row["destination_id"]
        part.consent = preview
        part.state = "requested"
        part.save(update_fields=["destination", "consent", "state"])
    preview.consumed_at = timezone.now()
    preview.save(update_fields=["consumed_at"])
    operation.refund = refund
    operation.save(update_fields=["refund"])
    refresh_refund_state(refund)
    AuditEvent.objects.create(
        actor=owner,
        action="refund.consent",
        object_ref=str(refund.pk),
        changes={"preview_id": str(preview.pk)},
    )
    notify_refund_waiting_again(refund, preview)
    return refund


def notify_refund_waiting_again(refund, preview):
    from apps.notifications.staff import notify_staff, occurrence

    notify_staff(
        "staff.refund_waiting",
        refund.pk,
        "finance",
        occurrence_ref=occurrence("staff.refund_waiting", preview.pk),
        facts={
            "currency": refund.wallet.currency,
            "exponent": refund.wallet.exponent,
            "amount_minor": preview.amount_minor,
        },
        exclude=[refund.wallet.owner_id],
    )


def refresh_refund_state(refund):
    states = set(refund.parts.values_list("state", flat=True))
    if states.issubset(TERMINAL_STATES):
        refund.state = next(iter(states)) if len(states) == 1 else "partial"
        refund.closed_at = timezone.now()
    else:
        refund.state = next(
            state
            for state in ("unknown", "processing", "sent", "needs_consent", "requested")
            if state in states
        )
    refund.save(update_fields=["state", "closed_at"])
