"""Demo equipment, packages and public pages, entered through the staff services."""

import hashlib
import json

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction

from apps.accounts.operating import current_operating_version, publish_operating_version
from apps.catalog.images import link_model_image
from apps.catalog.models import (
    Brand,
    CatalogStatus,
    Category,
    EquipmentModel,
    Package,
    Sector,
    SpecDefinition,
)
from apps.catalog.photos import choose_version, request_cutout
from apps.catalog.services import (
    publish_price,
    save_category,
    save_equipment,
    save_label,
    save_package,
    save_specification,
    set_model_status,
    set_package_status,
)
from apps.files.models import CatalogPhoto, FileObject
from apps.files.services import create_upload

from .demo import DEMO_TERMS, open_demo_operations
from .services import create_unit

DEMO_DATA = settings.BASE_DIR / "demo"
HANDLING_MINUTES = 60
# Expensive items ask for an ID at pickup, so the demo shows that step too.
PICKUP_ID_DEPOSIT_USD = 500
INCLUDED = {"ar": "يأتي معها", "en": "Included"}


def read_demo(name):
    return json.loads((DEMO_DATA / name).read_text(encoding="utf-8"))


def seed_pages(owner):
    """Publish the terms and pages once; later edits from the staff portal win."""
    version = current_operating_version()
    if "public_pages" in version.configuration:
        return
    pages = read_demo("pages.json")
    terms = pages["terms"] if version.policy.terms == DEMO_TERMS else version.policy.terms
    for page in pages["public_pages"]:
        # The public page repeats the terms customers accept, never a second copy.
        if page["body"] == "terms":
            page["body"] = terms
    details = {
        key: pages[key]
        for key in ("pickup_address", "pickup_directions", "contact_email", "public_pages")
    }
    publish_operating_version(owner, {**version.configuration, **details}, terms=terms)
    open_demo_operations(owner)


def seed_catalog(editor, operator, data):
    """Create what is missing. A published item keeps every edit made to it.

    An item stays a draft until its accessories and pictures are in, so a run
    that was stopped halfway knows what is left to finish.
    """
    sectors = {
        row["slug"]: Sector.objects.filter(slug=row["slug"]).first()
        or save_label(editor, Sector, {**row, "published": True})
        for row in data["sectors"]
    }
    brands = {
        row["slug"]: Brand.objects.filter(slug=row["slug"]).first()
        or save_label(
            editor, Brand, {"slug": row["slug"], "labels": dict.fromkeys(("ar", "en"), row["name"])}
        )
        for row in data["brands"]
    }
    categories = {
        row["slug"]: ensure_category(editor, sectors[row["sector"]], row, data["specifications"])
        for row in data["categories"]
    }
    known = set(EquipmentModel.objects.values_list("slug", flat=True))
    for row in data["items"]:
        if row["slug"] not in known:
            create_item(
                editor, operator, row, categories[row["category"]], brands[row["brand"]]
            )
    models = EquipmentModel.objects.in_bulk(field_name="slug")
    for row in data["items"]:
        if models[row["slug"]].status == CatalogStatus.DRAFT:
            finish_item(editor, row, models)
    for row in data["packages"]:
        ensure_package(editor, row)


@transaction.atomic
def ensure_category(editor, sector, row, specifications):
    category = Category.objects.filter(sector=sector, slug=row["slug"]).first()
    if category is None:
        category = save_category(
            editor, {"sector": sector, "slug": row["slug"], "labels": row["labels"]}
        )
    known = set(category.specifications.values_list("key", flat=True))
    for key in row["specifications"]:
        if key not in known and not category.archived:
            save_specification(editor, {"category": category, "key": key, **specifications[key]})
    return category


@transaction.atomic
def create_item(editor, operator, row, category, brand):
    definitions = {item.key: item for item in SpecDefinition.objects.filter(category=category)}
    sku = row["slug"].upper()
    item = save_equipment(
        editor,
        {
            "sku": sku,
            "slug": row["slug"],
            "category": category,
            "brand": brand,
            "names": row["names"],
            "description": {
                language: f"{text}\n\n{INCLUDED[language]}: {row['included'][language]}"
                for language, text in row["description"].items()
            },
            "guide": row["guide"],
            "handling_minutes": HANDLING_MINUTES,
            "requires_pickup_id": row["deposit_usd"] >= PICKUP_ID_DEPOSIT_USD,
            "aliases": [
                {"language": language, "value": value}
                for language, values in row["aliases"].items()
                for value in values
            ],
            "specifications": [
                {"definition": definitions[key], "value": value}
                for key, value in row["specifications"].items()
            ],
        },
    )
    publish_price(editor, item.pk, row["daily_usd"] * 100, row["deposit_usd"] * 100)
    for number in range(1, row["units"] + 1):
        create_unit(operator, {"model": item, "asset_no": f"{sku}-{number:02}"})


def finish_item(editor, row, models):
    # Only after every item exists, because accessories point at each other.
    item = models[row["slug"]]
    entries = [
        {"accessory_model": models[slug], "relation": "rentable", "quantity": 1}
        for slug in row["accessories"]
    ]
    save_equipment(editor, {"accessories": entries}, item.pk)
    linked = set(item.images.values_list("position", flat=True))
    for position, image in enumerate(row["images"]):
        if position not in linked:
            put_image(editor, item, position, image, row)
    set_model_status(editor, item.pk, CatalogStatus.PUBLISHED)


def put_image(editor, item, position, image, row):
    """Upload one picture of the demo catalog and use it. Return False if it is there already."""
    content = (DEMO_DATA / "images" / image["file"]).read_bytes()
    link = item.images.select_related("file__photo").filter(position=position).first()
    current = getattr(link.file, "photo", None) if link else None
    changed = not current or current.source_checksum != hashlib.sha256(content).hexdigest()
    if changed:
        file = upload(editor, content, FileObject.Purpose.CATALOG_IMAGE)
        labels = image.get("labels", row["names"])
        link_model_image(editor, item.pk, position, file.public_id, labels)
        current = file.photo
    if image.get("choose_cutout"):
        changed |= show_cutout(editor, current)
    return changed


def show_cutout(editor, photo):
    """Choose the cutout as the shop owner would. Without the model the original stays."""
    if photo.version == CatalogPhoto.Version.CUTOUT:
        return False
    photo = request_cutout(editor, photo.file.public_id)
    photo.refresh_from_db()
    if photo.cutout_state != CatalogPhoto.CutoutState.READY:
        return False
    choose_version(editor, photo.file.public_id, CatalogPhoto.Version.CUTOUT)
    return True


def refresh_images(editor, data):
    """Upload again every demo picture that differs from the one in backend/demo/images."""
    changed = 0
    models = EquipmentModel.objects.exclude(status=CatalogStatus.ARCHIVED).in_bulk(
        field_name="slug"
    )
    for row in data["items"]:
        if row["slug"] in models:
            for position, image in enumerate(row["images"]):
                changed += put_image(editor, models[row["slug"]], position, image, row)
    return changed


def upload(owner, content, purpose, **context):
    """Send a file through the same checks as a browser upload and wait for it."""
    file = create_upload(owner, ContentFile(content, name="demo.upload"), purpose, **context)
    file.refresh_from_db()
    if file.state != FileObject.State.READY:
        raise RuntimeError(f"A demo {purpose} file was not processed: {file.error_code}")
    return file


@transaction.atomic
def ensure_package(editor, row):
    if Package.objects.filter(slug=row["slug"]).exists():
        return
    components = [
        {"model": EquipmentModel.objects.get(slug=slug), "quantity": quantity, "essential": needed}
        for needed, group in ((True, row["essential"]), (False, row["optional"]))
        for slug, quantity in group.items()
    ]
    package = save_package(
        editor,
        {
            "slug": row["slug"],
            "labels": row["labels"],
            "description": row["description"],
            "components": components,
        },
    )
    set_package_status(editor, package.pk, CatalogStatus.PUBLISHED)
