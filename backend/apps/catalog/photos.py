"""Staff side of an equipment photo: compare the two versions and choose one."""

from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, NotFound, ValidationError
from rest_framework.reverse import reverse

from apps.accounts.access import lock_access
from apps.files.models import CatalogPhoto, FileObject, PhotoRendition
from apps.files.services import verified_image_response
from apps.files.tasks import enqueue_cutouts

from .models import CatalogStatus, ModelImage
from .services import record_change

PREVIEW_SALT = "rentiva.photo-version"
State = CatalogPhoto.CutoutState
Version = CatalogPhoto.Version

GUIDANCE = {
    "before_upload": {
        "ar": "صوّر المعدة كاملة داخل الإطار، بإضاءة عادية، وأمام جدار فاتح.",
        "en": "Fit the whole item in the frame, in ordinary light, against a light wall.",
    },
    "when_to_choose_cutout": {
        "ar": "اختر الصورة بلا خلفية للأجسام الصلبة الظاهرة كاملة. أبقِ الأصلية للأقمشة "
              "والخيام والشبك، وللأجزاء الرفيعة كالحوامل والأسلاك، ولما تمسكه يد أو قصّه "
              "إطار الصورة.",
        "en": "Choose the version without a background for solid items shown whole. Keep the "
              "original for fabric, tents and mesh, for thin parts such as stands and cables, "
              "and for anything held in a hand or cut by the frame.",
    },
}
UNAVAILABLE = {
    "ar": "إزالة الخلفية غير متاحة الآن. الصورة الأصلية جاهزة للنشر.",
    "en": "Background removal is not available now. The original photo is ready to publish.",
}
STOPPED = {
    "ar": "تعذّرت إزالة الخلفية. الصورة الأصلية جاهزة للنشر، ويمكنك المحاولة مرة أخرى.",
    "en": "The background could not be removed. The original photo is ready to publish, "
          "and you can try again.",
}
MESSAGES = {
    "holes": {
        "ar": "قد تكون أجزاء من داخل المعدة حُذفت مع الخلفية. قارن الصورتين قبل الاختيار.",
        "en": "Parts inside the item may be missing. Compare both photos before you choose.",
    },
    "soft_edges": {
        "ar": "حواف المعدة غير واضحة بعد إزالة الخلفية. قارن الصورتين قبل الاختيار.",
        "en": "The edges of the item are unclear. Compare both photos before you choose.",
    },
    "nothing_found": {
        "ar": "لم تتميّز المعدة عن خلفيتها. جرّب صورة أمام جدار فاتح، أو أبقِ الأصلية.",
        "en": "The item does not stand out from its background. Try a photo against a light "
              "wall, or keep the original.",
    },
    "switched_off": UNAVAILABLE,
    "library_missing": UNAVAILABLE,
    "model_missing": UNAVAILABLE,
    "low_memory": STOPPED,
    "timeout": STOPPED,
    "stopped": STOPPED,
}


class CutoutNotReady(APIException):
    status_code = 409
    default_code = "cutout_not_ready"
    default_detail = "There is no version without a background to choose."


def visible_photos(actor):
    """A photo in use belongs to the catalog team; one not used yet, to its uploader."""
    return FileObject.objects.filter(
        Q(modelimage__isnull=False) | Q(owner=actor, expires_at__gt=timezone.now()),
        purpose=FileObject.Purpose.CATALOG_IMAGE,
        state=FileObject.State.READY,
        photo__isnull=False,
    )


def lock_photo(actor, file_id):
    """Take the file lock shared with linking, cleaning and the cutout worker."""
    lock_access(actor, "catalog.manage")
    item = visible_photos(actor).select_for_update(of=("self",)).filter(public_id=file_id).first()
    if item is None:
        raise NotFound()
    return CatalogPhoto.objects.select_related("file").get(file=item)


def refuse_archived(item):
    link = ModelImage.objects.select_related("model").filter(file=item).first()
    if link and link.model.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"model": "Archived models cannot be edited."})
    return link


@transaction.atomic
def choose_version(actor, file_id, version):
    photo = lock_photo(actor, file_id)
    link = refuse_archived(photo.file)
    if version == Version.CUTOUT and photo.cutout_state not in (State.READY, State.SUSPECT):
        raise CutoutNotReady()
    if photo.version != version:
        photo.version = version
        photo.save(update_fields=["version", "updated_at"])
        details = {"position": link.position} if link else {}
        record_change(
            actor, "catalog.image_version_chosen", link.model if link else photo.file,
            file_id=str(photo.file.public_id), version=version, **details,
        )
    return photo


@transaction.atomic
def request_cutout(actor, file_id):
    """Try again after a failure, or once the model has been installed."""
    photo = lock_photo(actor, file_id)
    refuse_archived(photo.file)
    if photo.cutout_state not in (State.FAILED, State.UNAVAILABLE):
        return photo
    if not settings.CUTOUT_MODEL_PATH:
        return photo
    photo.cutout_state, photo.cutout_reason = State.PENDING, ""
    photo.attempts, photo.requested_at = 0, timezone.now()
    photo.save(update_fields=[
        "cutout_state", "cutout_reason", "attempts", "requested_at", "updated_at",
    ])
    transaction.on_commit(enqueue_cutouts)
    return photo


def photo_details(photo, viewer, request):
    renditions = photo.renditions.filter(size=PhotoRendition.Size.LARGE)
    versions = dict.fromkeys(Version.values)
    for rendition in renditions:
        versions[rendition.version] = {
            "width": rendition.width,
            "height": rendition.height,
            "transparent": rendition.transparent,
            "preview": preview_descriptor(photo.file, rendition.version, viewer, request),
        }
    return {
        "file_id": photo.file.public_id,
        "version": photo.version,
        "recommended": Version.CUTOUT if photo.cutout_state == State.READY else Version.ORIGINAL,
        "cutout_state": photo.cutout_state,
        "cutout_reason": photo.cutout_reason,
        # A photo still waiting has a reason only for the worker.
        "cutout_message": (
            None if photo.cutout_state == State.PENDING else MESSAGES.get(photo.cutout_reason)
        ),
        "versions": versions,
        "guidance": GUIDANCE,
    }


def preview_payload(file_id, version, viewer):
    return {"file": str(file_id), "version": version, "viewer": viewer.pk}


def preview_descriptor(item, version, viewer, request):
    kwargs = {"file_id": item.public_id, "photo_version": version}
    return {
        "url": reverse("staff-photo-preview", kwargs=kwargs, request=request),
        "download_reference": signing.dumps(
            preview_payload(item.public_id, version, viewer), salt=PREVIEW_SALT,
        ),
        "expires_at": timezone.now() + timedelta(seconds=settings.PRIVATE_DOWNLOAD_SECONDS),
    }


@transaction.atomic
def open_preview(viewer, file_id, version, reference):
    photo = lock_photo(viewer, file_id)
    try:
        payload = signing.loads(
            reference, salt=PREVIEW_SALT, max_age=settings.PRIVATE_DOWNLOAD_SECONDS,
        )
    except signing.BadSignature:
        raise NotFound() from None
    rendition = photo.renditions.filter(version=version, size=PhotoRendition.Size.LARGE).first()
    if payload != preview_payload(file_id, version, viewer) or rendition is None:
        raise NotFound()
    response = verified_image_response(rendition, filename=f"equipment-{version}.webp")
    response["Cache-Control"] = "private, no-store"
    return response
