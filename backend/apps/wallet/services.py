import re
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core import signing
from django.db import IntegrityError, transaction
from django.db.models.functions import Upper
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.accounts.access import lock_access, refuse_own_account
from apps.accounts.models import AuditEvent
from apps.accounts.operating import (
    CommercialOperationsDisabled,
    lock_operating_state,
    topup_currency,
)
from apps.files.models import FileObject
from apps.files.services import FileNotReady, open_verified_image, verified_image_response
from apps.notifications.services import record_result

from .ledger import (
    credit_transfer,
    reverse_transfer,
    reversible_transfer_amount,
    validate_positive_minor,
)
from .models import (
    FundingSource,
    TopUpCorrection,
    TopUpRequest,
    TransferReview,
    VerifiedTransfer,
    Wallet,
)
from .references import clean_reference, same_reference
from .topup_channels import (
    INSTITUTION as INSTITUTION,
)
from .topup_channels import (
    RECEIVING_ACCOUNT as RECEIVING_ACCOUNT,
)
from .topup_channels import USE_CURRENT_CHANNEL, channel_details, submission_channel

REFERENCE_PATTERN = r"\A[A-Za-z0-9][A-Za-z0-9._/-]{0,119}\Z"
PROOF_SALT = "rentiva.transfer-proof"
PROOF_RETENTION = timedelta(days=30)
HEADQUARTERS_ZONE = ZoneInfo("Asia/Gaza")
TRANSFER_IDENTITY = (
    "institution",
    "receiving_account",
    "currency",
    "reference",
    "amount_minor",
    "transferred_on",
)


class TopUpConflict(APIException):
    status_code = 409
    default_code = "topup_conflict"
    default_detail = "The top-up changed or the requested action is not available."


class TransferAlreadyVerified(APIException):
    status_code = 409
    default_code = "transfer_already_verified"
    default_detail = "This transfer has already been verified."

    def __init__(self, transfer=None):
        if transfer is None:
            super().__init__()
            return
        super().__init__(
            {
                "detail": (
                    f"Transfer {transfer.canonical_reference} was already credited to another "
                    "top-up. Spaces, letter case and Arabic digits do not make it a new transfer."
                )
            }
        )
        self.detail["reference"] = transfer.canonical_reference
        self.detail["topup_id"] = str(transfer.topup.public_id)


def _validate_reference(reference, field):
    if not isinstance(reference, str) or re.fullmatch(REFERENCE_PATTERN, reference) is None:
        raise ValidationError({field: "Enter a valid synthetic transfer reference."})


def _credited_transfer(institution, receiving_account, reference):
    return (
        VerifiedTransfer.objects.select_related("topup")
        .annotate(identity=Upper("canonical_reference"))
        .filter(
            institution=institution,
            receiving_account=receiving_account,
            identity=clean_reference(reference).upper(),
        )
        .first()
    )


def _same_values(review, values, fields):
    return all(
        same_reference(review.reference, values[field])
        if field == "reference"
        else getattr(review, field) == values[field]
        for field in fields
    )


def _replay_submission(existing, amount, reference, channel_id):
    if (
        existing.requested_minor != amount
        or not same_reference(existing.submitted_reference, reference)
        or (channel_id is not USE_CURRENT_CHANNEL and existing.channel_id != channel_id)
    ):
        raise TopUpConflict()
    return existing, False


@transaction.atomic
def submit_topup(
    owner, evidence_id, requested_minor, submitted_reference, channel_id=USE_CURRENT_CHANNEL
):
    lock_access(owner)
    validate_positive_minor(requested_minor)
    submitted_reference = clean_reference(submitted_reference)
    _validate_reference(submitted_reference, "submitted_reference")
    try:
        currency = topup_currency(lock_operating_state(require_open=False))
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
        return _replay_submission(existing, requested_minor, submitted_reference, channel_id)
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
        return _replay_submission(existing, requested_minor, submitted_reference, channel_id)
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
        channel=submission_channel(channel_id),
    )
    record_result("topup.submitted", topup.public_id, owner.pk)
    return topup, True


def _locked_case(actor, identifier):
    """Lock the case for a decision. The finance employee must not own it."""
    owner_id = (
        TopUpRequest.objects.filter(public_id=identifier)
        .values_list("wallet__owner_id", flat=True).first()
    )
    lock_access(actor, "finance", owners=[owner_id] if owner_id else [])
    refuse_own_account(actor, owner_id)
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


def _validate_transfer(reference, amount_minor, transferred_on):
    if reference != "":
        _validate_reference(reference, "reference")
    if amount_minor is not None:
        validate_positive_minor(amount_minor)
    if transferred_on is not None and (
        type(transferred_on) is not date
        or transferred_on > timezone.localdate(timezone=HEADQUARTERS_ZONE)
    ):
        raise ValidationError({"transferred_on": "Use a transfer date no later than today."})


def _transfer_matches(topup, values, previous):
    """Decide whether the bank record proves this request, or the customer confirmed the gap."""
    channel = channel_details(topup.channel)
    identified = bool(
        values["institution"] == channel["institution"]
        and values["receiving_account"] == channel["receiving_account"]
        and values["currency"] == topup.wallet.currency
        and values["reference"]
        and values["amount_minor"]
        and values["transferred_on"]
    )
    discrepancy = (
        values["amount_minor"] != topup.requested_minor
        or not same_reference(values["reference"], topup.submitted_reference)
    )
    if values["customer_confirmed"] and not (
        identified
        and discrepancy
        and values["note"]
        and previous
        and _same_values(previous, values, TRANSFER_IDENTITY)
    ):
        raise ValidationError(
            {"customer_confirmed": "Record the discrepancy, then document the customer's reply."}
        )
    return identified and (not discrepancy or values["customer_confirmed"])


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
    reference = clean_reference(reference)
    _validate_transfer(reference, amount_minor, transferred_on)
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
    matched = _transfer_matches(topup, values, previous)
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
        with transaction.atomic():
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
            raise TransferAlreadyVerified(
                _credited_transfer(review.institution, review.receiving_account, review.reference)
            ) from None
        raise
    credit_transfer(topup.wallet, actor, transfer)
    _finish_case(topup, actor, proof, TopUpRequest.State.APPROVED)
    return topup


@transaction.atomic
def review_and_approve_topup(actor, identifier, previous_review_id, **verified):
    topup = _locked_case(actor, identifier)
    channel = channel_details(topup.channel)
    values = {
        **verified,
        "institution": channel["institution"],
        "receiving_account": channel["receiving_account"],
        "currency": topup.wallet.currency,
    }
    if topup.state in (TopUpRequest.State.APPROVED, TopUpRequest.State.CORRECTED):
        review = topup.verified_transfer.review
        if _same_values(review, values, values):
            return topup
        raise TopUpConflict()
    credited = _credited_transfer(
        values["institution"], values["receiving_account"], values["reference"]
    )
    if credited:
        raise TransferAlreadyVerified(credited)

    topup = match_transfer(actor, identifier, previous_review_id=previous_review_id, **values)
    if topup.state == TopUpRequest.State.MATCHED:
        return approve_topup(actor, identifier, topup.reviews.first().public_id)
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
def preview_topup_correction(actor, identifier):
    topup = _locked_case(actor, identifier)
    if topup.state != TopUpRequest.State.APPROVED:
        raise TopUpConflict()
    transfer = topup.verified_transfer
    source = FundingSource.objects.get(wallet=topup.wallet, transfer=transfer)
    available = reversible_transfer_amount(transfer, source)
    return {
        "deductible_minor": available,
        "held_minor": source.held_minor,
        "remainder_minor": transfer.amount_minor - available,
    }


@transaction.atomic
def correct_topup(actor, identifier, reason, expected_deductible_minor=None):
    topup = _locked_case(actor, identifier)
    if topup.state == TopUpRequest.State.CORRECTED:
        correction = topup.correction
        if (
            correction.reason == reason
            and expected_deductible_minor in (None, correction.reversed_minor)
        ):
            return topup
    if topup.state != TopUpRequest.State.APPROVED:
        raise TopUpConflict()
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise ValidationError({"reason": "Provide a correction reason."})
    transfer = topup.verified_transfer
    entry, amount = reverse_transfer(
        topup.wallet, actor, transfer, topup.public_id, expected_minor=expected_deductible_minor,
    )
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
    from .refund_destination_reviews import close_corrected_authorizations

    close_corrected_authorizations(topup)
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
def download_proof(actor, identifier, reference, *, staff_request=None):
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
        if settings.STAFF_PORTAL_PASSKEYS:
            from apps.accounts.staff_portal_access import require_staff_portal

            if staff_request is None:
                raise PermissionDenied()
            require_staff_portal(staff_request, actor, staff_request.auth)
    proof = _locked_proof(topup)
    if proof.state != FileObject.State.READY:
        raise NotFound()
    response = verified_image_response(proof, filename="transfer-proof.png")
    response["Cache-Control"] = "private, no-store"
    return response
