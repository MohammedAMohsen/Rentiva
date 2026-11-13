import re
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent
from apps.accounts.operating import (
    CommercialOperationsDisabled,
    isolated_topup_currency,
    lock_operating_state,
)
from apps.files.models import FileObject
from apps.files.services import FileNotReady, open_verified_image, verified_image_response
from apps.notifications.services import record_result

from .ledger import credit_transfer, reverse_transfer, validate_positive_minor
from .models import TopUpCorrection, TopUpRequest, TransferReview, VerifiedTransfer, Wallet

INSTITUTION = "rentiva-test"
RECEIVING_ACCOUNT = "usd-test-account"
REFERENCE_PATTERN = r"\A[A-Za-z0-9][A-Za-z0-9._/-]{0,119}\Z"
PROOF_SALT = "rentiva.transfer-proof"
PROOF_RETENTION = timedelta(days=30)
HEADQUARTERS_ZONE = ZoneInfo("Asia/Gaza")


class TopUpConflict(APIException):
    status_code = 409
    default_code = "topup_conflict"
    default_detail = "The top-up changed or the requested action is not available."


class TransferAlreadyVerified(APIException):
    status_code = 409
    default_code = "transfer_already_verified"
    default_detail = "This transfer has already been verified."


def _validate_reference(reference, field):
    if not isinstance(reference, str) or re.fullmatch(REFERENCE_PATTERN, reference) is None:
        raise ValidationError({field: "Enter a valid synthetic transfer reference."})


def _replay_submission(existing, amount, reference):
    if (existing.requested_minor, existing.submitted_reference) != (amount, reference):
        raise TopUpConflict()
    return existing, False


@transaction.atomic
def submit_topup(owner, evidence_id, requested_minor, submitted_reference):
    lock_access(owner)
    validate_positive_minor(requested_minor)
    _validate_reference(submitted_reference, "submitted_reference")
    try:
        currency = isolated_topup_currency(lock_operating_state())
        if currency is None:
            raise CommercialOperationsDisabled()
    except CommercialOperationsDisabled:
        # Closing the gate can race a committed submission whose response was lost.
        existing = TopUpRequest.objects.filter(
            wallet__owner=owner,
            evidence__owner=owner,
            evidence__purpose=FileObject.Purpose.TRANSFER_PROOF,
            evidence__public_id=evidence_id,
        ).first()
        if existing is None:
            raise
        return _replay_submission(existing, requested_minor, submitted_reference)
    wallet, _ = Wallet.objects.get_or_create(
        owner=owner,
        defaults={"currency": currency["code"], "exponent": currency["exponent"]},
    )
    wallet = Wallet.objects.select_for_update().get(pk=wallet.pk)
    if (wallet.currency, wallet.exponent) != (currency["code"], currency["exponent"]):
        raise CommercialOperationsDisabled()
    proof = (
        FileObject.objects.select_for_update()
        .filter(
            owner=owner,
            purpose=FileObject.Purpose.TRANSFER_PROOF,
            public_id=evidence_id,
        )
        .first()
    )
    if proof is None:
        raise NotFound()
    existing = TopUpRequest.objects.filter(evidence=proof, wallet=wallet).first()
    if existing:
        return _replay_submission(existing, requested_minor, submitted_reference)
    if proof.expires_at <= timezone.now():
        raise NotFound()
    _check_proof(proof)
    proof.preservation_hold = True
    proof.save(update_fields=["preservation_hold", "updated_at"])
    topup = TopUpRequest.objects.create(
        wallet=wallet,
        evidence=proof,
        requested_minor=requested_minor,
        submitted_reference=submitted_reference,
    )
    return topup, True


def _locked_case(actor, identifier):
    owner_id = (
        TopUpRequest.objects.filter(public_id=identifier)
        .values_list("wallet__owner_id", flat=True).first()
    )
    lock_access(actor, "finance", owners=[owner_id] if owner_id else [])
    wallet_id = (
        TopUpRequest.objects.filter(public_id=identifier)
        .values_list("wallet_id", flat=True)
        .first()
    )
    if wallet_id is None:
        raise NotFound()
    wallet = Wallet.objects.select_for_update().get(pk=wallet_id)
    topup = TopUpRequest.objects.select_for_update().get(public_id=identifier, wallet=wallet)
    topup.wallet = wallet
    return topup


def _locked_proof(topup):
    return FileObject.objects.select_for_update().get(
        pk=topup.evidence_id,
        owner_id=topup.wallet.owner_id,
        purpose=FileObject.Purpose.TRANSFER_PROOF,
    )


def _check_proof(proof):
    if proof.state != FileObject.State.READY:
        raise FileNotReady()
    with open_verified_image(proof):
        pass


@transaction.atomic
def match_transfer(
    actor,
    identifier,
    *,
    institution,
    receiving_account,
    currency,
    reference="",
    amount_minor=None,
    transferred_on=None,
    customer_confirmed=False,
    note="",
    previous_review_id=None,
):
    topup = _locked_case(actor, identifier)
    if topup.state not in (
        TopUpRequest.State.SUBMITTED,
        TopUpRequest.State.NEEDS_MATCHING,
        TopUpRequest.State.MATCHED,
    ):
        raise TopUpConflict()
    if reference != "":
        _validate_reference(reference, "reference")
    if amount_minor is not None:
        validate_positive_minor(amount_minor)
    if transferred_on is not None and (
        type(transferred_on) is not date
        or transferred_on > timezone.localdate(timezone=HEADQUARTERS_ZONE)
    ):
        raise ValidationError({"transferred_on": "Use a transfer date no later than today."})
    proof = _locked_proof(topup)
    _check_proof(proof)
    values = {
        "institution": institution,
        "receiving_account": receiving_account,
        "currency": currency,
        "reference": reference,
        "amount_minor": amount_minor,
        "transferred_on": transferred_on,
        "evidence_checksum": proof.checksum,
        "note": note,
        "customer_confirmed": customer_confirmed,
    }
    previous = topup.reviews.first()
    if previous and all(getattr(previous, field) == value for field, value in values.items()):
        return topup
    if previous_review_id != (previous.public_id if previous else None):
        raise TopUpConflict()
    verified_scope = (
        institution == INSTITUTION
        and receiving_account == RECEIVING_ACCOUNT
        and currency == topup.wallet.currency
    )
    identified = bool(verified_scope and reference and amount_minor and transferred_on)
    discrepancy = amount_minor != topup.requested_minor or reference != topup.submitted_reference
    if customer_confirmed and not (
        identified
        and discrepancy
        and note
        and previous
        and all(
            getattr(previous, field) == values[field]
            for field in (
                "institution",
                "receiving_account",
                "currency",
                "reference",
                "amount_minor",
                "transferred_on",
            )
        )
    ):
        raise ValidationError(
            {"customer_confirmed": "Record the discrepancy, then document the customer's reply."}
        )
    matched = identified and (not discrepancy or customer_confirmed)
    TransferReview.objects.create(topup=topup, actor=actor, matched=matched, **values)
    topup.state = TopUpRequest.State.MATCHED if matched else TopUpRequest.State.NEEDS_MATCHING
    topup.save(update_fields=["state"])
    return topup


def _finish_case(topup, actor, proof, state, *, keep_proof=False):
    topup.state = state
    topup.closed_at = timezone.now()
    topup.save(update_fields=["state", "closed_at", "rejection_reason"])
    proof.preservation_hold = keep_proof
    proof.retained_until = topup.closed_at + PROOF_RETENTION
    proof.save(update_fields=["preservation_hold", "retained_until", "updated_at"])
    kind = f"topup.{state}"
    AuditEvent.objects.create(actor=actor, action=kind, object_ref=str(topup.public_id))
    record_result(kind, topup.public_id, topup.wallet.owner_id)


@transaction.atomic
def approve_topup(actor, identifier, review_id):
    topup = _locked_case(actor, identifier)
    if topup.state in (TopUpRequest.State.APPROVED, TopUpRequest.State.CORRECTED):
        if topup.verified_transfer.review.public_id != review_id:
            raise TopUpConflict()
        return topup
    review = topup.reviews.first()
    if (
        topup.state != TopUpRequest.State.MATCHED
        or review is None
        or not review.matched
        or review.public_id != review_id
    ):
        raise TopUpConflict()
    proof = _locked_proof(topup)
    _check_proof(proof)
    if review.evidence_checksum != proof.checksum:
        raise TopUpConflict()
    try:
        transfer = VerifiedTransfer.objects.create(
            topup=topup,
            review=review,
            institution=review.institution,
            receiving_account=review.receiving_account,
            canonical_reference=review.reference,
            amount_minor=review.amount_minor,
        )
    except IntegrityError as error:
        # The global constraint arbitrates between wallets locked by different requests.
        if (
            getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)
            == "verified_transfer_identity"
        ):
            raise TransferAlreadyVerified() from None
        raise
    credit_transfer(topup.wallet, actor, transfer)
    _finish_case(topup, actor, proof, TopUpRequest.State.APPROVED)
    return topup


@transaction.atomic
def reject_topup(actor, identifier, reason):
    topup = _locked_case(actor, identifier)
    if topup.state == TopUpRequest.State.REJECTED and topup.rejection_reason == reason:
        return topup
    if topup.state not in (
        TopUpRequest.State.SUBMITTED,
        TopUpRequest.State.NEEDS_MATCHING,
        TopUpRequest.State.MATCHED,
    ):
        raise TopUpConflict()
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": "Provide a customer-visible rejection reason."})
    topup.rejection_reason = reason
    _finish_case(topup, actor, _locked_proof(topup), TopUpRequest.State.REJECTED)
    return topup


@transaction.atomic
def correct_topup(actor, identifier, reason):
    topup = _locked_case(actor, identifier)
    if topup.state == TopUpRequest.State.CORRECTED and topup.correction.reason == reason:
        return topup
    if topup.state != TopUpRequest.State.APPROVED:
        raise TopUpConflict()
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": "Provide a correction reason."})
    transfer = topup.verified_transfer
    entry, amount = reverse_transfer(topup.wallet, actor, transfer, topup.public_id)
    remainder = transfer.amount_minor - amount
    TopUpCorrection.objects.create(
        topup=topup,
        actor=actor,
        entry=entry,
        reversed_minor=amount,
        remainder_minor=remainder,
        reason=reason,
    )
    proof = _locked_proof(topup)
    _finish_case(topup, actor, proof, TopUpRequest.State.CORRECTED, keep_proof=remainder > 0)
    return topup


def proof_descriptor(topup, actor, *, version):
    if topup.evidence.state != FileObject.State.READY:
        return None
    return {
        "download_url": reverse(
            "topup-proof", kwargs={"version": version, "topup_id": topup.public_id}
        ),
        "download_reference": signing.dumps(
            {"request": str(topup.public_id), "viewer": actor.pk},
            salt=PROOF_SALT,
        ),
        "expires_at": timezone.now() + timedelta(seconds=settings.PRIVATE_DOWNLOAD_SECONDS),
    }


@transaction.atomic
def download_proof(actor, identifier, reference):
    lock_access(actor)
    try:
        payload = signing.loads(
            reference, salt=PROOF_SALT, max_age=settings.PRIVATE_DOWNLOAD_SECONDS
        )
    except signing.BadSignature:
        raise NotFound() from None
    if payload != {"request": str(identifier), "viewer": actor.pk}:
        raise NotFound()
    topup = TopUpRequest.objects.select_related("wallet").filter(public_id=identifier).first()
    if topup is None:
        raise NotFound()
    if actor.pk != topup.wallet.owner_id:
        try:
            lock_access(actor, "finance")
        except PermissionDenied:
            raise NotFound() from None
    proof = _locked_proof(topup)
    if proof.state != FileObject.State.READY:
        raise NotFound()
    response = verified_image_response(proof, filename="transfer-proof.png")
    response["Cache-Control"] = "private, no-store"
    return response
