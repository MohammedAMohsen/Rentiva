import json
from contextlib import contextmanager
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def load_catalog():
    return json.loads((FIXTURES / "catalog.json").read_text())


def load_cases():
    return json.loads((FIXTURES / "cases.json").read_text())["cases"]


def seed_catalog():
    """Populate an empty disposable database without reading evaluation labels."""
    from apps.catalog.models import (
        Brand,
        Category,
        EquipmentModel,
        ModelAlias,
        ModelPriceVersion,
        Package,
        PackageComponent,
        PackageVersion,
        Sector,
        SpecDefinition,
        SpecValue,
        Tag,
    )
    from apps.catalog.validation import search_key, specification_key
    from apps.rentals.management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY
    from apps.rentals.models import Unit

    if EquipmentModel.objects.exists() or Sector.objects.exists():
        raise RuntimeError("Evaluation seeding requires an empty disposable catalog.")
    source = load_catalog()
    sectors = {}
    categories = {}
    brands = {}
    definitions = {}
    tags = {}
    models = {}
    for item in source["sectors"]:
        sectors[item["slug"]] = Sector.objects.create(**item)
    for item in source["categories"]:
        values = {**item, "sector": sectors[item["sector"]]}
        values["label_key"] = search_key(" ".join(item["labels"].values()))
        categories[item["slug"]] = Category.objects.create(**values)
    for item in source["brands"]:
        brands[item["slug"]] = Brand.objects.create(
            **item, label_key=search_key(" ".join(item["labels"].values()))
        )
    for item in source["tags"]:
        tags[item["slug"]] = Tag.objects.create(
            **item, label_key=search_key(" ".join(item["labels"].values()))
        )
    for item in source["specifications"]:
        definition = SpecDefinition.objects.create(
            **{**item, "category": categories[item["category"]]}
        )
        definitions[(item["category"], item["key"])] = definition
    for item in source["models"]:
        model = EquipmentModel.objects.create(
            category=categories[item["category"]],
            brand=brands[item["brand"]],
            sku=item["sku"],
            sku_key=search_key(item["sku"]),
            slug=item["slug"],
            names=item["names"],
            name_ar_key=search_key(item["names"]["ar"]),
            name_en_key=search_key(item["names"]["en"]),
            description=item.get("description", {}),
            guide={"ar": "اتبع الدليل المنشور فقط.", "en": "Use the published guide only."},
            status=item["status"],
        )
        models[item["slug"]] = model
        model.tags.set(tags[tag] for tag in item.get("tags", []))
        ModelAlias.objects.bulk_create(
            ModelAlias(
                model=model,
                language=alias["language"],
                value=alias["value"],
                normalized_value=search_key(alias["value"]),
            )
            for alias in item["aliases"]
        )
        ModelPriceVersion.objects.create(
            model=model,
            version=1,
            daily_minor=item["daily_minor"],
            deposit_minor=item["deposit_minor"],
        )
        SpecValue.objects.bulk_create(
            SpecValue(
                model=model,
                definition=definitions[(item["category"], key)],
                value=value,
                normalized_value=specification_key(value),
            )
            for key, value in item["specifications"].items()
        )
        Unit.objects.bulk_create(
            Unit(model=model, asset_no=f"EVAL-{model.slug}-{number}")
            for number in range(item["units"])
        )
    packages = {}
    for item in source["packages"]:
        package = Package.objects.create(slug=item["slug"], status="published")
        version = PackageVersion.objects.create(
            package=package, version=1, labels=item["labels"]
        )
        PackageComponent.objects.bulk_create(
            PackageComponent(
                package_version=version,
                model=models[part["model"]],
                quantity=part["quantity"],
                essential=part["essential"],
            )
            for part in item["components"]
        )
        package.current_version = version
        package.save(update_fields=["current_version"])
        packages[item["slug"]] = package
    return {
        "models": models,
        "packages": packages,
        "configuration": {"calendar": DEMO_CALENDAR, "currency": DEMO_CURRENCY},
    }


@contextmanager
def apply_case_setup(case, fixture):
    """Keep controlled capacity and untrusted-catalog mutations out of the input."""
    from apps.catalog.models import EquipmentModel
    from apps.rentals.models import Unit

    setup = case.get("setup", {})
    changed = []
    descriptions = {}
    try:
        for slug in setup.get("unavailable", []):
            units = list(Unit.objects.filter(model=fixture["models"][slug]))
            changed.extend((unit.pk, unit.physical_state) for unit in units)
            if setup.get("capacity_phase") != "after_search_before_final_validation":
                Unit.objects.filter(pk__in=[unit.pk for unit in units]).update(
                    physical_state="maintenance"
                )
        for slug, description in setup.get("descriptions", {}).items():
            model = fixture["models"][slug]
            descriptions[model.pk] = model.description
            EquipmentModel.objects.filter(pk=model.pk).update(description=description)
        yield
    finally:
        for identifier, state in changed:
            Unit.objects.filter(pk=identifier).update(physical_state=state)
        for identifier, description in descriptions.items():
            EquipmentModel.objects.filter(pk=identifier).update(description=description)
