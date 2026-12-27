from collections import defaultdict
from datetime import timedelta
from hashlib import sha256
from secrets import token_urlsafe

from django.conf import settings
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.catalog.models import PackageComponent
from apps.catalog.queries import (
    card_image_snapshot,
    model_cards,
    published_models,
    published_packages,
)

from .models import Cart, CartLine, MergeIntent

MAX_CART_QUANTITY = 2_147_483_647
MAX_CART_LINES = 100


class CartConflict(APIException):
    status_code = 409
    default_code = "cart_revision_conflict"

    def __init__(self, cart, detail="Review the current cart before retrying."):
        super().__init__({"detail": detail})
        from .quotes import preview_cart

        lines = cart_lines(cart) if cart else []
        snapshot = cart_snapshot(cart, lines)
        snapshot["preview"] = preview_cart(cart, lines)
        self.detail["cart"] = snapshot


def digest(value):
    return sha256(value.encode("ascii")).hexdigest()


def lock_cart_owner(actor, *, allow_inactive=False):
    user = User.objects.select_for_update(no_key=True).get(pk=actor.pk)
    if user.is_banned or user.closed_at or (not allow_inactive and not user.is_active):
        raise PermissionDenied("This account cannot update a cart.")
    return user


def find_cart(actor, token):
    queryset = Cart.objects.select_for_update()
    if actor.is_authenticated:
        return queryset.filter(owner=actor).first()
    if token:
        cart = queryset.filter(guest_digest=digest(token)).first()
        if cart and cart.expires_at > timezone.now():
            return cart
    return None


def cart_lines(cart):
    return list(cart.lines.select_related("model", "package_version__package"))


def line_snapshot(line, presentation):
    version = line.package_version
    snapshot = {
        "id": line.public_id,
        "model": line.model.slug if line.model_id else None,
        "package": line.package_version.package.slug if line.package_version_id else None,
        "package_version": line.package_version.version if line.package_version_id else None,
        "excluded_optional": line.excluded_optional,
        "quantity": line.quantity,
    }
    if presentation is not None:
        components, models = presentation
        missing = {"names": None, "card_image": None}
        model = models.get(line.model_id, missing)
        snapshot["labels"] = version.labels if version else model["names"]
        snapshot["card_image"] = model["card_image"]
        snapshot["components"] = [
            {
                "model": part.model.slug,
                **models.get(part.model_id, missing),
                "quantity": part.quantity,
                "essential": part.essential,
            }
            for part in components.get(line.package_version_id, ())
        ]
    return snapshot


def cart_contents(cart, lines, presentation=None):
    return {
        "revision": cart.revision if cart else 0,
        "start_date": cart.start_date if cart else None,
        "end_date": cart.end_date if cart else None,
        "lines": [line_snapshot(line, presentation) for line in lines],
    }


def line_presentation(lines):
    components = defaultdict(list)
    model_ids = {line.model_id for line in lines if line.model_id}
    version_ids = {line.package_version_id for line in lines if line.package_version_id}
    for part in PackageComponent.objects.filter(
        package_version_id__in=version_ids
    ).select_related("model"):
        components[part.package_version_id].append(part)
        model_ids.add(part.model_id)
    models = {}
    rows = model_cards().filter(pk__in=model_ids).values_list("pk", "names", "public_card_image")
    for model_id, names, image in rows:
        models[model_id] = {"names": names, "card_image": card_image_snapshot(image)}
    return components, models


def cart_snapshot(cart, lines=None, *, merge_page=1):
    if lines is None:
        lines = cart_lines(cart) if cart else []
    snapshot = cart_contents(cart, lines, line_presentation(lines))
    snapshot["expires_at"] = cart.expires_at if cart else None
    snapshot.update(
        merges=[], merge_count=0, next_merge_page=None, pending_quote=None,
        completed_booking_id=None,
    )
    if cart and cart.owner_id:
        pending = (
            MergeIntent.objects.filter(account_id=cart.owner_id, resolved_at=None)
            .select_related("guest_cart")
            .prefetch_related(
                "guest_cart__lines__model", "guest_cart__lines__package_version__package"
            )
        )
        page = Paginator(pending, 10).get_page(merge_page)
        snapshot["merge_count"] = page.paginator.count
        if page.has_next():
            snapshot["next_merge_page"] = page.next_page_number()
        pending_lines = [(intent, list(intent.guest_cart.lines.all())) for intent in page]
        guest_presentation = line_presentation(
            [line for _, guest_lines in pending_lines for line in guest_lines]
        ) if pending_lines else None
        snapshot["merges"] = [
            {
                "id": intent.public_id,
                "guest": cart_contents(intent.guest_cart, guest_lines, guest_presentation),
            }
            for intent, guest_lines in pending_lines
        ]
        if lines and not snapshot["merge_count"]:
            from .quotes import latest_cart_quote

            quote = latest_cart_quote(cart)
            if quote and quote.booking_ref:
                snapshot["completed_booking_id"] = quote.booking_ref
            elif quote and quote.expires_at > timezone.now():
                snapshot["pending_quote"] = {
                    "quote_id": quote.public_id,
                    "expires_at": quote.expires_at,
                }
    return snapshot


def resolve_lines(inputs, existing):
    existing = {line.public_id: line for line in existing}
    models = {
        model.slug: model
        for model in published_models().filter(
            slug__in={item["model"] for item in inputs if "model" in item}
        )
    }
    packages = {
        package.slug: package
        for package in published_packages().filter(
            slug__in={item["package"] for item in inputs if "package" in item}
        )
    }
    version_ids = {
        existing[item["id"]].package_version_id
        for item in inputs
        if "excluded_optional" in item and item.get("id") in existing
    } - {None}
    optional_by_version = {}
    for version_id, slug in PackageComponent.objects.filter(
        package_version_id__in=version_ids, essential=False
    ).values_list("package_version_id", "model__slug"):
        optional_by_version.setdefault(version_id, set()).add(slug)
    result = []
    for item in inputs:
        quantity = item["quantity"]
        if "id" in item:
            line = existing.pop(item["id"], None)
            if line is None:
                raise ValidationError({"lines": "Choose each retained line once from this cart."})
            line.quantity = quantity
            if "excluded_optional" in item:
                if line.package_version_id is None:
                    raise ValidationError({"lines": "Only package components can be excluded."})
                excluded = sorted(set(item["excluded_optional"]))
                if set(excluded) - optional_by_version.get(line.package_version_id, set()):
                    raise ValidationError(
                        {"lines": "Only optional package components can be excluded."}
                    )
                line.excluded_optional = excluded
        elif "model" in item:
            model = models.get(item["model"])
            if model is None:
                raise ValidationError({"lines": "Choose a published model."})
            line = CartLine(model=model, quantity=quantity)
        else:
            package = packages.get(item["package"])
            if package is None:
                raise ValidationError({"lines": "Choose a published package."})
            version = package.current_version
            if item.get("package_version", version.version) != version.version:
                raise ValidationError({"lines": "The package changed. Review its current version."})
            excluded = sorted(set(item.get("excluded_optional", [])))
            optional = {row["model"] for row in package.public_components if not row["essential"]}
            if set(excluded) - optional:
                raise ValidationError(
                    {"lines": "Only optional package components can be excluded."}
                )
            version.package = package
            line = CartLine(
                package_version=version,
                quantity=quantity,
                excluded_optional=excluded,
            )
        result.append(line)
    return result


def normalized_lines(cart, lines):
    by_identity = {}
    choices = []
    for line in lines:
        identity = (line.model_id, line.package_version_id, tuple(line.excluded_optional))
        previous = by_identity.get(identity)
        if previous and previous.quantity + line.quantity <= MAX_CART_QUANTITY:
            previous.quantity += line.quantity
        else:
            choice = CartLine(
                cart=cart,
                public_id=line.public_id,
                model=line.model,
                package_version=line.package_version,
                quantity=line.quantity,
                excluded_optional=line.excluded_optional,
            )
            choices.append(choice)
            by_identity[identity] = choice
    return choices


def replace_lines(cart, choices):
    if len(choices) > MAX_CART_LINES:
        raise ValidationError(
            {"lines": _("Keep at most {count} distinct cart lines.").format(count=MAX_CART_LINES)}
        )
    cart.lines.all().delete()
    return CartLine.objects.bulk_create(choices)


@transaction.atomic
def update_cart(
    actor, token, revision, *, start_date=None, end_date=None, set_dates=False,
    lines=None, expected_line_ids=None
):
    if actor.is_authenticated:
        lock_cart_owner(actor)
    cart = find_cart(actor, token)
    if revision != (cart.revision if cart else 0):
        raise CartConflict(cart)
    current = cart_lines(cart) if cart else []
    if expected_line_ids is not None:
        if set(expected_line_ids) != {line.public_id for line in current}:
            raise CartConflict(cart)
    if cart is None:
        if actor.is_authenticated:
            cart = Cart.objects.create(owner=actor)
        else:
            token = token_urlsafe(32)
            cart = Cart(guest_digest=digest(token))
    original_period = (cart.start_date, cart.end_date)
    if set_dates:
        cart.start_date, cart.end_date = start_date, end_date
    if cart.guest_digest:
        cart.expires_at = timezone.now() + timedelta(seconds=settings.GUEST_CART_SECONDS)
    cart.revision += 1
    cart.save()
    if lines is not None:
        from .quotes import cart_model_quantities, validate_cart_increases

        previous_quantities = cart_model_quantities(current)
        choices = normalized_lines(cart, resolve_lines(lines, current))
        validate_cart_increases(cart, choices, previous_quantities, original_period)
        current = replace_lines(cart, choices)
    return cart_snapshot(cart, current), cart, current, token if cart.guest_digest else ""


def transfer_choices(cart, guest, choices):
    # A conflicting merge keeps both original selections until the owner chooses.
    guest.lines.all().delete()
    replace_lines(cart, choices)


@transaction.atomic
def link_guest_cart(actor, token, *, allow_inactive=False):
    if not token:
        return
    lock_cart_owner(actor, allow_inactive=allow_inactive)
    carts = list(
        Cart.objects.select_for_update()
        .filter(Q(owner=actor) | Q(guest_digest=digest(token)))
        .order_by("pk")
    )
    guest = next((cart for cart in carts if cart.guest_digest), None)
    now = timezone.now()
    if not guest or guest.expires_at <= now:
        return
    cart = next((cart for cart in carts if cart.owner_id), None)

    guest.guest_digest = None
    guest.expires_at = None
    if cart is None:
        guest.owner = actor
        guest.revision += 1
        guest.save(update_fields=["guest_digest", "expires_at", "owner", "revision"])
        MergeIntent.objects.create(
            account=actor,
            guest_cart=guest,
            account_revision=0,
            guest_revision=guest.revision - 1,
            resolved_at=now,
        )
        return

    guest.save(update_fields=["guest_digest", "expires_at"])
    same_period = (cart.start_date, cart.end_date) == (guest.start_date, guest.end_date)
    automatic = same_period or not cart.start_date or not guest.start_date
    if automatic:
        combined = normalized_lines(cart, cart_lines(cart) + cart_lines(guest))
        automatic = len(combined) <= MAX_CART_LINES
    MergeIntent.objects.create(
        account=actor,
        guest_cart=guest,
        account_revision=cart.revision,
        guest_revision=guest.revision,
        resolved_at=now if automatic else None,
    )
    if automatic:
        if not cart.start_date:
            cart.start_date, cart.end_date = guest.start_date, guest.end_date
        transfer_choices(cart, guest, combined)
    cart.revision += 1
    cart.save(update_fields=["start_date", "end_date", "revision"])


@transaction.atomic
def merge_cart(actor, revision, merge_id, period, keep_lines):
    lock_cart_owner(actor)
    cart = find_cart(actor, "")
    intent = get_object_or_404(MergeIntent, account=actor, public_id=merge_id)
    fingerprint = digest(f"{revision}/{period}/" + ",".join(sorted(map(str, keep_lines))))
    if intent.resolved_at:
        if fingerprint == intent.resolution_digest and cart and cart.revision == revision + 1:
            return cart_snapshot(cart), cart, cart_lines(cart)
        raise CartConflict(cart)
    if cart is None or cart.revision != revision:
        raise CartConflict(cart)
    guest = intent.guest_cart
    lines = cart_lines(cart) + cart_lines(guest)
    keep = set(keep_lines)
    if keep - {line.public_id for line in lines}:
        raise ValidationError({"keep_lines": "Select lines from the two displayed carts."})
    if period == "guest":
        cart.start_date, cart.end_date = guest.start_date, guest.end_date
    cart.revision += 1
    cart.save(update_fields=["start_date", "end_date", "revision"])
    selected = [line for line in lines if line.public_id in keep]
    transfer_choices(cart, guest, normalized_lines(cart, selected))
    intent.resolved_at = timezone.now()
    intent.resolution_digest = fingerprint
    intent.save(update_fields=["resolved_at", "resolution_digest"])
    current = cart_lines(cart)
    return cart_snapshot(cart, current), cart, current
