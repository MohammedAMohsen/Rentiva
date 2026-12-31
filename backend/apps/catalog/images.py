from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.cache import get_conditional_response
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.access import lock_access
from apps.files.models import FileObject, PhotoRendition
from apps.files.services import FileNotReady, grace_deadline, open_verified_image

from .models import CatalogStatus, EquipmentModel, ModelImage
from .queries import published_models
from .services import record_change


@transaction.atomic
def link_model_image(actor, model_id, position, file_id, labels):
    lock_access(actor, "catalog.manage")
    model = get_object_or_404(EquipmentModel.objects.select_for_update(), pk=model_id)
    if model.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"model": "Archived models cannot be edited."})
    link = model.images.filter(position=position).first()
    item = get_object_or_404(FileObject, owner=actor, public_id=file_id)
    file_ids = {item.pk}
    if link:
        file_ids.add(link.file_id)
    files = {
        file.pk: file
        for file in FileObject.objects.select_for_update()
        .filter(
            pk__in=file_ids,
        )
        .order_by("pk")
    }
    item = files.get(item.pk)
    if item is None:
        raise NotFound()
    if item.purpose != FileObject.Purpose.CATALOG_IMAGE:
        raise ValidationError({"file_id": "Choose a catalog image upload."})
    if item.state != FileObject.State.READY:
        raise FileNotReady()
    same_image = link and link.file_id == item.pk
    if not same_image:
        if item.expires_at <= timezone.now():
            raise FileNotReady()
        if ModelImage.objects.filter(file=item).exists():
            raise ValidationError({"file_id": "This image is already linked."})
    if same_image and link.labels == labels:
        return link
    if link and not same_image:
        old = files[link.file_id]
        old.expires_at = grace_deadline()
        old.save(update_fields=["expires_at", "updated_at"])
    link, _ = model.images.update_or_create(
        position=position, defaults={"file": item, "labels": labels}
    )
    record_change(actor, "catalog.image_linked", model, position=position)
    return link


@transaction.atomic
def unlink_model_image(actor, model_id, position):
    lock_access(actor, "catalog.manage")
    model = get_object_or_404(EquipmentModel.objects.select_for_update(), pk=model_id)
    link = model.images.filter(position=position).first()
    if link:
        item = FileObject.objects.select_for_update().get(pk=link.file_id)
        item.expires_at = grace_deadline()
        item.save(update_fields=["expires_at", "updated_at"])
        link.delete()
        record_change(actor, "catalog.image_unlinked", model, position=position)


def published_copy(item, size):
    """Return the chosen version. A picture stored before versions existed has one small copy."""
    photo = getattr(item, "photo", None)
    if photo is None:
        if size == PhotoRendition.Size.SMALL:
            return item
        raise NotFound()
    return get_object_or_404(photo.renditions, version=photo.version, size=size)


def open_model_image(request, file_id, size=PhotoRendition.Size.SMALL):
    link = get_object_or_404(
        ModelImage.objects.select_related("file__photo"),
        model__in=published_models().order_by(),
        file__public_id=file_id,
        file__purpose=FileObject.Purpose.CATALOG_IMAGE,
        file__state=FileObject.State.READY,
    )
    image = published_copy(link.file, size)
    handle = open_verified_image(image)
    etag = f'"{image.checksum}"'
    response = get_conditional_response(request, etag=etag)
    if response is None:
        response = FileResponse(handle, content_type="image/webp", filename="equipment.webp")
        response["X-Content-Type-Options"] = "nosniff"
    else:
        handle.close()
    response["Cache-Control"] = "public, max-age=0, must-revalidate"
    response["ETag"] = etag
    return response
