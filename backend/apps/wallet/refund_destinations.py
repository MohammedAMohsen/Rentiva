import re

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.rentals.booking import BookingConflict

from .models import (
    FundingPayee,
    FundingSource,
    RefundDestination,
    RefundPart,
    RefundRequest,
    Wallet,
)
from .services import _validate_reference


def require_isolated_refunds():
    if not settings.ISOLATED_REFUNDS:
        raise BookingConflict(
            "refund_channel_unavailable", "The isolated manual refund channel is disabled."
        )


def masked_account(value):
    return "••••" + value[-4:]


def validate_destination_values(payer_reference, account, verification_reference, reason):
    for field, value in (
        ("payer_reference", payer_reference),
        ("account", account),
        ("verification_reference", verification_reference),
    ):
        _validate_reference(value, field)
    # Synthetic channel identifiers cannot be a live bank account or an email address.
    if not re.fullmatch(r"test-[A-Za-z0-9._/-]+", account):
        raise ValidationError({"account": "Use a synthetic test- account identifier."})
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": "Record the verification reason."})


@transaction.atomic
def verify_refund_destination(
    actor,
    source_id,
    *,
    transfer_reference,
    payer_reference,
    account,
    verification_reference,
    reason,
    expected_version,
    available=True,
):
    require_isolated_refunds()
    validate_destination_values(payer_reference, account, verification_reference, reason)
    if type(available) is not bool:
        raise ValidationError({"available": "Use a boolean availability status."})
    owner_id = get_object_or_404(FundingSource, pk=source_id).wallet.owner_id
    lock_access(actor, "finance", owners=[owner_id])
    wallet = Wallet.objects.select_for_update().get(owner_id=owner_id)
    source = get_object_or_404(
        FundingSource.objects.select_for_update().select_related("transfer"),
        pk=source_id,
        wallet=wallet,
    )
    if (
        wallet.currency != "USD"
        or wallet.exponent != 2
        or source.transfer.canonical_reference != transfer_reference
    ):
        raise ValidationError(
            {"transfer_reference": "Match the trusted original synthetic transfer."}
        )
    payee = FundingPayee.objects.filter(source=source).first()
    current = RefundDestination.objects.filter(payee=payee).first() if payee else None
    if current and (
        current.account,
        current.verification_reference,
        current.reason,
        current.payee.payer_reference,
        current.available,
    ) == (account, verification_reference, reason, payer_reference, available):
        return current
    if expected_version != (current.version if current else 0):
        raise BookingConflict(
            "refund_destination_changed", "Review the current destination version."
        )
    if payee and payee.payer_reference != payer_reference:
        raise ValidationError(
            {"payer_reference": "A replacement must belong to the same original payee."}
        )
    if payee is None:
        payee = FundingPayee.objects.create(
            source=source,
            payer_reference=payer_reference,
            original_account=account,
            verification_reference=verification_reference,
            actor=actor,
        )
    destination = RefundDestination.objects.create(
        payee=payee,
        version=expected_version + 1,
        available=available,
        account=account,
        verification_reference=verification_reference,
        reason=reason,
        actor=actor,
    )
    # The existing consent covers the same account when only its evidence changes.
    parts = RefundPart.objects.filter(source=source, state__in=["requested", "needs_consent"])
    refund_ids = list(parts.values_list("refund_id", flat=True))
    if destination.available:
        same_account = RefundDestination.objects.filter(payee=payee, account=account).values("pk")
        parts.filter(destination_id__in=same_account).update(state="requested")
        parts.exclude(destination_id__in=same_account).update(state="needs_consent")
    else:
        parts.update(state="needs_consent")
    from .refund_destination_reviews import complete_wallet_authorizations
    from .refunds import refresh_refund_state

    for refund in RefundRequest.objects.filter(pk__in=refund_ids):
        refresh_refund_state(refund)
    AuditEvent.objects.create(
        actor=actor,
        action="refund.destination_verified",
        object_ref=str(destination.pk),
        changes={"source_id": source.pk, "version": destination.version},
    )
    complete_wallet_authorizations(wallet)
    return destination
