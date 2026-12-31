import hashlib
import hmac
import logging
import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import FileResponse
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, PermissionDenied, ValidationError

from apps.accounts.access import has_grant, lock_access
from apps.accounts.models import Profile, User
from apps.accounts.validators.image import MAX_UPLOAD_SIZE, shrink

from .models import CatalogPhoto, FileObject
from .photos import delete_renditions, open_photo, save_photo
from .storage import private_storage
from .transfer_images import MAX_PROOF_BYTES, normalize_transfer_image

logger = logging.getLogger(__name__)
DOWNLOAD_SALT = "rentiva.private-file"
CATALOG_PREVIEW_SALT = "rentiva.catalog-preview"
MAX_UNUSED_FILES = 20

# Kept at full resolution, because a person reads them during a review.
EVIDENCE_PURPOSES = (
    FileObject.Purpose.TRANSFER_PROOF,
    FileObject.Purpose.INSPECTION_PHOTO,
    FileObject.Purpose.SUPPORT_IMAGE,
)
UPLOAD_GRANTS = {
    FileObject.Purpose.CATALOG_IMAGE: "catalog.manage",
    FileObject.Purpose.INSPECTION_PHOTO: "operations",
}
DIRECTORIES = {
    FileObject.Purpose.AVATAR: "avatars",
    FileObject.Purpose.CATALOG_IMAGE: "catalog-derivatives",
    FileObject.Purpose.TRANSFER_PROOF: "transfer-proofs",
    FileObject.Purpose.INSPECTION_PHOTO: "inspection-photos",
    FileObject.Purpose.SUPPORT_IMAGE: "support-images",
}


class FileNotReady(APIException):
    status_code = 409
    default_code = "file_not_ready"
    default_detail = "The file is not ready."


class StorageUnavailable(APIException):
    status_code = 503
    default_code = "storage_unavailable"
    default_detail = "Private storage is temporarily unavailable."


class UploadTooLarge(APIException):
    status_code = 413
    default_code = "file_too_large"
    default_detail = "The file exceeds the upload limit."


class TooManyUnusedFiles(APIException):
    status_code = 409
    default_code = "too_many_unused_files"
    default_detail = "You have too many uploaded files that are not used yet. Try again later."


def grace_deadline():
    return timezone.now() + timedelta(seconds=settings.PRIVATE_FILE_GRACE_SECONDS)


def check_upload_purpose(owner, purpose, booking_id):
    if purpose not in FileObject.Purpose.values:
        raise ValidationError({"purpose": ["This file purpose is not enabled."]})
    if purpose in EVIDENCE_PURPOSES and not settings.DEMO_MODE:
        raise ValidationError({"purpose": ["This file purpose is not enabled."]})
    grant = UPLOAD_GRANTS.get(purpose)
    if grant and not has_grant(owner, grant):
        raise PermissionDenied("This action requires an explicit staff grant.")
    if (purpose == FileObject.Purpose.INSPECTION_PHOTO) != (booking_id is not None):
        raise ValidationError({"booking_id": ["Provide the booking for an inspection photo."]})


def upload_limit(purpose):
    return MAX_PROOF_BYTES if purpose in EVIDENCE_PURPOSES else MAX_UPLOAD_SIZE


def read_upload(upload, limit):
    if upload.size > limit:
        raise UploadTooLarge()
    source_bytes = upload.read(limit + 1)
    if len(source_bytes) > limit:
        raise UploadTooLarge()
    return source_bytes


def check_unused_files(owner):
    """Bound what one account can store. Staff uploads need a grant instead."""
    # Parallel uploads count one after another.
    User.objects.select_for_update(no_key=True).get(pk=owner.pk)
    unused = FileObject.objects.filter(
        owner=owner,
        expires_at__gt=timezone.now(),
        avatar_profiles__isnull=True,
        topup__isnull=True,
        attachment__isnull=True,
    ).exclude(purpose__in=UPLOAD_GRANTS)
    if unused.count() >= MAX_UNUSED_FILES:
        raise TooManyUnusedFiles()


def create_upload(owner, upload, purpose, *, booking_id=None):
    check_upload_purpose(owner, purpose, booking_id)
    source_bytes = read_upload(upload, upload_limit(purpose))
    evidence = purpose in EVIDENCE_PURPOSES
    # The browser's filename and MIME type never become a private storage key.
    identifier = uuid.uuid4()
    # An equipment photo keeps its original; every other upload waits only to be checked.
    keeps_source = purpose == FileObject.Purpose.CATALOG_IMAGE
    source_directory = "catalog-originals" if keeps_source else "quarantine"
    with transaction.atomic():
        if booking_id is not None:
            from apps.rentals.inspection_photos import lock_photo_booking

            booking = lock_photo_booking(owner, booking_id)
        else:
            if purpose not in UPLOAD_GRANTS:
                check_unused_files(owner)
            lock_access(owner, UPLOAD_GRANTS.get(purpose))
        item = FileObject.objects.create(
            owner=owner,
            public_id=identifier,
            purpose=purpose,
            source_key=f"{source_directory}/{identifier}.upload",
            storage_key=f"{DIRECTORIES[purpose]}/{identifier}." + ("png" if evidence else "webp"),
            expires_at=timezone.now() + timedelta(hours=24) if evidence else grace_deadline(),
        )
        if booking_id is not None:
            from apps.rentals.models import InspectionPhoto

            InspectionPhoto.objects.create(file=item, booking=booking)
        # A surrounding transaction may still roll back. Writing only after
        # commit keeps every quarantine file attached to a durable row.
        transaction.on_commit(lambda: store_source(item, source_bytes))
    return item


def store_source(item, source_bytes):
    from .tasks import enqueue_file

    try:
        private_storage().save(item.source_key, ContentFile(source_bytes))
    except OSError:
        FileObject.objects.filter(pk=item.pk).update(
            state=FileObject.State.REJECTED, error_code="storage_unavailable",
        )
        raise StorageUnavailable() from None
    enqueue_file(item.pk)


def read_source(storage, item):
    limit = upload_limit(item.purpose)
    with storage.open(item.source_key, "rb") as original:
        if original.size > limit:
            raise ValidationError("The file exceeds the upload limit.")
        source = original.read(limit + 1)
    if len(source) > limit:
        raise ValidationError("The file exceeds the upload limit.")
    # The original extension is untrusted and is deliberately discarded.
    return ContentFile(source, name="source.upload")


@transaction.atomic
def process_file(file_id):
    item = FileObject.objects.select_for_update().filter(pk=file_id).first()
    if item is None or item.state != FileObject.State.PENDING or item.expires_at <= timezone.now():
        return
    storage = private_storage()
    evidence = item.purpose in EVIDENCE_PURPOSES
    if item.purpose == FileObject.Purpose.CATALOG_IMAGE:
        process_catalog_photo(item, storage)
        return
    try:
        # Read storage before decoding: an I/O failure is retryable; invalid
        # bytes decoded from memory are a content rejection.
        contents = read_source(storage, item)
        # Both restrict the actual decoder before loading any pixels.
        image = normalize_transfer_image(contents) if evidence else shrink(contents, 512)
    except ValidationError:
        reject_file(item)
        return
    except OSError:
        raise OSError("Private source storage is unavailable.") from None
    try:
        storage.save(item.storage_key, image)
    except OSError:
        raise OSError("Private derivative storage is unavailable.") from None
    image.seek(0)
    item.bytes = image.size
    item.checksum = hashlib.sha256(image.read()).hexdigest()
    item.verified_type = "image/png" if evidence else "image/webp"
    if evidence:
        # Keep quarantine available if the saved copy cannot be read back intact.
        try:
            with open_verified_image(item):
                pass
        except StorageUnavailable:
            raise OSError("Private proof verification failed.") from None
    item.state = FileObject.State.READY
    item.save(update_fields=["bytes", "checksum", "verified_type", "state", "updated_at"])
    # Delete raw EXIF-bearing bytes only after the ready derivative commits.
    transaction.on_commit(lambda: discard_source(item.pk, item.source_key))


def reject_file(item):
    item.state = FileObject.State.REJECTED
    item.error_code = "file_invalid"
    item.save(update_fields=["state", "error_code", "updated_at"])


def process_catalog_photo(item, storage):
    """Make both sizes and keep the upload. The background is removed later, on its own."""
    from .tasks import enqueue_cutouts

    try:
        contents = read_source(storage, item)
        image = open_photo(contents)
    except ValidationError:
        reject_file(item)
        return
    except OSError:
        raise OSError("Private source storage is unavailable.") from None
    contents.seek(0)
    source_checksum = hashlib.sha256(contents.read()).hexdigest()
    try:
        small = save_photo(item, image, source_checksum)
    except OSError:
        raise OSError("Private derivative storage is unavailable.") from None
    item.bytes, item.checksum = small.bytes, small.checksum
    item.verified_type = "image/webp"
    item.state = FileObject.State.READY
    item.save(update_fields=["bytes", "checksum", "verified_type", "state", "updated_at"])
    if small.photo.cutout_state == CatalogPhoto.CutoutState.PENDING:
        transaction.on_commit(enqueue_cutouts)


def discard_source(file_id, key):
    try:
        private_storage().delete(key)
    except OSError:
        logger.warning("Private file %s has quarantine cleanup pending.", file_id)


def avatar_descriptor(profile, *, version="v1"):
    item = profile.avatar_file
    if item is None:
        return None
    expires_at = timezone.now() + timedelta(seconds=settings.PRIVATE_DOWNLOAD_SECONDS)
    reference = signing.dumps(
        {"file": str(item.public_id), "owner": profile.user_id},
        salt=DOWNLOAD_SALT,
    )
    return {
        "file_id": str(item.public_id),
        "download_url": reverse(
            "file-download",
            kwargs={"version": version, "file_id": item.public_id},
        ),
        "download_reference": reference,
        "expires_at": expires_at,
    }


@transaction.atomic
def update_profile(profile, values):
    values = values.copy()
    lock_access(profile.user)
    current = Profile.objects.select_for_update().get(pk=profile.pk, user=profile.user)
    if "avatar_file" in values:
        new_identifier = values.pop("avatar_file")
        item = None
        if new_identifier is not None:
            item = FileObject.objects.filter(public_id=new_identifier, owner=current.user).first()
            if item is None:
                raise NotFound()
        file_ids = sorted({pk for pk in (current.avatar_file_id, item.pk if item else None) if pk})
        files = {
            obj.pk: obj
            for obj in FileObject.objects.select_for_update()
            .filter(
                pk__in=file_ids,
            )
            .order_by("pk")
        }
        if item:
            item = files.get(item.pk)
            if item is None:
                raise NotFound()
            if item.purpose != "avatar":
                raise ValidationError({"avatar_file": ["Choose an avatar-purpose file."]})
            if item.state != FileObject.State.READY:
                raise FileNotReady()
            if item.pk != current.avatar_file_id and item.expires_at <= timezone.now():
                raise FileNotReady()
        old = files.get(current.avatar_file_id)
        if old and old != item:
            old.expires_at = grace_deadline()
            old.save(update_fields=["expires_at", "updated_at"])
        current.avatar_file = item
    for name, value in values.items():
        setattr(current, name, value)
    current.save()
    return current


def can_preview_catalog_image(item):
    return (
        item.purpose == FileObject.Purpose.CATALOG_IMAGE
        and item.state == FileObject.State.READY
        and (item.expires_at > timezone.now() or hasattr(item, "modelimage"))
    )


def catalog_preview_descriptor(item, *, version="v1"):
    reference = signing.dumps(
        {"file": str(item.public_id), "owner": item.owner_id}, salt=CATALOG_PREVIEW_SALT,
    )
    return {
        "url": reverse(
            "file-catalog-preview", kwargs={"version": version, "file_id": item.public_id},
        ),
        "download_reference": reference,
        "expires_at": timezone.now() + timedelta(seconds=settings.PRIVATE_DOWNLOAD_SECONDS),
    }


@transaction.atomic
def open_catalog_preview(owner, identifier, reference):
    lock_access(owner, "catalog.manage")
    try:
        payload = signing.loads(
            reference, salt=CATALOG_PREVIEW_SALT, max_age=settings.PRIVATE_DOWNLOAD_SECONDS,
        )
    except signing.BadSignature:
        raise NotFound() from None
    if payload != {"file": str(identifier), "owner": owner.pk}:
        raise NotFound()
    item = FileObject.objects.select_for_update().filter(
        owner=owner, public_id=identifier,
        purpose=FileObject.Purpose.CATALOG_IMAGE, state=FileObject.State.READY,
    ).first()
    if item is None or not can_preview_catalog_image(item):
        raise NotFound()
    response = verified_image_response(item, filename="equipment-preview.webp")
    response["Cache-Control"] = "private, no-store"
    return response


@transaction.atomic
def open_download(owner, identifier, reference):
    lock_access(owner)
    try:
        payload = signing.loads(
            reference,
            salt=DOWNLOAD_SALT,
            max_age=settings.PRIVATE_DOWNLOAD_SECONDS,
        )
    except signing.BadSignature:
        raise NotFound() from None
    if payload != {"file": str(identifier), "owner": owner.pk}:
        raise NotFound()
    profile = Profile.objects.select_for_update().filter(user=owner).first()
    if profile is None or profile.avatar_file_id is None:
        raise NotFound()
    item = (
        FileObject.objects.select_for_update()
        .filter(
            pk=profile.avatar_file_id,
            public_id=identifier,
            owner=owner,
            purpose="avatar",
            state=FileObject.State.READY,
        )
        .first()
    )
    if item is None:
        raise NotFound()
    response = verified_image_response(item, filename="avatar.webp")
    response["Cache-Control"] = "private, no-store"
    return response


def open_verified_image(item):
    """Open a file, or one size of a photo, after checking its bytes are the ones stored."""
    is_proof = getattr(item, "purpose", None) == FileObject.Purpose.TRANSFER_PROOF
    try:
        handle = private_storage().open(item.storage_key, "rb")
    except OSError:
        if is_proof:
            logger.warning("Transfer proof %s could not be opened.", item.public_id)
        raise StorageUnavailable() from None
    try:
        checksum = hashlib.file_digest(handle, "sha256").hexdigest()
        if handle.size != item.bytes or not hmac.compare_digest(checksum, item.checksum):
            handle.close()
            if is_proof:
                logger.warning("Transfer proof %s failed integrity verification.", item.public_id)
            raise StorageUnavailable()
        handle.seek(0)
    except OSError:
        handle.close()
        raise StorageUnavailable() from None
    return handle


def verified_image_response(item, *, filename):
    response = FileResponse(
        open_verified_image(item),
        # Every size of a photo is WebP; other files record their own type.
        content_type=getattr(item, "verified_type", "image/webp"),
        filename=filename,
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response


def lock_proof_owners(file_id):
    """Match financial review's Booking -> Wallet -> File lock order.

    False means a new allocation committed while we waited, so the caller must
    retry later with all bookings locked.
    """
    from apps.wallet.models import FundingSource, TopUpRequest, Wallet
    from apps.wallet.refund_retention import funding_bookings

    wallet_id = (
        TopUpRequest.objects.filter(evidence_id=file_id).values_list("wallet_id", flat=True).first()
    )
    if not wallet_id:
        return True
    source_id = (
        FundingSource.objects.filter(transfer__topup__evidence_id=file_id)
        .values_list("pk", flat=True)
        .first()
    )
    locked_bookings = set()
    if source_id:
        locked_bookings = set(
            funding_bookings(source_id)
            .select_for_update()
            .order_by("pk")
            .values_list("pk", flat=True)
        )
    Wallet.objects.select_for_update().get(pk=wallet_id)
    if not source_id:
        return True
    return set(funding_bookings(source_id).values_list("pk", flat=True)) <= locked_bookings


@transaction.atomic
def cleanup_file(file_id):
    if FileObject.objects.filter(pk=file_id, purpose=FileObject.Purpose.SUPPORT_IMAGE).exists():
        from apps.support.retention import cleanup_support_file

        return cleanup_support_file(file_id)
    # Inspection evidence shares the booking lock with attachment and review.
    from apps.rentals.inspection_photos import cleanup_inspection_photo

    if FileObject.objects.filter(pk=file_id, purpose=FileObject.Purpose.INSPECTION_PHOTO).exists():
        return cleanup_inspection_photo(file_id)
    if not lock_proof_owners(file_id):
        return False
    item = FileObject.objects.select_for_update().filter(pk=file_id).first()
    if item is None or item.expires_at > timezone.now():
        return False
    if item.purpose == FileObject.Purpose.TRANSFER_PROOF and hasattr(item, "topup"):
        return purge_linked_proof(item)
    if item.preservation_hold or (item.retained_until and item.retained_until > timezone.now()):
        return False
    # Linking takes this same file lock before committing its reference. Never
    # delete on an earlier "unreferenced" check outside the lock.
    if item.purpose == FileObject.Purpose.CATALOG_IMAGE and hasattr(item, "modelimage"):
        return False
    if item.avatar_profiles.exists():
        if item.purpose in FileObject.Purpose.values and item.state == FileObject.State.READY:
            storage = private_storage()
            storage.delete(item.source_key)
        return False
    if item.purpose not in FileObject.Purpose.values:
        return False
    storage = private_storage()
    storage.delete(item.source_key)
    storage.delete(item.storage_key)
    if item.purpose == FileObject.Purpose.CATALOG_IMAGE:
        delete_renditions(item)
    item.delete()
    return True


def purge_linked_proof(item):
    from apps.wallet.models import FundingSource
    from apps.wallet.refund_retention import (
        funding_case_evidence_retained,
        refund_evidence_retained,
    )

    source = FundingSource.objects.filter(transfer__topup__evidence=item).first()
    if source and (
        refund_evidence_retained(source.wallet_id, source_id=source.pk)
        or funding_case_evidence_retained(source.pk)
    ):
        return False
    if item.state == FileObject.State.PURGED:
        return False
    storage = private_storage()
    storage.delete(item.source_key)
    if item.preservation_hold or not item.retained_until or item.retained_until > timezone.now():
        return False
    storage.delete(item.storage_key)
    # Keep the protected relation and checksum for financial history.
    item.state = FileObject.State.PURGED
    item.save(update_fields=["state", "updated_at"])
    return True
