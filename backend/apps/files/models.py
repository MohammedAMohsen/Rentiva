import uuid

from django.conf import settings
from django.db import models


class FileObject(models.Model):
    class Purpose(models.TextChoices):
        AVATAR = "avatar"
        CATALOG_IMAGE = "catalog_image"
        TRANSFER_PROOF = "transfer_proof"
        INSPECTION_PHOTO = "inspection_photo"
        SUPPORT_IMAGE = "support_image"

    class State(models.TextChoices):
        PENDING = "pending"
        READY = "ready"
        REJECTED = "rejected"
        PURGED = "purged"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    purpose = models.CharField(max_length=32, default="avatar")
    state = models.CharField(max_length=16, choices=State, default=State.PENDING)
    storage_key = models.CharField(max_length=200, unique=True)
    source_key = models.CharField(max_length=200, unique=True)
    verified_type = models.CharField(max_length=80, blank=True)
    bytes = models.PositiveIntegerField(default=0)
    checksum = models.CharField(max_length=64, blank=True)
    error_code = models.CharField(max_length=32, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    expires_at = models.DateTimeField()
    retained_until = models.DateTimeField(null=True, blank=True)
    preservation_hold = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["state", "expires_at"])]
