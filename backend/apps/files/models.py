import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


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


class CatalogPhoto(models.Model):
    """The two versions of an equipment photo, and which one the public sees."""

    class Version(models.TextChoices):
        ORIGINAL = "original"
        CUTOUT = "cutout"

    class CutoutState(models.TextChoices):
        PENDING = "pending"
        READY = "ready"
        SUSPECT = "suspect"
        FAILED = "failed"
        UNAVAILABLE = "unavailable"
        NOT_NEEDED = "not_needed"

    file = models.OneToOneField(FileObject, on_delete=models.CASCADE, related_name="photo")
    source_checksum = models.CharField(max_length=64)
    version = models.CharField(max_length=8, choices=Version, default=Version.ORIGINAL)
    cutout_state = models.CharField(
        max_length=12, choices=CutoutState, default=CutoutState.PENDING
    )
    cutout_reason = models.CharField(max_length=24, blank=True)
    holes_percent = models.FloatField(null=True)
    soft_edges_percent = models.FloatField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    requested_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-requested_at", "-id"]
        constraints = [
            # A cutout is published only when there is one to publish.
            models.CheckConstraint(
                condition=models.Q(version="original")
                | models.Q(cutout_state__in=("ready", "suspect")),
                name="photo_version_exists",
            ),
        ]
        indexes = [
            models.Index(
                fields=["requested_at"], condition=models.Q(cutout_state="pending"),
                name="photo_cutout_waiting",
            ),
        ]


class PhotoRendition(models.Model):
    class Size(models.TextChoices):
        SMALL = "small"
        LARGE = "large"

    photo = models.ForeignKey(CatalogPhoto, on_delete=models.CASCADE, related_name="renditions")
    version = models.CharField(max_length=8, choices=CatalogPhoto.Version)
    size = models.CharField(max_length=5, choices=Size)
    storage_key = models.CharField(max_length=200, unique=True)
    width = models.PositiveSmallIntegerField()
    height = models.PositiveSmallIntegerField()
    transparent = models.BooleanField()
    bytes = models.PositiveIntegerField()
    checksum = models.CharField(max_length=64)

    class Meta:
        ordering = ["photo", "version", "size"]
        constraints = [
            models.UniqueConstraint(
                fields=["photo", "version", "size"], name="photo_version_size"
            ),
        ]
