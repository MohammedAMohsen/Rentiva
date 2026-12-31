import re
from functools import reduce
from operator import and_, or_

from django.conf import settings
from django.contrib.postgres.expressions import ArraySubquery
from django.db.models import Case, CharField, Exists, F, Func, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Concat, JSONObject, Replace
from django.urls import reverse

from apps.accounts.models import OperatingState
from apps.files.models import FileObject, PhotoRendition

from .models import (
    CatalogStatus,
    EquipmentModel,
    ModelAccessory,
    ModelAlias,
    ModelImage,
    ModelPriceVersion,
    Package,
    PackageComponent,
    SpecDefinition,
    SpecValue,
    Tag,
)
from .validation import decimal_key, integer_key, search_key


def published_models():
    return EquipmentModel.objects.filter(
        status=CatalogStatus.PUBLISHED,
        category__archived=False,
        category__sector__published=True,
    )


def with_prices(queryset):
    price = ModelPriceVersion.objects.filter(model_id=OuterRef("pk")).order_by("-version")
    state = OperatingState.objects.filter(pk=1)
    return queryset.annotate(
        headquarters_currency=Subquery(state.values("active_version__configuration__currency")[:1]),
        price_version=Subquery(price.values("version")[:1]),
        daily_minor=Subquery(price.values("daily_minor")[:1]),
        deposit_minor=Subquery(price.values("deposit_minor")[:1]),
    )


def model_image_data():
    return ModelImage.objects.filter(
        model_id=OuterRef("pk"),
        file__purpose=FileObject.Purpose.CATALOG_IMAGE,
        file__state=FileObject.State.READY,
    ).order_by("position", "pk").values(
        data=JSONObject(
            file_id=F("file__public_id"),
            position=F("position"),
            labels=F("labels"),
            small=Subquery(chosen_copy(PhotoRendition.Size.SMALL)),
            large=Subquery(chosen_copy(PhotoRendition.Size.LARGE)),
        )
    )


def chosen_copy(size):
    return PhotoRendition.objects.filter(
        photo__file=OuterRef("file"), version=F("photo__version"), size=size,
    ).values(
        data=JSONObject(width=F("width"), height=F("height"), transparent=F("transparent"))
    )


def card_image_snapshot(image, request=None):
    """Describe a published picture. With a request the links carry the host name."""
    if not image:
        return None
    small_url = image_url("catalog-image", image["file_id"], request)
    large_url = image_url("catalog-image-large", image["file_id"], request)
    small, large = image["small"], image["large"]
    return {
        "position": image["position"],
        "labels": image["labels"],
        "url": small_url,
        "transparent": small["transparent"] if small else None,
        "small": copy_size(small, small_url),
        "large": copy_size(large, large_url),
    }


def copy_size(copy, url):
    return {"url": url, "width": copy["width"], "height": copy["height"]} if copy else None


def image_url(name, file_id, request):
    kwargs = {
        "version": settings.REST_FRAMEWORK["DEFAULT_VERSION"], "file_id": file_id,
    }
    path = reverse(name, kwargs=kwargs)
    return request.build_absolute_uri(path) if request else path


def model_cards():
    # Keep image metadata in the same publication snapshot as its parent.
    return with_prices(published_models().select_related("category__sector", "brand")).annotate(
        public_card_image=Subquery(model_image_data()[:1]),
    )


def model_details():
    tags = Tag.objects.filter(equipment=OuterRef("pk"))
    specifications = SpecValue.objects.filter(model_id=OuterRef("pk"))
    accessories = ModelAccessory.objects.filter(
        model_id=OuterRef("pk"),
        accessory_model__in=published_models().order_by(),
    )
    # A later SELECT could pick up draft metadata after the parent is suspended.
    return (
        model_cards()
        .select_related("policy")
        .annotate(
            public_tags=ArraySubquery(
                tags.values(
                    data=JSONObject(
                        id=F("id"),
                        slug=F("slug"),
                        labels=F("labels"),
                    )
                )
            ),
            public_specifications=ArraySubquery(
                specifications.values(
                    data=JSONObject(
                        definition=JSONObject(
                            id=F("definition_id"),
                            category=F("definition__category_id"),
                            key=F("definition__key"),
                            labels=F("definition__labels"),
                            kind=F("definition__kind"),
                            unit=F("definition__unit"),
                            enum_values=F("definition__enum_values"),
                            filterable=F("definition__filterable"),
                        ),
                        value=F("value"),
                    )
                )
            ),
            public_accessories=ArraySubquery(
                accessories.values(
                    data=JSONObject(
                        model=F("accessory_model__slug"),
                        names=F("accessory_model__names"),
                        relation=F("relation"),
                        quantity=F("quantity"),
                    )
                )
            ),
            public_images=ArraySubquery(model_image_data()),
        )
    )


# Arabic letters written interchangeably at the end of a word. Folded on both sides at
# query time, because stored keys also serve uniqueness rules and exact comparisons.
SAME_LETTERS = ("ةى", "هي")


def folded(expression, letters=SAME_LETTERS):
    return Func(
        expression, *map(Value, letters), function="TRANSLATE", output_field=CharField()
    )


def fold(text, letters=SAME_LETTERS):
    return search_key(text).translate(str.maketrans(*letters))


# What separates "الكاميرات" from "كاميرا" and "drilling" from "drill". Removed from both the
# search and the category name, so the remainder only has to be equal, not meaningful.
AFFIXES = r"{start}(و?ال|و)|(ات|ا|ء|ه|ing|e|s)+{end}"


def category_words(letters=SAME_LETTERS):
    """The words of the category name without affixes, each between spaces."""
    words = affixless(folded("category__label_key", letters))
    return Concat(Value(" "), words, Value(" "), output_field=CharField())


def affixless(expression):
    return Func(
        expression, Value(AFFIXES.format(start=r"\m", end=r"\M")), Value(""), Value("g"),
        function="REGEXP_REPLACE", output_field=CharField(),
    )


def without_affixes(text):
    return re.sub(AFFIXES.format(start=r"\b", end=r"\b"), "", text)


def category_order(key):
    """Put the category the search names first, then those with its words in their name."""
    words = without_affixes(key).split()
    if not words:
        return Value(2)
    contained = reduce(and_, (Q(category_words__contains=f" {word} ") for word in words))
    return Case(
        When(category_slug="-".join(words), then=Value(0)),
        When(contained, then=Value(1)),
        default=Value(2),
    )


def identity_match(key, lookup):
    fields = ("sku_key", "folded_ar", "name_en_key", "slug")
    aliases = ModelAlias.objects.filter(model_id=OuterRef("pk")).alias(
        folded_alias=folded("normalized_value")
    ).filter(**{f"folded_alias__{lookup}": key})
    matches = [Q(**{f"{field}__{lookup}": key}) for field in fields]
    return reduce(or_, matches, Q(Exists(aliases)))


def compact_identity_match(key):
    compact = key.replace(" ", "").replace("-", "")
    if not compact:
        return Q(pk__in=[])
    aliases = ModelAlias.objects.filter(model_id=OuterRef("pk")).annotate(
        compact_identity=Replace(
            Replace(folded("normalized_value"), Value(" "), Value("")), Value("-"), Value("")
        )
    ).filter(compact_identity__contains=compact)
    return (
        Q(compact_sku__contains=compact) | Q(compact_ar__contains=compact)
        | Q(compact_en__contains=compact) | Q(Exists(aliases))
    )


def name_or_taxonomy_match(token):
    return (
        identity_match(token, "contains")
        | Q(category__slug__contains=token)
        | Q(folded_category__contains=token)
        | Q(brand__slug__contains=token)
        | Q(folded_brand__contains=token)
    )


def tag_or_specification_match(token):
    tags = Tag.objects.filter(equipment=OuterRef("pk")).alias(
        folded_label=folded("label_key")
    ).filter(Q(slug__contains=token) | Q(folded_label__contains=token))
    specs = SpecValue.objects.filter(model_id=OuterRef("pk")).alias(
        folded_value=folded("normalized_value")
    ).filter(folded_value__contains=token)
    return Q(Exists(tags)) | Q(Exists(specs))


def specification_match(key, value):
    normalized = search_key(value)
    matches = Q(
        definition__kind__in=(
            SpecDefinition.Kind.TEXT,
            SpecDefinition.Kind.BOOLEAN,
            SpecDefinition.Kind.ENUM,
        ),
        normalized_value=normalized,
    )
    for kind, canonical in (
        (SpecDefinition.Kind.DECIMAL, decimal_key(normalized)),
        (SpecDefinition.Kind.INTEGER, integer_key(normalized)),
    ):
        if canonical is not None:
            matches |= Q(definition__kind=kind, normalized_value=canonical)
    return SpecValue.objects.filter(
        matches,
        model_id=OuterRef("pk"),
        definition__key=key,
        definition__filterable=True,
    )


def filter_models(queryset, filters):
    for parameter, field in (
        ("sector", "category__sector__slug"),
        ("category", "category__slug"),
        ("brand", "brand__slug"),
        ("price_min", "daily_minor__gte"),
        ("price_max", "daily_minor__lte"),
    ):
        if parameter in filters:
            queryset = queryset.filter(**{field: filters[parameter]})
    if "tag" in filters:
        queryset = queryset.filter(
            Exists(Tag.objects.filter(equipment=OuterRef("pk"), slug=filters["tag"]))
        )
    if "spec_key" in filters:
        queryset = queryset.filter(
            Exists(specification_match(filters["spec_key"], filters["spec_value"]))
        )
    return queryset


def search_models(queryset, filters):
    """Match every word as it is written. `search.search_catalog` adds tolerance for typos."""
    queryset = filter_models(queryset, filters)
    ordering = filters.get("ordering", "relevance")
    key = fold(filters.get("q", ""))
    if key:
        queryset = queryset.alias(
            folded_ar=folded("name_ar_key"),
            folded_category=folded("category__label_key"),
            folded_brand=folded("brand__label_key"),
            category_words=category_words(),
            category_slug=affixless(F("category__slug")),
        )
        name_or_taxonomy = Q()
        matching = Q()
        for token in dict.fromkeys(key.split()):
            primary = name_or_taxonomy_match(token)
            name_or_taxonomy &= primary
            matching &= primary | tag_or_specification_match(token)
        # Joined model names remain discoverable without changing stored public text or exact rank.
        queryset = queryset.alias(
            compact_sku=Replace(Replace("sku_key", Value(" "), Value("")), Value("-"), Value("")),
            compact_ar=Replace(
                Replace("folded_ar", Value(" "), Value("")), Value("-"), Value("")
            ),
            compact_en=Replace(
                Replace("name_en_key", Value(" "), Value("")), Value("-"), Value("")
            ),
        ).filter(matching | compact_identity_match(key))
        if ordering == "relevance":
            return queryset.order_by(
                Case(When(identity_match(key, "exact"), then=Value(0)), default=Value(1)),
                # "camera" means the cameras before a "camera stand".
                category_order(key),
                Case(
                    When(identity_match(key, "startswith"), then=Value(1)),
                    When(identity_match(key, "contains"), then=Value(2)),
                    When(name_or_taxonomy, then=Value(3)),
                    default=Value(4),
                ),
                "slug",
                "pk",
            )
    return order_models(queryset, ordering)


def order_models(queryset, ordering):
    if ordering in ("price", "-price"):
        price_order = F("daily_minor")
        price_order = (
            price_order.asc(nulls_last=True)
            if ordering == "price"
            else price_order.desc(nulls_last=True)
        )
        return queryset.order_by(price_order, "slug", "pk")
    return queryset.order_by("slug", "pk")


def published_packages():
    components = PackageComponent.objects.filter(package_version_id=OuterRef("current_version_id"))
    hidden = components.exclude(model__in=published_models().order_by())
    # Visibility and contents must share a snapshot when a component is archived.
    public_components = components.values(
        data=JSONObject(
            model=F("model__slug"),
            names=F("model__names"),
            quantity=F("quantity"),
            essential=F("essential"),
        ),
    )
    return (
        Package.objects.filter(status=CatalogStatus.PUBLISHED, current_version__isnull=False)
        .filter(~Exists(hidden))
        .select_related("current_version")
        .annotate(public_components=ArraySubquery(public_components))
    )
