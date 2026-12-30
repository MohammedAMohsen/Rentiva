from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent

from .models import (
    Brand,
    CatalogStatus,
    Category,
    EquipmentModel,
    ModelAccessory,
    ModelAlias,
    Package,
    PackageComponent,
    Sector,
    SpecDefinition,
    SpecValue,
    Tag,
)
from .validation import search_key, specification_key, specification_value


def save_unique(instance, *, field="slug", constraint=None):
    try:
        with transaction.atomic():
            instance.save()
    except IntegrityError as error:
        cause = error.__cause__
        if cause.sqlstate != "23505" or (constraint and cause.diag.constraint_name != constraint):
            raise
        raise ValidationError({field: "This value is already in use."}) from None
    return instance


def record_change(actor, action, item, **changes):
    AuditEvent.objects.create(
        actor=actor,
        action=action,
        object_ref=f"{item._meta.model_name}:{item.pk}",
        changes=changes,
    )


@transaction.atomic
def save_label(actor, model, values, pk=None):
    lock_access(actor, "catalog.manage")
    allowed = {"slug", "labels", "published"} if model is Sector else {"slug", "labels"}
    if model not in (Sector, Brand, Tag) or set(values) - allowed:
        raise ValidationError({"labels": "Unsupported catalog label fields."})
    item = get_object_or_404(model.objects.select_for_update(), pk=pk) if pk else model()
    for field, value in values.items():
        setattr(item, field, value)
    if model in (Brand, Tag):
        item.label_key = search_key(" ".join(item.labels.values()))
    return save_unique(item)


@transaction.atomic
def save_category(actor, values, pk=None):
    lock_access(actor, "catalog.manage")
    if set(values) - {"sector", "parent", "slug", "labels"}:
        raise ValidationError({"category": "Unsupported category fields."})
    item = get_object_or_404(Category, pk=pk) if pk else Category(sector=values["sector"])
    if "sector" in values and values["sector"].pk != item.sector_id:
        raise ValidationError({"sector": "A category keeps its original sector."})
    # One lock serializes tree writers, including two edits that would form a cycle together.
    Sector.objects.select_for_update().get(pk=item.sector_id)
    if pk:
        item = Category.objects.select_for_update().get(pk=pk)
    if item.archived:
        raise ValidationError({"category": "Archived categories cannot be edited."})
    if "parent" in values and values["parent"] is not None:
        parents = dict(
            Category.objects.filter(sector_id=item.sector_id, archived=False).values_list(
                "pk", "parent_id"
            )
        )
        ancestor = values["parent"].pk
        if ancestor not in parents:
            raise ValidationError({"parent": "Choose an active parent in the same sector."})
        visited = {item.pk}
        while ancestor is not None:
            if ancestor in visited:
                raise ValidationError({"parent": "A category cannot contain itself."})
            visited.add(ancestor)
            ancestor = parents.get(ancestor)
    for field, value in values.items():
        setattr(item, field, value)
    item.label_key = search_key(" ".join(item.labels.values()))
    return save_unique(item)


@transaction.atomic
def archive_category(actor, pk):
    lock_access(actor, "catalog.manage")
    item = get_object_or_404(Category, pk=pk)
    Sector.objects.select_for_update().get(pk=item.sector_id)
    item = Category.objects.select_for_update().get(pk=pk)
    if (
        item.category_set.filter(archived=False).exists()
        or item.equipment.exclude(
            status=CatalogStatus.ARCHIVED,
        ).exists()
    ):
        raise ValidationError({"category": "Archive active children and models first."})
    if not item.archived:
        item.archived = True
        item.save(update_fields=["archived"])
        record_change(actor, "catalog.category_archived", item)
    return item


@transaction.atomic
def save_specification(actor, values):
    lock_access(actor, "catalog.manage")
    category = Category.objects.select_for_update().get(pk=values["category"].pk)
    if category.archived:
        raise ValidationError({"category": "Choose an active category."})
    kind, options = values["kind"], values.get("enum_values", [])
    if (kind == SpecDefinition.Kind.ENUM) != bool(options):
        raise ValidationError(
            {"enum_values": "Enum definitions require options. Other kinds cannot use them."}
        )
    if len({search_key(option) for option in options}) != len(options):
        raise ValidationError({"enum_values": "Use distinct options."})
    if values.get("unit") and kind not in (
        SpecDefinition.Kind.INTEGER,
        SpecDefinition.Kind.DECIMAL,
    ):
        raise ValidationError({"unit": "Only numeric specifications use units."})
    return save_unique(SpecDefinition(**values), field="key")


def replace_aliases(item, values):
    aliases = []
    used_keys = set()
    for alias in values:
        normalized = search_key(alias["value"])
        key = (alias["language"], normalized)
        if not normalized or len(normalized) > 300 or key in used_keys:
            raise ValidationError(
                {"aliases": "Use distinct searchable aliases within each language."}
            )
        used_keys.add(key)
        aliases.append(ModelAlias(model=item, **alias, normalized_value=normalized))
    item.aliases.all().delete()
    ModelAlias.objects.bulk_create(aliases)


def replace_specifications(item, values):
    specifications = []
    used_ids = set()
    for entry in values:
        definition = entry["definition"]
        if definition.category_id != item.category_id or definition.pk in used_ids:
            raise ValidationError(
                {"specifications": "Use distinct definitions from this category."}
            )
        used_ids.add(definition.pk)
        value = specification_value(definition, entry["value"])
        normalized = specification_key(value)
        if len(normalized) > 300:
            raise ValidationError({"specifications": "The normalized value is too long."})
        specifications.append(
            SpecValue(
                model=item,
                definition=definition,
                value=value,
                normalized_value=normalized,
            )
        )
    item.specifications.all().delete()
    SpecValue.objects.bulk_create(specifications)


def replace_accessories(item, values):
    keys = {(entry["accessory_model"].pk, entry["relation"]) for entry in values}
    if len(keys) != len(values) or any(model_id == item.pk for model_id, _ in keys):
        raise ValidationError(
            {"accessories": "Use distinct accessories other than the model itself."}
        )
    item.accessories.all().delete()
    ModelAccessory.objects.bulk_create([ModelAccessory(model=item, **entry) for entry in values])


EQUIPMENT_FIELDS = {
    "sku", "slug", "category", "brand", "names", "description", "guide",
    "handling_minutes", "requires_pickup_id", "policy",
}
RESERVED_SLUGS = {
    "compare", "snapshot", "sectors", "categories", "brands", "tags",
    "specifications", "packages", "images",
}


def lock_category(category):
    category = Category.objects.select_for_update().get(pk=category.pk)
    if category.archived:
        raise ValidationError({"category": "Choose an active category."})
    return category


def lock_equipment(pk, accessories):
    # Cross-linked accessory edits take the same model order as packages.
    model_ids = {pk, *(entry["accessory_model"].pk for entry in accessories or ())}
    models = {
        model.pk: model
        for model in EquipmentModel.objects.select_for_update()
        .filter(pk__in=model_ids)
        .order_by("pk")
    }
    if pk not in models:
        raise NotFound()
    return models[pk]


def check_equipment_edit(item, values, category, specifications):
    if item.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"model": "Archived models cannot be edited."})
    if item.pk and values.get("sku", item.sku) != item.sku:
        raise ValidationError({"sku": "An equipment model keeps its original SKU."})
    if values.get("slug") in RESERVED_SLUGS:
        raise ValidationError({"slug": "This slug is reserved for a catalog route."})
    recategorized = item.pk and category and category.pk != item.category_id
    if recategorized and specifications is None and item.specifications.exists():
        raise ValidationError({"specifications": "Supply specifications for the new category."})


def set_equipment_keys(item):
    item.sku_key = search_key(item.sku)
    item.name_ar_key = search_key(item.names["ar"])
    item.name_en_key = search_key(item.names["en"])
    for field, key, limit in (
        ("sku", item.sku_key, 160),
        ("names", item.name_ar_key, 300),
        ("names", item.name_en_key, 300),
    ):
        if not key or len(key) > limit:
            raise ValidationError({field: "Use searchable text within the field limit."})


def store_equipment(item):
    try:
        with transaction.atomic():
            item.save()
    except IntegrityError as error:
        cause = error.__cause__
        if cause.sqlstate != "23505":
            raise
        field = "sku" if "_sku" in cause.diag.constraint_name else "slug"
        raise ValidationError({field: "This value is already in use."}) from None


@transaction.atomic
def save_equipment(actor, values, pk=None):
    lock_access(actor, "catalog.manage")
    values = values.copy()
    aliases = values.pop("aliases", None)
    specifications = values.pop("specifications", None)
    accessories = values.pop("accessories", None)
    tags = values.pop("tags", None)
    if set(values) - EQUIPMENT_FIELDS:
        raise ValidationError({"model": "Unsupported equipment fields."})
    category = lock_category(values["category"]) if values.get("category") else None
    item = lock_equipment(pk, accessories) if pk else EquipmentModel()
    check_equipment_edit(item, values, category, specifications)
    for field, value in values.items():
        setattr(item, field, value)
    set_equipment_keys(item)
    store_equipment(item)
    if tags is not None:
        item.tags.set(tags)
    if aliases is not None:
        replace_aliases(item, aliases)
    if specifications is not None:
        replace_specifications(item, specifications)
    if accessories is not None:
        replace_accessories(item, accessories)
    return item


@transaction.atomic
def publish_price(actor, pk, daily_minor, deposit_minor):
    lock_access(actor, "catalog.manage")
    if any(
        type(value) is not int or not 0 <= value <= 2147483647
        for value in (daily_minor, deposit_minor)
    ):
        raise ValidationError({"price": "Provide nonnegative integer amounts in minor units."})
    item = get_object_or_404(EquipmentModel.objects.select_for_update(), pk=pk)
    if item.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"model": "Archived models cannot receive prices."})
    current = item.prices.first()
    if current and (current.daily_minor, current.deposit_minor) == (daily_minor, deposit_minor):
        return current
    version = item.prices.create(
        version=current.version + 1 if current else 1,
        daily_minor=daily_minor,
        deposit_minor=deposit_minor,
    )
    record_change(actor, "catalog.price_published", item, version=version.version)
    return version


@transaction.atomic
def set_model_status(actor, pk, status):
    lock_access(actor, "catalog.manage")
    if status not in (CatalogStatus.PUBLISHED, CatalogStatus.SUSPENDED, CatalogStatus.ARCHIVED):
        raise ValidationError({"status": "Choose a supported publication state."})
    item = get_object_or_404(EquipmentModel.objects.select_for_update(), pk=pk)
    if item.status == status:
        return item
    if item.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"status": "Archived models cannot change status."})
    if status == CatalogStatus.PUBLISHED:
        if not item.prices.exists():
            raise ValidationError({"status": "Publish a price first."})
        if not Category.objects.filter(
            pk=item.category_id, archived=False, sector__published=True
        ).exists():
            raise ValidationError({"status": "Choose an active category in a published sector."})
    item.status = status
    item.save(update_fields=["status"])
    record_change(actor, "catalog.model_status", item, status=status)
    return item


@transaction.atomic
def save_package(actor, values, pk=None):
    lock_access(actor, "catalog.manage")
    values = values.copy()
    components = values.pop("components")
    slug = values.pop("slug")
    item = (
        get_object_or_404(Package.objects.select_for_update(), pk=pk) if pk else Package(slug=slug)
    )
    if item.status == CatalogStatus.ARCHIVED or item.slug != slug:
        raise ValidationError({"package": "An active package keeps its original slug."})
    models = {entry["model"].pk for entry in components}
    if len(models) != len(components):
        raise ValidationError({"components": "Use each model once."})
    if not any(entry["essential"] for entry in components):
        raise ValidationError({"components": "Choose at least one essential component."})
    if item._state.adding:
        save_unique(item)
    previous = item.current_version
    composition = [
        (entry["model"].pk, entry["quantity"], entry["essential"]) for entry in components
    ]
    if (
        previous
        and previous.labels == values["labels"]
        and previous.description == values.get("description", {})
        and list(previous.components.values_list("model_id", "quantity", "essential"))
        == composition
    ):
        return item
    if previous and item.status == CatalogStatus.PUBLISHED:
        validate_package_models(models)
    revision = item.versions.create(version=previous.version + 1 if previous else 1, **values)
    PackageComponent.objects.bulk_create(
        [PackageComponent(package_version=revision, **entry) for entry in components]
    )
    item.current_version = revision
    item.save(update_fields=["current_version"])
    record_change(actor, "catalog.package_version", item, version=revision.version)
    return item


def validate_package_models(model_ids):
    # Keep component publication stable while changing the package's current version.
    models = list(
        EquipmentModel.objects.select_for_update().filter(pk__in=model_ids).order_by("pk")
    )
    published = EquipmentModel.objects.filter(
        pk__in=model_ids,
        status=CatalogStatus.PUBLISHED,
        category__archived=False,
        category__sector__published=True,
    ).count()
    if not models or published != len(models):
        raise ValidationError({"components": "All components must be publicly visible."})


@transaction.atomic
def set_package_status(actor, pk, status):
    lock_access(actor, "catalog.manage")
    if status not in (CatalogStatus.PUBLISHED, CatalogStatus.SUSPENDED, CatalogStatus.ARCHIVED):
        raise ValidationError({"status": "Choose a supported publication state."})
    item = get_object_or_404(Package.objects.select_for_update(), pk=pk)
    if item.status == status:
        return item
    if item.status == CatalogStatus.ARCHIVED:
        raise ValidationError({"status": "Archived packages cannot change status."})
    if status == CatalogStatus.PUBLISHED:
        if not item.current_version_id:
            raise NotFound()
        validate_package_models(
            list(item.current_version.components.values_list("model_id", flat=True))
        )
    item.status = status
    item.save(update_fields=["status"])
    record_change(actor, "catalog.package_status", item, status=status)
    return item
