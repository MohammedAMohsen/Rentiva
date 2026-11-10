from collections import Counter, defaultdict

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotAuthenticated

from apps.catalog.models import Package
from apps.catalog.queries import published_models, published_packages

from .booking import BookingConflict, lock_models
from .cart import (
    MAX_CART_LINES,
    MAX_CART_QUANTITY,
    CartConflict,
    find_cart,
    lock_cart_owner,
    update_cart,
)
from .models import Booking
from .quotes import preview_cart


def _package_choice(package, items, models):
    if package is None:
        return None
    wanted = {models[item["model_id"]].slug: item["quantity"] for item in items}
    components = {part["model"]: part for part in package.public_components}
    if wanted.keys() - components.keys():
        return None
    excluded = components.keys() - wanted.keys()
    if any(components[slug]["essential"] for slug in excluded):
        return None
    ratios = {divmod(quantity, components[slug]["quantity"]) for slug, quantity in wanted.items()}
    if len(ratios) != 1:
        return None
    quantity, remainder = ratios.pop()
    if remainder or not 0 < quantity <= MAX_CART_QUANTITY:
        return None
    return {"package": package.slug, "quantity": quantity, "excluded_optional": sorted(excluded)}


def _copy_choices(items):
    model_ids = {item["model_id"] for item in items}
    package_slugs = {item["package"] for item in items if item["package"]}
    list(Package.objects.select_for_update().filter(slug__in=package_slugs).order_by("pk"))
    lock_models(model_ids)
    models = published_models().in_bulk(model_ids)
    if model_ids - models.keys():
        raise BookingConflict(
            "booking_copy_unavailable", "A saved model is no longer available to copy."
        )
    packages = {
        package.slug: package for package in published_packages().filter(slug__in=package_slugs)
    }

    groups = defaultdict(list)
    for item in items:
        groups[item["cart_line"]].append(item)

    choices = []
    individual = Counter()
    flattened = False
    for group in groups.values():
        slug = group[0]["package"]
        choice = _package_choice(packages.get(slug), group, models)
        if choice:
            choices.append(choice)
            continue
        flattened |= bool(slug)
        for item in group:
            individual[models[item["model_id"]].slug] += item["quantity"]

    for slug, quantity in individual.items():
        while quantity:
            portion = min(quantity, MAX_CART_QUANTITY)
            choices.append({"model": slug, "quantity": portion})
            quantity -= portion
    if len(choices) > MAX_CART_LINES:
        raise BookingConflict(
            "booking_copy_too_many_choices",
            "The saved equipment cannot fit in one cart. Select the items for the new rental.",
        )
    return choices, flattened


@transaction.atomic
def copy_booking(actor, booking_id, cart_revision, start, end):
    if not actor.is_authenticated:
        raise NotAuthenticated()
    lock_cart_owner(actor)
    booking = get_object_or_404(
        Booking.objects.select_related("current_revision__change__base"),
        pk=booking_id,
        customer=actor,
    )
    cart = find_cart(actor, "")
    if cart is not None and cart.lines.exists():
        raise CartConflict(cart, "Clear the current cart before copying booking choices.")
    saved = booking.current_revision
    if not saved.agreement["items"]:
        saved = saved.change.base
    choices, flattened = _copy_choices(saved.agreement["items"])
    snapshot, cart, lines, _ = update_cart(
        actor,
        "",
        cart_revision,
        start_date=start,
        end_date=end,
        set_dates=True,
        lines=choices,
    )
    snapshot["preview"] = preview_cart(cart, lines)
    return {"cart": snapshot, "copied_as_models": flattened}
