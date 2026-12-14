import re
from collections import Counter
from datetime import date

from django.db.models import F, Q, Value
from django.db.models.functions import Concat, StrIndex
from django.utils import timezone
from rest_framework import serializers
from rest_framework.exceptions import ValidationError

from apps.accounts.operating import current_operating_version
from apps.catalog.models import Category
from apps.catalog.queries import model_details, published_models, published_packages, search_models
from apps.catalog.validation import search_key
from apps.rentals.availability import Availability
from apps.rentals.quotes import date_availability

TOOL_NAMES = ("search", "package", "compatibility", "estimate")
AUDIO_SEARCH_ALIASES = {
    "صوت", "الصوت", "صوتيات", "الصوتيات", "نظام صوت", "نظام صوتي",
    "نظام الصوت", "سماعة", "سماعات", "sound", "sound system", "pa system",
}


def public_models(slugs):
    if len(slugs) > 8 or len(set(slugs)) != len(slugs):
        raise ValidationError("Use one to eight distinct published models.")
    models = {m.slug: m for m in model_details().filter(slug__in=slugs)}
    if len(models) != len(slugs):
        raise ValidationError("A selected model is not published.")
    return models


def category_words(value):
    words = re.findall(r"\w+", search_key(value))
    return " ".join(word.removeprefix("ال") if len(word) > 3 else word for word in words)


def matching_category(task, sector):
    task_words = f" {category_words(task)} "
    categories = Category.objects.filter(pk__in=published_models().values("category_id"))
    if sector:
        categories = categories.filter(sector__slug=sector)
    matches = []
    for category_id, labels in categories.values_list("pk", "labels").iterator(chunk_size=100):
        for label in labels.values():
            key = category_words(label)
            if len(key) >= 3 and f" {key} " in task_words:
                matches.append(category_id)
                break
            if re.fullmatch(r"[a-z]{4,}s", key) and f" {key[:-1]} " in task_words:
                matches.append(category_id)
                break
        if len(matches) > 1:
            return None
    return matches[0] if matches else None


def catalog_search(arguments, *, include_pricing=False):
    allowed = {"query", "sector", "models", "alternate_query", "mentioned_in", "category_in"}
    if set(arguments) - allowed:
        raise ValidationError("Unsupported search argument.")
    query = serializers.CharField(max_length=150, allow_blank=True).run_validation(
        arguments.get("query", "")
    )
    if len(search_key(query).split()) > 8:
        raise ValidationError("Use at most eight search terms.")
    filters = {"q": query}
    if "sector" in arguments:
        filters["sector"] = serializers.SlugField(max_length=80).run_validation(arguments["sector"])
    catalog = model_details()
    if "category_in" in arguments:
        task = serializers.CharField(max_length=600).run_validation(arguments["category_in"])
        category_id = matching_category(task, filters.get("sector"))
        if category_id is None:
            return []
        catalog = catalog.filter(category_id=category_id)
    if "mentioned_in" in arguments:
        task = serializers.CharField(max_length=600).run_validation(arguments["mentioned_in"])
        words = search_key(re.sub(r"[،؛.!؟?,:]", " ", task))
        matches = Q()
        for field in ("name_ar_key", "name_en_key", "sku_key"):
            alias = f"mentioned_{field}"
            catalog = catalog.alias(**{
                alias: StrIndex(Value(f" {words} "), Concat(Value(" "), F(field), Value(" "))),
            })
            matches |= Q(**{f"{alias}__gt": 0}) & ~Q(**{field: ""})
        catalog = catalog.filter(matches)
    if "models" in arguments:
        selected = serializers.ListField(
            child=serializers.SlugField(max_length=80), min_length=1, max_length=5,
        ).run_validation(arguments["models"])
        catalog = catalog.filter(slug__in=selected)
    alternate = serializers.CharField(max_length=150, allow_blank=True).run_validation(
        arguments.get("alternate_query", "")
    )
    if len(search_key(alternate).split()) > 8:
        raise ValidationError("Use at most eight alternate search terms.")
    models = list(search_models(catalog, filters)[:5])
    if not models and alternate and search_key(alternate) != search_key(query):
        models = list(search_models(catalog, {**filters, "q": alternate})[:5])
    if not models and search_key(query) in AUDIO_SEARCH_ALIASES:
        models = list(search_models(catalog, {**filters, "q": "speaker"})[:5])
    results = []
    for model in models:
        result = {
            "model": model.slug,
            "names": model.names,
            "specifications": model.public_specifications,
        }
        if include_pricing:
            result["daily_minor"] = str(model.daily_minor) if model.price_version else None
            result["category"] = model.category.labels
        results.append(result)
    return results


def package_contents(arguments):
    if set(arguments) != {"package"}:
        raise ValidationError("Provide a package slug.")
    slug = serializers.SlugField(max_length=80).run_validation(arguments["package"])
    package = published_packages().filter(slug=slug).first()
    if package is None or len(package.public_components) > 8:
        raise ValidationError("A selected package is unavailable.")
    return {"package": slug, "items": package.public_components}


def compatibility(models, context):
    constraints = dict(context.get("required_specs", {}))
    missing_owned = False
    for owned in context.get("owned", []):
        specifications = owned["specifications"]
        if not specifications:
            missing_owned = True
        for key, value in specifications.items():
            if key in constraints and search_key(constraints[key]) != search_key(value):
                return "incompatible"
            constraints[key] = value
    if missing_owned:
        return "unknown"
    if not constraints:
        return "not_applicable"
    missing = False
    for model in models.values():
        facts = {p["definition"]["key"]: p for p in model.public_specifications}
        for key, expected in constraints.items():
            fact = facts.get(key)
            if fact is None or fact["definition"]["unit"]:
                # A shared label does not establish convertible units or general task fit.
                missing = True
            elif search_key(str(fact["value"])) != search_key(str(expected)):
                return "incompatible"
    return "unknown" if missing else "confirmed"


def estimate(items, context):
    models = public_models([item["model"] for item in items])
    version = current_operating_version()
    currency = version.configuration.get("currency") if version else None
    now = timezone.now()
    days = None
    statuses = {}
    if "start_date" in context:
        if not version:
            raise ValidationError("Rental settings are unavailable.")
        days, _, _, statuses = date_availability(
            version.configuration,
            [(models[item["model"]], item["quantity"]) for item in items],
            date.fromisoformat(context["start_date"]),
            date.fromisoformat(context["end_date"]),
            now,
        )
    priced = []
    rent = deposit = 0
    priced_all = bool(currency)
    for item in items:
        model, quantity = models[item["model"]], item["quantity"]
        priced_all = priced_all and model.price_version is not None
        line_rent = model.daily_minor * days * quantity if days and model.price_version else None
        line_deposit = model.deposit_minor * quantity if model.price_version else None
        if line_rent is not None:
            rent += line_rent
            deposit += line_deposit
        available = statuses.get(model.pk, Availability("not_checked"))
        priced.append(
            {
                "model": model.slug,
                "quantity": quantity,
                "names": model.names,
                "daily_minor": str(model.daily_minor) if model.price_version else None,
                "rent_minor": str(line_rent) if line_rent is not None else None,
                "deposit_minor": str(line_deposit) if line_deposit is not None else None,
                "price_version": model.price_version,
                "availability": available.status,
            }
        )
    return {
        "items": priced,
        "rent_minor": str(rent) if priced_all and days else None,
        "deposit_minor": str(deposit) if priced_all and days else None,
        "currency": currency["code"] if currency else None,
        "checked_at": now.isoformat(),
    }


def validate_selection(result, context):
    allowed_fields = {
        "items", "package", "reason", "next_question", "guidance", "needs_details", "follow_ups",
        "catalog_options",
    }
    if not isinstance(result, dict) or set(result) - allowed_fields:
        raise ValidationError("Invalid suggestion structure.")
    items = result.get("items")
    if not isinstance(items, list) or len(items) > 8:
        raise ValidationError("Invalid suggestion items.")
    normalized = []
    for item in items:
        if not isinstance(item, dict) or set(item) - {"model", "quantity", "price_minor"}:
            raise ValidationError("Invalid suggestion item.")
        normalized.append(
            {
                "model": serializers.SlugField(max_length=80).run_validation(item.get("model")),
                "quantity": serializers.IntegerField(min_value=1, max_value=100).run_validation(
                    item.get("quantity")
                ),
            }
        )
    if not normalized:
        if context.get("package") or result.get("package"):
            raise ValidationError("The requested package has no components.")
        return []
    models = public_models([item["model"] for item in normalized])
    if "sector" in context and any(
        m.category.sector.slug != context["sector"] for m in models.values()
    ):
        raise ValidationError("The selection is outside the requested sector.")
    package_slug = context.get("package") or result.get("package")
    if package_slug:
        package = package_contents({"package": package_slug})
        chosen = Counter({item["model"]: item["quantity"] for item in normalized})
        allowed = {item["model"] for item in package["items"]}
        if not set(chosen).issubset(allowed):
            raise ValidationError("The package contains unsupported items.")
        for item in package["items"]:
            if item["essential"] and chosen[item["model"]] < item["quantity"]:
                raise ValidationError("An essential package component is missing.")
    return normalized


def run_tool(name, arguments, context, *, include_pricing=False):
    if not isinstance(arguments, dict):
        raise ValidationError("Tool arguments must be an object.")
    if name == "search":
        return catalog_search(arguments, include_pricing=include_pricing)
    if name == "package":
        return package_contents(arguments)
    if name in ("compatibility", "estimate"):
        if set(arguments) != {"items"}:
            raise ValidationError("Only published item selections are accepted.")
        items = validate_selection(arguments, context)
        if name == "compatibility":
            return {"status": compatibility(public_models([i["model"] for i in items]), context)}
        return estimate(items, context)
    raise ValidationError("This read tool is not permitted.")


def grounded_reason(language):
    return (
        "اختيار من الكتالوج المنشور؛ راجع المواصفات والتاريخ قبل إضافته للسلة."
        if language == "ar"
        else "Published catalog selection; review specifications and dates before adding it."
    )


def grounded_summary(items, language):
    if len(items) > 1:
        return (
            "أقترح هذه المعدات من كتالوج Rentiva."
            if language == "ar" else "I suggest these items from the Rentiva catalog."
        )
    label = items[0]["names"].get(language) or items[0]["model"]
    return f"أقترح «{label}» من كتالوج Rentiva." if language == "ar" else (
        f"I suggest {label} from the Rentiva catalog."
    )
