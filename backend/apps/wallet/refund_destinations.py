import re
from uuid import uuid5

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access, refuse_own_account
from apps.accounts.models import AuditEvent
from apps.notifications.services import record_result
from apps.rentals.booking import BookingConflict

from .models import (
    FundingPayee,
    FundingSource,
    RefundDestination,
    RefundPart,
    RefundRequest,
    Wallet,
)
from .references import same_reference
from .services import _validate_reference


def require_refunds_open():
    if not settings.DEMO_MODE:
        raise BookingConflict(
            "refund_channel_unavailable", "The isolated manual refund channel is disabled."
        )


def masked_account(value):
    return "••••" + value[-4:]


def validate_destination_values(
    payer_reference, account, verification_reference, reason, available
):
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
    if type(available) is not bool:
        raise ValidationError({"available": "Use a boolean availability status."})


def _lock_source(actor, source_id, transfer_reference):
    owner_id = get_object_or_404(FundingSource, pk=source_id).wallet.owner_id
    lock_access(actor, "finance", owners=[owner_id])
    refuse_own_account(actor, owner_id)
    wallet = Wallet.objects.select_for_update().get(owner_id=owner_id)
    source = get_object_or_404(
        FundingSource.objects.select_for_update().select_related("transfer"),
        pk=source_id,
        wallet=wallet,
    )
    if (
        wallet.currency != "USD"
        or wallet.exponent != 2
        or not same_reference(source.transfer.canonical_reference, transfer_reference)
    ):
        raise ValidationError(
            {"transfer_reference": "Match the trusted original synthetic transfer."}
        )
    return wallet, source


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
    require_refunds_open()
    validate_destination_values(
        payer_reference, account, verification_reference, reason, available
    )
    wallet, source = _lock_source(actor, source_id, transfer_reference)
    payee = FundingPayee.objects.filter(source=source).first()
    current = RefundDestination.objects.filter(payee=payee).first() if payee else None
    details = {
        "account": account,
        "verification_reference": verification_reference,
        "reason": reason,
        "available": available,
    }
    if (
        current
        and payee.payer_reference == payer_reference
        and all(getattr(current, field) == value for field, value in details.items())
    ):
        return current
    if expected_version != (current.version if current else 0):
        raise BookingConflict(
            "refund_destination_changed", "Review the current destination version."
        )
    if payee is None:
        payee = FundingPayee.objects.create(
            source=source,
            payer_reference=payer_reference,
            original_account=account,
            verification_reference=verification_reference,
            actor=actor,
        )
    elif payee.payer_reference != payer_reference:
        raise ValidationError(
            {"payer_reference": "A replacement must belong to the same original payee."}
        )
    destination = RefundDestination.objects.create(
        payee=payee,
        version=expected_version + 1,
        actor=actor,
        **details,
    )
    _refresh_consents(source, destination)
    AuditEvent.objects.create(
        actor=actor,
        action="refund.destination_verified",
        object_ref=str(destination.pk),
        changes={"source_id": source.pk, "version": destination.version},
    )
    from .refund_destination_reviews import complete_wallet_authorizations

    complete_wallet_authorizations(wallet)
    return destination


def _refresh_consents(source, destination):
    """Ask the customer again only when an unsent part would go to another account."""
    from .refunds import refresh_refund_state

    parts = RefundPart.objects.filter(source=source, state__in=["requested", "needs_consent"])
    agreed = set(parts.filter(state="requested").values_list("pk", flat=True))
    refund_ids = list(parts.values_list("refund_id", flat=True))
    if destination.available:
        # The existing consent covers the same account when only its evidence changes.
        same_account = RefundDestination.objects.filter(
            payee=destination.payee, account=destination.account
        ).values("pk")
        parts.filter(destination_id__in=same_account).update(state="requested")
        parts.exclude(destination_id__in=same_account).update(state="needs_consent")
    else:
        parts.update(state="needs_consent")
    # The refund waits for the customer now, so the customer has to know.
    stopped = set(
        RefundPart.objects.filter(pk__in=agreed, state="needs_consent").values_list(
            "refund_id", flat=True
        )
    )
    for refund in RefundRequest.objects.filter(pk__in=refund_ids).select_related("wallet"):
        refresh_refund_state(refund)
        if refund.pk in stopped:
            record_result(
                "refund.needs_consent",
                refund.pk,
                refund.wallet.owner_id,
                occurrence_ref=uuid5(refund.pk, f"needs-consent:{destination.pk}"),
            )
