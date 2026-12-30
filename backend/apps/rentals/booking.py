import re
from datetime import date, datetime, timedelta
from hashlib import sha256
from uuid import UUID

from django.contrib.postgres.expressions import ArraySubquery
from django.db import connection, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.db.models import OuterRef
from django.db.models.functions import JSONObject
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import APIException, NotAuthenticated, NotFound, ValidationError

from apps.accounts.access import has_grant, lock_access
from apps.accounts.operating import (
    CommercialOperationsDisabled,
    current_operating_version,
    lock_operating_state,
    rentals_open,
)
from apps.catalog.models import EquipmentModel, PackageVersion
from apps.notifications.services import record_result
from apps.wallet.ledger import lock_booking_wallet, post_booking_charge

from .calendar import RentalCalendar
from .cart import cart_lines
from .models import (
    Booking,
    BookingLine,
    CapacityDemand,
    Cart,
    CartLine,
    MergeIntent,
    OperationIntent,
    PriceSegment,
    Quote,
    RentalSlot,
    Revision,
)
from .quotes import (
    expand_lines,
    latest_cart_quote,
    price_cart,
    refresh_package_versions,
    reviewed_values,
)

BOOKING_KEY_PATTERN = r"[A-Za-z0-9_-]{1,128}\Z"


class BookingConflict(APIException):
    status_code = 409

    def __init__(self, code, detail, **fields):
        self.default_code = code
        super().__init__({"detail": detail})
        self.detail.update(fields)


def quote_changed(**fields):
    return BookingConflict("quote_changed", "Review a current quote before confirming.", **fields)


def quote_choices(quote):
    if quote.cart_id:
        cart = Cart.objects.select_for_update().get(pk=quote.cart_id, owner_id=quote.customer_id)
        return cart, cart_lines(cart)
    agreement = quote.agreement
    selection = Cart(
        start_date=date.fromisoformat(agreement["start_date"]),
        end_date=date.fromisoformat(agreement["end_date"]),
    )
    models = EquipmentModel.objects.in_bulk({row["model_id"] for row in quote.phone_lines} - {None})
    versions = PackageVersion.objects.select_related("package").in_bulk(
        {row["package_version_id"] for row in quote.phone_lines} - {None}
    )
    lines = [
        CartLine(
            public_id=values["id"],
            model=models.get(values["model_id"]),
            package_version=versions.get(values["package_version_id"]),
            quantity=values["quantity"],
            excluded_optional=values["excluded_optional"],
        )
        for values in quote.phone_lines
    ]
    return selection, lines


def lock_inventory(lines):
    refresh_package_versions(lines, lock=True)
    model_ids = {model_id for _, model_id, _, _, _ in expand_lines(lines)}
    lock_models(model_ids)


def lock_models(model_ids):
    models = EquipmentModel.objects.filter(pk__in=model_ids)
    sectors = set(models.values_list("category__sector_id", flat=True))
    if sectors:
        # Sector publication can hide a model without updating that model's row.
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM catalog_sector WHERE id = ANY(%s) ORDER BY id FOR SHARE",
                [sorted(sectors)],
            )
    list(models.select_for_update().order_by("pk").values_list("pk", flat=True))
    if models.exclude(category__sector_id__in=sectors).exists():
        raise quote_changed()


def verify_quote(quote, selection, lines, version, expected_revision):
    now = timezone.now()
    try:
        preview = price_cart(selection, lines, version, now)
    except ValidationError as error:
        raise quote_changed(fields=error.detail) from None

    if (
        quote.expires_at <= now
        or quote.revision != expected_revision
        or (quote.cart_id and selection.revision != quote.revision)
        or not quote.agreement["contact"]["phone"]
    ):
        raise quote_changed(preview=preview)
    unavailable = [item for item in preview["items"] if item["availability"] == "unavailable"]
    if unavailable:
        raise BookingConflict("capacity_unavailable", "An item is unavailable.", preview=preview)
    if any(item["availability"] == "verification_unavailable" for item in preview["items"]):
        raise BookingConflict(
            "verification_unavailable", "Availability could not be verified.", preview=preview
        )
    if reviewed_values(quote.agreement) != reviewed_values(preview):
        raise quote_changed(preview=preview)


def confirmed_agreement(snapshot, confirmed_at):
    # The clock starts on confirmation. Never mutate the quote the customer reviewed.
    rules = snapshot["cancellation"]
    if not rules.get("grace_minutes"):
        return snapshot
    deadline = min(
        confirmed_at + timedelta(minutes=rules["grace_minutes"]),
        datetime.fromisoformat(snapshot["pickup_starts_at"]),
    )
    return dict(snapshot, cancellation=dict(rules, grace_ends_at=deadline.isoformat()))


def record_booking(quote, version):
    start = date.fromisoformat(quote.agreement["start_date"])
    calendar = RentalCalendar.from_configuration(version.configuration)
    booking = Booking.objects.create(
        customer_id=quote.customer_id, no_show_at=calendar.instant(start, calendar.closes)
    )
    snapshot = confirmed_agreement(quote.agreement, booking.created_at)
    revision = Revision.objects.create(
        booking=booking,
        sequence=1,
        quote=quote,
        pickup_at=datetime.fromisoformat(snapshot["pickup_starts_at"]),
        due_at=datetime.fromisoformat(snapshot["return_due_at"]),
        operating_version=version,
        policy_id=version.policy_id,
        currency=quote.currency,
        currency_exponent=quote.currency_exponent,
        rent_minor=quote.rent_minor,
        deposit_minor=quote.deposit_minor,
        agreement=snapshot,
    )
    segments = record_lines(revision)
    booking.current_revision = revision
    booking.save(update_fields=["current_revision"])
    return revision, segments


def record_lines(revision):
    booking, items = revision.booking, revision.agreement["items"]
    lines = BookingLine.objects.bulk_create(
        BookingLine(
            revision=revision,
            model_id=item["model_id"],
            quantity=item["quantity"],
            package=item["package"] or "",
            package_version=item["package_version"],
            essential=item["essential"],
            rent_minor=int(item["rent_minor"]),
            deposit_minor=int(item["deposit_minor"]),
        )
        for item in items
    )
    CapacityDemand.objects.bulk_create(
        CapacityDemand(
            booking=booking,
            line_key=line.line_key,
            model_id=line.model_id,
            quantity=line.quantity,
            period=DateTimeTZRange(
                revision.pickup_at, datetime.fromisoformat(item["occupancy_ends_at"]), "[)"
            ),
        )
        for line, item in zip(lines, items, strict=True)
    )
    slots = RentalSlot.objects.bulk_create(
        RentalSlot(
            booking=booking, line_key=line.line_key, ordinal=ordinal,
            deposit_minor=line.deposit_minor // line.quantity,
        )
        for line in lines
        for ordinal in range(1, line.quantity + 1)
    )
    details = {line.line_key: (line, item) for line, item in zip(lines, items, strict=True)}
    return PriceSegment.objects.bulk_create(
        PriceSegment(
            line=details[slot.line_key][0],
            slot=slot,
            start_date=date.fromisoformat(revision.agreement["start_date"]),
            end_date=date.fromisoformat(revision.agreement["end_date"]),
            daily_minor=int(details[slot.line_key][1]["daily_minor"]),
            price_version=details[slot.line_key][1]["price_version"],
        )
        for slot in slots
    )


def require_phone(actor):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT phone FROM accounts_profile WHERE user_id = %s FOR SHARE", [actor.pk]
        )
        contact = cursor.fetchone()
    if not contact or not contact[0]:
        raise BookingConflict("phone_required", "Complete the account phone before confirming.")


@transaction.atomic
def confirm_booking(actor, quote_id, revision, key):
    if not actor.is_authenticated:
        raise NotAuthenticated()
    if not isinstance(key, str) or not re.fullmatch(BOOKING_KEY_PATTERN, key):
        raise ValidationError({"Idempotency-Key": "Enter a key using letters, digits, - or _."})
    if not isinstance(quote_id, UUID) or type(revision) is not int or not 0 <= revision < 2**63:
        raise ValidationError({"quote_id": "Provide a valid quote ID and revision."})

    digest = sha256(f"{quote_id}:{revision}".encode("ascii")).hexdigest()
    intent, created = OperationIntent.objects.get_or_create(
        actor=actor,
        action=OperationIntent.Action.BOOKING_CONFIRM,
        key=key,
        defaults={"payload_digest": digest},
    )
    lock_access(actor)
    if not created:
        if intent.payload_digest != digest:
            raise BookingConflict("idempotency_conflict", "This key belongs to another request.")
        return booking_result(actor, key), False

    quotes = Quote.objects.filter(customer=actor, public_id=quote_id)
    if not quotes.exists():
        raise NotFound()
    if not rentals_open(current_operating_version()):
        raise CommercialOperationsDisabled()
    version = lock_operating_state()
    if not rentals_open(version):
        raise CommercialOperationsDisabled()
    quote = quotes.select_for_update().get()
    if Revision.objects.filter(quote=quote).exists():
        raise BookingConflict("quote_consumed", "This quote has already been confirmed.")
    require_phone(actor)
    selection, lines = quote_choices(quote)
    if quote.cart_id and (
        selection.revision != quote.revision
        or latest_cart_quote(selection).pk != quote.pk
        or MergeIntent.objects.filter(account=actor, resolved_at=None).exists()
    ):
        raise quote_changed()
    lock_inventory(lines)
    # A wallet wait can outlast the quote or pickup window.
    wallet = lock_booking_wallet(actor) if quote.rent_minor or quote.deposit_minor else None
    verify_quote(quote, selection, lines, version, revision)
    result, segments = record_booking(quote, version)
    post_booking_charge(wallet, actor, result, segments)
    if quote.cart_id:
        selection.lines.all().delete()
        selection.start_date = selection.end_date = None
        selection.revision += 1
        selection.save(update_fields=["start_date", "end_date", "revision"])
    record_result("booking.confirmed", result.booking_id, actor.pk)
    intent.result = result
    intent.save(update_fields=["result"])
    return result, True


def with_booking_details(revisions):
    lines = BookingLine.objects.filter(revision=OuterRef("pk")).order_by("pk")
    refs = JSONObject(
        line_key="line_key", model_id="model_id", quantity="quantity", essential="essential"
    )
    return (
        revisions.select_related("booking", "quote", "change")
        .defer("quote__agreement", "quote__phone_lines", "change__requested")
        .annotate(line_refs=ArraySubquery(lines.values(refs=refs)))
    )


def booking_result(actor, key, action=OperationIntent.Action.BOOKING_CONFIRM):
    results = with_booking_details(Revision.objects.all())
    if action == OperationIntent.Action.COMPANY_INABILITY:
        if not has_grant(actor, "operations"):
            raise NotFound()
    else:
        results = results.filter(booking__customer=actor)
    return get_object_or_404(
        results, operationintent__actor=actor,
        operationintent__action=action, operationintent__key=key,
    )
