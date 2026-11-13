import json
import re
from datetime import timedelta
from hashlib import sha256

from django.db import transaction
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
    RefundOperation,
    RefundPreview,
    RefundRequest,
    Wallet,
)
from .refund_destinations import masked_account, require_isolated_refunds
from .refund_money import reserve_part

TERMINAL_STATES = ("complete", "rejected")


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


def available_plan(wallet, amount):
    sources = list(wallet.sources.select_for_update().filter(available_minor__gt=0).order_by("id"))
    destinations = {
        row.payee.source_id: row
        for row in RefundDestination.objects.filter(payee__source__in=sources)
        .select_related("payee")
        .order_by("payee_id", "-version")
        .distinct("payee_id")
    }
    parts = []
    remaining = amount
    for source in sorted(sources, key=lambda row: (row.available_since, row.pk)):
        destination = destinations.get(source.pk)
        if destination is None or not destination.available:
            continue
        portion = min(remaining, source.available_minor)
        parts.append(
            {
                "source_id": source.pk,
                "part_id": None,
                "amount_minor": str(portion),
                "destination_id": str(destination.pk),
                "version": destination.version,
                "masked_destination": masked_account(destination.account),
            }
        )
        remaining -= portion
        if not remaining:
            break
    return parts, remaining


def consent_plan(refund):
    parts = list(
        refund.parts.filter(state__in=["requested", "needs_consent"]).select_related("source")
    )
    destinations = {
        row.payee.source_id: row
        for row in RefundDestination.objects.filter(
            payee__source_id__in=[part.source_id for part in parts]
        )
        .select_related("payee")
        .order_by("payee_id", "-version")
        .distinct("payee_id")
    }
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
    require_isolated_refunds()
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
        if wallet.available_minor < amount_minor:
            raise BookingConflict(
                "insufficient_funds", "The available balance cannot cover this refund."
            )
        parts, remaining = available_plan(wallet, amount_minor)
        if remaining:
            return {
                "state": "needs_review",
                "currency": wallet.currency,
                "exponent": wallet.exponent,
                "amount_minor": str(amount_minor),
                "unverified_minor": str(remaining),
                "parts": parts,
                "preview_id": None,
                "expires_at": None,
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


@transaction.atomic
def request_refund(owner, key, preview_id):
    require_isolated_refunds()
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
    refund = RefundRequest.objects.create(
        wallet=wallet, preview=preview, amount_minor=preview.amount_minor
    )
    for row in preview.parts:
        source = FundingSource.objects.get(pk=row["source_id"], wallet=wallet)
        destination = RefundDestination.objects.get(pk=row["destination_id"], payee__source=source)
        reserve_part(wallet, owner, refund, source, destination, preview, int(row["amount_minor"]))
    preview.consumed_at = timezone.now()
    preview.save(update_fields=["consumed_at"])
    operation.refund = refund
    operation.save(update_fields=["refund"])
    record_result("refund.requested", refund.pk, owner.pk)
    return refund, True


@transaction.atomic
def consent_refund(owner, key, refund_id, preview_id):
    require_isolated_refunds()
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
    return refund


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
