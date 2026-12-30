from collections import Counter, defaultdict
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.db.models import Count, Exists, F, OuterRef, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent, Profile, User
from apps.accounts.operating import current_operating_version
from apps.accounts.operating_serializers import DEFAULT_CANCELLATION_GRACE_MINUTES
from apps.catalog.models import CatalogStatus, Package, PackageComponent
from apps.catalog.queries import model_details
from apps.wallet.ledger import MAX_MINOR

from .availability import Availability, check_availability
from .calendar import RentalCalendar, RentalSettingsUnavailable
from .cart import CartConflict, find_cart, lock_cart_owner, normalized_lines, resolve_lines
from .closures import validate_open_windows
from .models import Allocation, Cart, MergeIntent, Quote, Unit


class QuoteConflict(APIException):
    status_code = 409

    def __init__(self, code, detail, preview):
        self.default_code = code
        super().__init__({"detail": detail})
        self.detail["preview"] = preview


def date_availability(configuration, models, start, end, now):
    calendar = RentalCalendar.from_configuration(configuration)
    days = calendar.validate_dates(start, end, now)
    validate_open_windows(calendar, start, end)
    pickup_at = calendar.instant(start, calendar.pickup_start)
    requested = {}
    statuses = {}
    for model, quantity in models:
        occupancy_end = calendar.occupancy_end(end, model.handling_minutes)
        if occupancy_end is None:
            statuses[model.pk] = Availability("verification_unavailable")
        else:
            requested[model.pk] = (DateTimeTZRange(pickup_at, occupancy_end, "[)"), quantity)
    schedule = configuration["calendar"]
    statuses.update(
        check_availability(
            requested,
            attempts=schedule["allocation_attempts"],
            milliseconds=schedule["allocation_ms"],
        )
    )
    return days, calendar, requested, statuses


def expand_lines(lines):
    component_lists = defaultdict(list)
    package_ids = {line.package_version_id for line in lines if line.package_version_id}
    for part in PackageComponent.objects.filter(package_version_id__in=package_ids).select_related(
        "model"
    ):
        component_lists[part.package_version_id].append(part)

    for line in lines:
        if line.model_id:
            yield line, line.model_id, line.model.slug, line.quantity, None
        else:
            for part in component_lists[line.package_version_id]:
                if part.essential or part.model.slug not in line.excluded_optional:
                    yield (
                        line,
                        part.model_id,
                        part.model.slug,
                        line.quantity * part.quantity,
                        part.essential,
                    )


def model_quantities(expanded):
    quantities = Counter()
    for _, model_id, _, quantity, _ in expanded:
        quantities[model_id] += quantity
    return quantities


def cart_model_quantities(lines):
    return model_quantities(expand_lines(lines))


class CartCapacityError(APIException):
    status_code = 400

    def __init__(self, code, slugs):
        self.default_code = code
        super().__init__({
            "detail": "Review the quantities for these items.",
            "models": slugs,
        })


def validate_cart_increases(cart, choices, previous, original_period):
    expanded = list(expand_lines(choices))
    quantities = model_quantities(expanded)
    increased = quantities - previous
    if not increased:
        return
    period_changed = (cart.start_date, cart.end_date) != original_period
    check = quantities.keys() if cart.start_date and period_changed else increased.keys()
    slugs = {model_id: slug for _, model_id, slug, _, _ in expanded}
    models = {model.pk: model for model in model_details().filter(pk__in=check)}
    now = timezone.now()
    overdue = Allocation.objects.filter(
        unit_id=OuterRef("pk"), active=True, handed_over_at__isnull=False, due_at__lte=now,
    )
    eligible = Unit.objects.filter(model_id__in=check).filter(
        Q(physical_state=Unit.State.READY)
        | Q(physical_state=Unit.State.INSPECTION, available_after__gt=now)
    ).filter(~Exists(overdue))
    stock = dict(eligible.order_by().values("model_id").annotate(total=Count("pk"))
                 .values_list("model_id", "total"))
    blocked = [
        slugs[pk] for pk in check if pk not in models or models[pk].price_version is None
        or quantities[pk] > stock.get(pk, 0)
    ]
    if blocked:
        raise CartCapacityError("cart_quantity_unavailable", blocked)
    if cart.start_date:
        version = current_operating_version()
        if not version or "calendar" not in version.configuration:
            raise RentalSettingsUnavailable()
        _, _, _, statuses = date_availability(
            version.configuration, [(models[pk], quantities[pk]) for pk in check],
            cart.start_date, cart.end_date, now,
        )
        for state, code in (
            ("verification_unavailable", "cart_verification_unavailable"),
            ("unavailable", "cart_quantity_unavailable"),
        ):
            blocked = [slugs[pk] for pk, result in statuses.items() if result.status == state]
            if blocked:
                raise CartCapacityError(code, blocked)


def priced_item(line, slug, quantity, essential, model, availability, model_quantity, days):
    """Describe one cart component, with its current terms while the model has a price."""
    item = {
        "cart_line": str(line.public_id),
        "model": slug,
        "quantity": quantity,
        "package": line.package_version.package.slug if line.package_version_id else None,
        "package_version": line.package_version.version if line.package_version_id else None,
        "essential": essential,
        "availability": availability.status,
        "requested_model_quantity": model_quantity,
        "verified_model_quantity": availability.verified_quantity,
    }
    if line.package_version_id:
        item["package_labels"] = line.package_version.labels
        if line.package_version.package.status != CatalogStatus.PUBLISHED:
            item["availability"] = "unavailable"
            item["verified_model_quantity"] = None
    if model and model.price_version is not None:
        item.update(
            model_id=model.pk,
            sku=model.sku,
            names=model.names,
            specifications=model.public_specifications,
            accessories=model.public_accessories,
            price_version=model.price_version,
            daily_minor=str(model.daily_minor),
            unit_deposit_minor=str(model.deposit_minor),
            rent_minor=str(model.daily_minor * days * quantity),
            deposit_minor=str(model.deposit_minor * quantity),
            model_policy_id=model.policy_id,
            model_terms=model.policy.terms if model.policy else None,
        )
    return item


def price_cart(cart, lines, version, now):
    configuration = version.configuration if version else {}
    currency = configuration.get("currency")
    if not currency:
        raise RentalSettingsUnavailable()
    if not cart or not cart.start_date or not lines:
        raise ValidationError({"cart": "Select dates and at least one item."})

    expanded = list(expand_lines(lines))
    quantities = model_quantities(expanded)
    models = {model.pk: model for model in model_details().filter(pk__in=quantities)}
    eligible = [
        (model, quantities[model.pk])
        for model in models.values()
        if model.price_version is not None
    ]
    days, calendar, periods, statuses = date_availability(
        configuration, eligible, cart.start_date, cart.end_date, now
    )
    items = []
    for line, model_id, slug, quantity, essential in expanded:
        item = priced_item(
            line, slug, quantity, essential, models.get(model_id),
            statuses.get(model_id, Availability("unavailable")), quantities[model_id], days,
        )
        if model_id in periods:
            item["occupancy_ends_at"] = periods[model_id][0].upper.isoformat()
        items.append(item)
    rent = sum(int(item.get("rent_minor", 0)) for item in items)
    deposit = sum(int(item.get("deposit_minor", 0)) for item in items)
    if rent + deposit > MAX_MINOR:
        raise ValidationError({"cart": "The rent and deposit exceed the supported total."})

    return {
        "checked_at": now.isoformat(),
        "start_date": cart.start_date.isoformat(),
        "end_date": cart.end_date.isoformat(),
        "timezone": calendar.zone.key,
        "days": days,
        "pickup_starts_at": calendar.instant(cart.start_date, calendar.pickup_start).isoformat(),
        "pickup_ends_at": calendar.instant(cart.start_date, calendar.pickup_end).isoformat(),
        "return_due_at": calendar.instant(cart.end_date, calendar.return_due).isoformat(),
        "currency": currency["code"],
        "currency_exponent": currency["exponent"],
        "rent_minor": str(rent),
        "deposit_minor": str(deposit),
        "commercial_enabled": version.commercial_enabled and version.policy_approved,
        "policy_id": version.policy_id,
        "terms": version.policy.terms if version.policy else None,
        "cancellation": {
            "full_refund_before_hours": 24,
            "grace_minutes": configuration.get("cancellation", {}).get(
                "grace_minutes", DEFAULT_CANCELLATION_GRACE_MINUTES
            ),
            "later_fee": "first_cancelled_saved_day_per_unit",
        },
        "late_rate_rule": "last_saved_daily_price",
        "items": items,
    }


def preview_cart(cart, lines):
    if not cart or not cart.start_date or not lines:
        return None
    try:
        return price_cart(cart, lines, current_operating_version(), timezone.now())
    except RentalSettingsUnavailable as error:
        return {"code": error.default_code, "detail": str(error.detail)}
    except ValidationError as error:
        return {"code": "invalid_rental_dates", "fields": error.detail}


def refresh_package_versions(lines, *, lock=False):
    packages = Package.objects.filter(
        pk__in={line.package_version.package_id for line in lines if line.package_version_id}
    )
    if lock:
        # Package writers lock the parent before locking affected models.
        list(packages.select_for_update().order_by("pk").values_list("pk", flat=True))
    current = {package.pk: package for package in packages.select_related("current_version")}
    for line in lines:
        if line.package_version_id:
            package = current[line.package_version.package_id]
            package.current_version.package = package
            line.package_version = package.current_version


def reviewed_values(preview):
    # Check freshness against agreement values. Availability is verified separately.
    reviewed = {
        key: value
        for key, value in preview.items()
        if key
        not in {
            "checked_at",
            "commercial_enabled",
            "items",
            "schema",
            "kind",
            "organization_name",
            "contact",
            "language",
        }
    }
    reviewed["items"] = [
        {
            key: value
            for key, value in item.items()
            if key not in {"availability", "verified_model_quantity"}
        }
        for item in preview["items"]
    ]
    return reviewed


def latest_cart_quote(cart):
    return (
        Quote.objects.filter(customer_id=cart.owner_id, cart=cart, revision=cart.revision)
        .annotate(booking_ref=F("confirmed_revision__booking_id"))
        .defer("agreement", "phone_lines")
        .order_by(F("booking_ref").desc(nulls_last=True), "-pk").first()
    )


def quote_reads(customer):
    successor = Quote.objects.filter(
        customer=customer, cart_id=OuterRef("cart_id"), revision=OuterRef("revision"),
    ).exclude(pk=OuterRef("pk")).filter(
        Q(pk__gt=OuterRef("pk")) | Q(confirmed_revision__isnull=False),
    )
    return Quote.objects.filter(customer=customer).annotate(
        booking_ref=F("confirmed_revision__booking_id"),
        superseded=Exists(successor),
        cart_changed=Q(cart__isnull=False) & ~Q(cart__revision=F("revision")),
    )


@transaction.atomic
def create_quote(actor, revision, agreement, *, renew_quote_id=None):
    actor = lock_cart_owner(actor)
    cart = find_cart(actor, "")
    if cart is None or cart.revision != revision:
        raise CartConflict(cart)
    if MergeIntent.objects.filter(account=actor, resolved_at=None).exists():
        raise CartConflict(cart, "Resolve the pending guest choices first.")

    existing = latest_cart_quote(cart)
    if renew_quote_id and not Quote.objects.filter(
        customer=actor, cart=cart, public_id=renew_quote_id,
    ).exists():
        raise CartConflict(cart)
    if existing and existing.booking_ref:
        return existing, False

    lines = list(cart.lines.select_related("model", "package_version__package"))
    refresh_package_versions(lines)
    if existing and existing.expires_at > timezone.now() and renew_quote_id != existing.public_id:
        # Resuming preserves the reviewed terms, but a quote never reserves stock.
        available_preview(cart, lines)
        return existing, False
    return save_quote(actor, actor, cart, lines, revision, agreement, previous=existing)


@transaction.atomic
def create_phone_quote(actor, customer_id, start_date, end_date, lines, agreement):
    lock_access(actor, "operations", owners=[customer_id])
    customer = get_object_or_404(User, pk=customer_id, is_active=True, is_banned=False)
    selection = Cart(start_date=start_date, end_date=end_date)
    choices = normalized_lines(selection, resolve_lines(lines, []))
    quote, _ = save_quote(customer, actor, selection, choices, 1, agreement, channel="phone")
    AuditEvent.objects.create(
        actor=actor, action="rental.phone_quote_created", object_ref=quote.public_id
    )
    return quote


def available_preview(selection, lines):
    version = current_operating_version()
    preview = price_cart(selection, lines, version, timezone.now())
    statuses = {item["availability"] for item in preview["items"]}
    if "unavailable" in statuses:
        raise QuoteConflict("capacity_unavailable", "Review unavailable choices.", preview)
    if "verification_unavailable" in statuses:
        raise QuoteConflict(
            "verification_unavailable", "Availability could not be verified.", preview
        )
    return version, preview


def save_quote(
    customer, author, selection, lines, revision, agreement, *, channel="cart", previous=None
):
    version, preview = available_preview(selection, lines)
    profile = Profile.objects.filter(user=customer).first()
    organization = agreement.get("organization_name") or getattr(profile, "organization_name", "")
    if agreement["kind"] == "organization" and not organization:
        raise ValidationError({"organization_name": "Enter the organization for this agreement."})
    contact = agreement.get("contact") or {
        "name": customer.get_full_name(),
        "phone": getattr(profile, "phone", ""),
        "email": customer.email,
    }
    created = timezone.now()
    saved_contact = {
        "kind": agreement["kind"],
        "organization_name": organization if agreement["kind"] == "organization" else None,
        "contact": contact,
    }
    if (
        previous and previous.expires_at > created
        and reviewed_values(previous.agreement) == reviewed_values(preview)
        and all(previous.agreement[key] == value for key, value in saved_contact.items())
    ):
        return previous, False
    phone_lines = []
    if channel == "phone":
        phone_lines = [
            {
                "id": str(line.public_id),
                "model_id": line.model_id,
                "package_version_id": line.package_version_id,
                "excluded_optional": line.excluded_optional,
                "quantity": line.quantity,
            }
            for line in lines
        ]
    return Quote.objects.create(
        customer=customer,
        author=author,
        channel=channel,
        cart=selection if channel == "cart" else None,
        revision=revision,
        created_at=created,
        expires_at=created + timedelta(seconds=settings.QUOTE_SECONDS),
        operating_version=version,
        policy=version.policy,
        currency=preview["currency"],
        currency_exponent=preview["currency_exponent"],
        rent_minor=int(preview["rent_minor"]),
        deposit_minor=int(preview["deposit_minor"]),
        phone_lines=phone_lines,
        agreement={
            **preview,
            "schema": 1,
            **saved_contact,
            "language": getattr(profile, "preferred_language", "") or "ar",
        },
    ), True
