from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Max
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotAuthenticated, NotFound, ValidationError

from apps.accounts.access import lock_access
from apps.files.models import FileObject
from apps.files.services import FileNotReady, verified_image_response
from apps.files.storage import private_storage
from apps.wallet.models import Dispute, SettlementCase, SettlementDecision, SettlementLine

from .booking import BookingConflict
from .models import Booking, Inspection, InspectionPhoto, OperationalIssue
from .operations import lock_operation_booking

PHOTO_SALT = "rentiva.inspection-photo"
PHOTO_LIMIT = 4
PHOTO_RETENTION = timedelta(days=30)
CLAIM_KINDS = (
    OperationalIssue.Kind.MISSING,
    OperationalIssue.Kind.DAMAGED,
    OperationalIssue.Kind.LATE_REVIEW,
)


def lock_photo_booking(actor, booking_id):
    booking = lock_operation_booking(actor, booking_id)
    if booking.state in (Booking.State.CANCELLED, Booking.State.NO_SHOW):
        raise BookingConflict("booking_state_conflict", "This booking cannot accept new photos.")
    return booking


def link_inspection_photos(actor, booking, inspection, identifiers):
    if not identifiers:
        return
    if len(set(identifiers)) != len(identifiers) or len(identifiers) > PHOTO_LIMIT:
        raise ValidationError({"photos": "Choose up to four different photos per record."})
    photos = list(
        InspectionPhoto.objects.select_related("file")
        .select_for_update(of=("file",))
        .filter(
            booking=booking,
            inspection__isnull=True,
            file__owner=actor,
            file__public_id__in=identifiers,
            file__purpose=FileObject.Purpose.INSPECTION_PHOTO,
        )
        .order_by("file_id")
    )
    if len(photos) != len(identifiers):
        raise NotFound()
    now = timezone.now()
    if any(
        photo.file.state != FileObject.State.READY or photo.file.expires_at <= now
        for photo in photos
    ):
        raise FileNotReady()
    for photo in photos:
        photo.inspection = inspection
    InspectionPhoto.objects.bulk_update(photos, ["inspection"])


def _read_photo(actor, file_id):
    if not actor.is_authenticated:
        raise NotAuthenticated()
    access = lock_access(actor)
    photo = get_object_or_404(
        InspectionPhoto.objects.select_for_update(of=("file",)).select_related(
            "booking", "file", "inspection"
        ),
        file__public_id=file_id,
        file__state=FileObject.State.READY,
        inspection__isnull=False,
    )
    grants = access.grants if access else ()
    if photo.booking.customer_id == actor.pk or "operations" in grants:
        return photo.file
    if "finance" in grants and (
        OperationalIssue.objects.filter(
            allocation_id=photo.inspection.allocation_id,
            kind__in=CLAIM_KINDS,
            closed_at__isnull=True,
        ).exists()
        or SettlementLine.objects.filter(evidence=photo).exists()
    ):
        return photo.file
    raise NotFound()


@transaction.atomic
def inspection_photo_descriptor(actor, file_id, version):
    item = _read_photo(actor, file_id)
    return {
        "url": reverse(
            "inspection-photo-download", kwargs={"version": version, "file_id": file_id}
        ),
        "download_reference": signing.dumps(
            {"file": str(item.public_id), "actor": actor.pk},
            salt=PHOTO_SALT,
        ),
        "expires_at": timezone.now() + timedelta(seconds=settings.PRIVATE_DOWNLOAD_SECONDS),
    }


@transaction.atomic
def download_inspection_photo(actor, file_id, reference):
    try:
        payload = signing.loads(
            reference, salt=PHOTO_SALT, max_age=settings.PRIVATE_DOWNLOAD_SECONDS
        )
    except signing.BadSignature:
        raise NotFound() from None
    if payload != {"file": str(file_id), "actor": actor.pk}:
        raise NotFound()
    item = _read_photo(actor, file_id)
    response = verified_image_response(item, filename="inspection-photo.png")
    response["Cache-Control"] = "private, no-store"
    return response


def evidence_in_use(booking, now):
    """Keep photos while the booking, a claim or a dispute is open, and for a while after."""
    if booking.closed_at is None:
        return True
    cases = SettlementCase.objects.filter(booking=booking)
    if (
        cases.filter(independent__amount_minor__gt=0).exclude(independent__state="closed").exists()
        or cases.exclude(current_revision__decision__isnull=False).exists()
        or Dispute.objects.filter(
            revision__case__booking=booking, resolved_at__isnull=True
        ).exists()
    ):
        return True
    claims = OperationalIssue.objects.filter(booking=booking, kind__in=CLAIM_KINDS)
    if claims.filter(closed_at__isnull=True).exists():
        return True
    last_review = claims.aggregate(latest=Max("closed_at"))["latest"]
    last_correction = Inspection.objects.filter(
        allocation__demand__booking=booking,
        kind=Inspection.Kind.RETURN,
        supersedes__isnull=False,
    ).aggregate(latest=Max("recorded_at"))["latest"]
    last_decision = SettlementDecision.objects.filter(revision__case__booking=booking).aggregate(
        latest=Max("decided_at")
    )["latest"]
    retention_start = max(
        value for value in (booking.closed_at, last_review, last_correction, last_decision) if value
    )
    return retention_start + PHOTO_RETENTION > now


def cleanup_inspection_photo(file_id):
    booking_id = (
        InspectionPhoto.objects.filter(file_id=file_id).values_list("booking_id", flat=True).first()
    )
    if booking_id is None:
        return False
    booking = Booking.objects.select_for_update().get(pk=booking_id)
    from apps.wallet.models import Wallet
    from apps.wallet.refund_retention import refund_evidence_retained

    wallet = Wallet.objects.select_for_update().filter(owner_id=booking.customer_id).first()
    if wallet and refund_evidence_retained(wallet.pk):
        return False
    photo = (
        InspectionPhoto.objects.select_related("file")
        .select_for_update(of=("file",))
        .filter(
            file_id=file_id,
            booking=booking,
        )
        .first()
    )
    now = timezone.now()
    if photo is None or photo.file.expires_at > now or photo.file.state == FileObject.State.PURGED:
        return False
    item = photo.file
    if item.preservation_hold or (item.retained_until and item.retained_until > now):
        return False
    storage = private_storage()
    storage.delete(item.source_key)
    if photo.inspection_id is None:
        storage.delete(item.storage_key)
        photo.delete()
        item.delete()
        return True
    if evidence_in_use(booking, now):
        return False
    storage.delete(item.storage_key)
    item.state = FileObject.State.PURGED
    item.save(update_fields=["state", "updated_at"])
    return True
