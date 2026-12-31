from django.db import models
from django.db.models import F, Q


class Sector(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    labels = models.JSONField()
    published = models.BooleanField(default=False)

    class Meta:
        ordering = ["slug", "pk"]


class Category(models.Model):
    sector = models.ForeignKey(Sector, on_delete=models.PROTECT, related_name="categories")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    slug = models.SlugField(max_length=80)
    labels = models.JSONField()
    label_key = models.TextField(editable=False)
    archived = models.BooleanField(default=False)

    class Meta:
        ordering = ["sector_id", "slug", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["sector", "slug"], name="category_sector_slug"),
            models.CheckConstraint(condition=~Q(pk=F("parent")), name="category_not_own_parent"),
        ]


class Brand(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    labels = models.JSONField()
    label_key = models.TextField(editable=False)

    class Meta:
        ordering = ["slug", "pk"]


class Tag(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    labels = models.JSONField()
    label_key = models.TextField(editable=False)

    class Meta:
        ordering = ["slug", "pk"]


class CatalogStatus(models.TextChoices):
    DRAFT = "draft"
    PUBLISHED = "published"
    SUSPENDED = "suspended"
    ARCHIVED = "archived"


class EquipmentModel(models.Model):
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="equipment")
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="equipment")
    tags = models.ManyToManyField(Tag, blank=True, related_name="equipment")
    sku = models.CharField(max_length=80, unique=True)
    sku_key = models.CharField(max_length=160, unique=True, editable=False)
    slug = models.SlugField(max_length=80, unique=True)
    names = models.JSONField()
    name_ar_key = models.CharField(max_length=300, editable=False)
    name_en_key = models.CharField(max_length=300, editable=False)
    description = models.JSONField(default=dict)
    guide = models.JSONField(default=dict)
    status = models.CharField(max_length=16, choices=CatalogStatus, default=CatalogStatus.DRAFT)
    handling_minutes = models.PositiveIntegerField(default=0)
    requires_pickup_id = models.BooleanField(default=False)
    policy = models.ForeignKey(
        "accounts.PolicyVersion",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
    )

    class Meta:
        ordering = ["slug", "pk"]
        indexes = [
            models.Index(fields=["category", "status"]),
            models.Index(
                fields=["name_ar_key"],
                opclasses=["varchar_pattern_ops"],
                name="name_ar_key_pattern",
            ),
            models.Index(
                fields=["name_en_key"],
                opclasses=["varchar_pattern_ops"],
                name="name_en_key_pattern",
            ),
            models.Index(
                fields=["sku_key"], opclasses=["varchar_pattern_ops"], name="sku_key_pattern"
            ),
        ]


class ModelAlias(models.Model):
    model = models.ForeignKey(EquipmentModel, on_delete=models.PROTECT, related_name="aliases")
    language = models.CharField(max_length=2, choices=[("ar", "Arabic"), ("en", "English")])
    value = models.CharField(max_length=150)
    normalized_value = models.CharField(max_length=300, editable=False)

    class Meta:
        ordering = ["language", "normalized_value", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["model", "language", "normalized_value"],
                name="model_alias_key_unique",
            ),
        ]
        indexes = [
            models.Index(
                fields=["normalized_value"],
                opclasses=["varchar_pattern_ops"],
                name="normalized_value_pattern",
            ),
        ]


class SearchMiss(models.Model):
    """Words that found nothing, or only a guess. Who searched is never saved."""

    class Quality(models.TextChoices):
        NONE = "none"
        WEAK = "weak"

    # The words with letters unified, so one word spelled two ways is one row.
    key = models.CharField(max_length=600, unique=True)
    phrase = models.CharField(max_length=150)
    quality = models.CharField(max_length=4, choices=Quality)
    count = models.PositiveIntegerField(default=1)
    last_searched_at = models.DateTimeField()

    class Meta:
        ordering = ["-count", "-last_searched_at", "-pk"]
        indexes = [models.Index(fields=["last_searched_at"])]


class ModelPriceVersion(models.Model):
    model = models.ForeignKey(EquipmentModel, on_delete=models.PROTECT, related_name="prices")
    version = models.PositiveIntegerField()
    daily_minor = models.PositiveIntegerField()
    deposit_minor = models.PositiveIntegerField()
    effective_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(fields=["model", "version"], name="model_price_version_unique"),
        ]


class SpecDefinition(models.Model):
    class Kind(models.TextChoices):
        TEXT = "text"
        INTEGER = "integer"
        DECIMAL = "decimal"
        BOOLEAN = "boolean"
        ENUM = "enum"

    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="specifications")
    key = models.SlugField(max_length=60)
    labels = models.JSONField()
    kind = models.CharField(max_length=10, choices=Kind)
    unit = models.CharField(max_length=40, blank=True)
    enum_values = models.JSONField(default=list, blank=True)
    filterable = models.BooleanField(default=False)

    class Meta:
        ordering = ["category_id", "key", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["category", "key"], name="category_spec_key_unique"),
        ]


class SpecValue(models.Model):
    model = models.ForeignKey(
        EquipmentModel, on_delete=models.PROTECT, related_name="specifications"
    )
    definition = models.ForeignKey(SpecDefinition, on_delete=models.PROTECT)
    value = models.JSONField()
    normalized_value = models.CharField(max_length=300, editable=False)

    class Meta:
        ordering = ["definition__key", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["model", "definition"], name="model_spec_value_unique"),
        ]
        indexes = [models.Index(fields=["definition", "normalized_value"])]


class ModelAccessory(models.Model):
    class Relation(models.TextChoices):
        RENTABLE = "rentable"
        INCLUDED = "included"

    model = models.ForeignKey(EquipmentModel, on_delete=models.PROTECT, related_name="accessories")
    accessory_model = models.ForeignKey(
        EquipmentModel,
        on_delete=models.PROTECT,
        related_name="accessory_for",
    )
    relation = models.CharField(max_length=10, choices=Relation)
    quantity = models.PositiveIntegerField()

    class Meta:
        ordering = ["accessory_model__slug", "relation", "pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["model", "accessory_model", "relation"],
                name="model_accessory_relation",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="accessory_quantity_positive"),
            models.CheckConstraint(
                condition=~Q(model=F("accessory_model")),
                name="accessory_not_self",
            ),
        ]


class ModelImage(models.Model):
    model = models.ForeignKey(EquipmentModel, on_delete=models.PROTECT, related_name="images")
    file = models.OneToOneField("files.FileObject", on_delete=models.PROTECT)
    position = models.PositiveSmallIntegerField()
    labels = models.JSONField(default=dict)

    class Meta:
        ordering = ["position", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["model", "position"], name="model_image_position"),
        ]


class Package(models.Model):
    slug = models.SlugField(max_length=80, unique=True)
    status = models.CharField(max_length=16, choices=CatalogStatus, default=CatalogStatus.DRAFT)
    current_version = models.ForeignKey(
        "PackageVersion",
        null=True,
        on_delete=models.PROTECT,
        related_name="+",
    )

    class Meta:
        ordering = ["slug", "pk"]


class PackageVersion(models.Model):
    package = models.ForeignKey(Package, on_delete=models.PROTECT, related_name="versions")
    version = models.PositiveIntegerField()
    labels = models.JSONField()
    description = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(fields=["package", "version"], name="package_version_unique"),
        ]


class PackageComponent(models.Model):
    package_version = models.ForeignKey(
        PackageVersion,
        on_delete=models.PROTECT,
        related_name="components",
    )
    model = models.ForeignKey(EquipmentModel, on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField()
    essential = models.BooleanField()

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["package_version", "model"],
                name="package_version_component",
            ),
            models.CheckConstraint(condition=Q(quantity__gt=0), name="package_quantity_positive"),
        ]
