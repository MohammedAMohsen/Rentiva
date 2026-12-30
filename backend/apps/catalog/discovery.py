"""What to offer next to an item: another period, similar items, and what goes with it."""

from datetime import timedelta
from time import monotonic

from django.db.models import Count, Exists, F, OuterRef, Q
from django.db.models.functions import Abs
from rest_framework.exceptions import ValidationError

from apps.rentals.models import Unit
from apps.rentals.quotes import date_availability

from .models import ModelAccessory, PackageComponent
from .queries import model_cards, published_packages

# The whole booking horizon takes about a third of this on a development machine.
SEARCH_SECONDS = 1
MAX_ALTERNATIVES = 4
MAX_RENTED_WITH = 6


def nearest_period(configuration, item, dates, now):
    """Find the first later period of the same length with the whole quantity available.

    Return it with the last pickup date verified. The search ends at a day that could not
    be verified, because a later period might then not be the first.
    """
    quantity = dates.get("quantity", 1)
    in_service = Unit.objects.filter(
        model=item, physical_state__in=[Unit.State.READY, Unit.State.INSPECTION]
    )
    if in_service.count() < quantity:
        return None, None
    start, end = dates["start_date"], dates["end_date"]
    checked = None
    deadline = monotonic() + SEARCH_SECONDS
    for days in range(1, configuration["calendar"]["horizon_days"] + 1):
        if monotonic() > deadline:
            break
        first, last = start + timedelta(days=days), end + timedelta(days=days)
        try:
            _, _, _, statuses = date_availability(
                configuration, [(item, quantity)], first, last, now
            )
        except ValidationError:
            # A closed day, an emergency closure, or past the booking horizon.
            continue
        status = statuses[item.pk].status
        if status == "verification_unavailable":
            break
        checked = first
        if status == "available":
            return {"start_date": first, "end_date": last}, checked
    return None, checked


def similar_models(item):
    """Bookable models of the same category, the closest daily price first."""
    similar = model_cards().filter(
        category=item.category_id, price_version__isnull=False
    ).exclude(pk=item.pk)
    if item.daily_minor is None:
        return similar.order_by("slug")
    return similar.order_by(Abs(F("daily_minor") - item.daily_minor), "slug")


def rented_with(item):
    """Bookable accessories the shop chose for the item, then partners in its packages."""
    packages = published_packages().filter(current_version__components__model=item)
    shared = PackageComponent.objects.filter(
        package_version__in=packages.values("current_version")
    ).exclude(model=item)
    accessories = ModelAccessory.objects.filter(
        model=item, accessory_model=OuterRef("pk"),
        relation=ModelAccessory.Relation.RENTABLE,
    )
    return (
        model_cards()
        .filter(price_version__isnull=False)
        .annotate(
            is_accessory=Exists(accessories),
            shared_packages=Count(
                "packagecomponent", filter=Q(packagecomponent__in=shared), distinct=True
            ),
        )
        .filter(Q(is_accessory=True) | Q(shared_packages__gt=0))
        .order_by("-is_accessory", "-shared_packages", "slug")[:MAX_RENTED_WITH]
    )
