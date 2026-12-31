"""Exercise isolated booking confirmation via Postman, Nginx and real PostgreSQL."""

import argparse
import json
import os
import statistics
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path
from time import perf_counter
from zoneinfo import ZoneInfo

from scenario_catalog import matches_example, seed_benchmark_catalog
from scenario_harness import BACKEND, Client, run, wait_until
from scenario_topups import curl, seed_large_ledger


def verify_postman(port, manager, owner, other, operations, finance, equipment, check):
    from django.utils import timezone
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.catalog.services import publish_price
    from apps.files.models import FileObject
    from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate
    from apps.rentals.models import Unit
    from apps.rentals.services import update_unit
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.services import approve_topup, match_transfer, submit_topup
    from apps.wallet.test_fixtures import match_values, upload_proof

    variables = {
        "base_url": f"http://127.0.0.1:{port}",
        "customer_token": str(AccessToken.for_user(owner)),
        "other_customer_token": str(AccessToken.for_user(other)),
        "booking_operations_token": str(AccessToken.for_user(operations)),
        "booking_customer_id": str(owner.pk),
        "booking_day": str(next_rental_day()),
        "booking_model": equipment.slug,
        "booking_cart_key": "booking-cart-example",
        "booking_phone_key": "booking-phone-example",
        "booking_stale_key": "booking-stale-example",
        "booking_reused_quote_key": "booking-reused-quote-example",
    }
    collection = BACKEND.parent / "postman" / "Rentiva.postman_collection.json"
    folder = next(
        item
        for item in json.loads(collection.read_text())["item"]
        if item["name"].startswith("Slice 05 ")
    )
    for number, item in enumerate(folder["item"], start=1):
        if number in (8, 16):
            set_booking_gate(manager, True)
        if number == 9:
            proof = upload_proof(owner, text="Synthetic booking funds")
            wait_until(
                lambda pk=proof.pk: FileObject.objects.get(pk=pk).state == FileObject.State.READY
            )
            topup, _ = submit_topup(owner, proof.public_id, 5000, "0500001")
            values = match_values("0500001", 5000)
            values["transferred_on"] = timezone.now().astimezone(ZoneInfo("Asia/Gaza")).date()
            match_transfer(finance, topup.public_id, **values)
            approve_topup(finance, topup.public_id, topup.reviews.first().public_id)
            check(
                "funding from a worker-verified synthetic transfer", topup.wallet.entries.count(), 1
            )
        if number == 10:
            set_booking_gate(manager, False)
        if number == 18:
            publish_price(manager, equipment.pk, 250, 900)
        if number == 21:
            unit = equipment.units.order_by("pk").last()
            update_unit(operations, unit.pk, {"physical_state": Unit.State.MAINTENANCE})

        status, response, headers = curl(item["request"], variables)
        expected = item["response"][0]
        check(item["name"], status, expected["code"])
        check(
            f"{number:02} result fields",
            matches_example(response, json.loads(expected["body"])),
            True,
        )
        check(f"{number:02} avoids shared caching", b"no-store" in headers.lower(), True)
        if number == 1:
            variables["booking_phone_quote"] = response["quote_id"]
        if number == 6:
            variables.update(
                booking_cart_quote=response["quote_id"],
                booking_cart_revision=str(response["revision"]),
            )
        if number == 9:
            variables["booking_id"] = response["booking_id"]
        if number in (10, 11, 12):
            check("committed cart booking ID", response["booking_id"], variables["booking_id"])
        if number == 17:
            variables["booking_stale_quote"] = response["quote_id"]
        if number == 21:
            update_unit(operations, unit.pk, {"physical_state": Unit.State.READY})
    reconcile_wallet(topup.wallet_id)
    return variables["booking_id"]


def verify_redis_outage(port, owner, operations, equipment, check):
    from redis import Redis
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.notifications.models import Delivery, Notification
    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.quotes import create_phone_quote
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import Hold, LedgerEntry, Wallet

    day = next_rental_day()
    quote = create_phone_quote(
        operations,
        owner.pk,
        day,
        day,
        [{"model": equipment.slug, "quantity": 1}],
        {"kind": "personal"},
    )
    Redis.from_url(os.environ["REDIS_URL"]).shutdown(nosave=True)
    client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(owner)))
    check("readiness with Redis stopped", client.request("GET", "/api/ready/")[0], 200)
    check("dependency health with Redis stopped", client.request("GET", "/api/health/")[0], 503)
    body = {"quote_id": str(quote.public_id), "revision": quote.revision}
    headers = {"Idempotency-Key": "booking-redis-outage"}
    status, result, _ = client.request("POST", "/api/v1/bookings/", body, headers=headers)
    check("confirm booking with Redis stopped", status, 201)
    booking_id = result["booking_id"]
    status, result, _ = client.request("POST", "/api/v1/bookings/", body, headers=headers)
    check("replay with Redis stopped", status, 200)
    check("replay returns same booking", result["booking_id"], booking_id)
    wallet = Wallet.objects.get(owner=owner)
    check(
        "one charge",
        wallet.entries.filter(kind=LedgerEntry.Kind.RENT, operation_ref=booking_id).count(),
        1,
    )
    check("one deposit", Hold.objects.filter(wallet=wallet, subject_ref=booking_id).count(), 1)
    notices = Notification.objects.filter(
        recipient=owner, event__resource_ref=booking_id, event__kind="booking.confirmed"
    )
    check("one inbox record", notices.count(), 1)
    check(
        "one pending email",
        Delivery.objects.filter(notification__in=notices, state=Delivery.State.PENDING).count(),
        1,
    )
    reconcile_wallet(wallet.pk)


def seed_booking_history(customer, template, models, first):
    from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
    from django.utils import timezone

    from apps.rentals.models import Booking, CapacityDemand, Quote, Revision

    now = timezone.now()
    quotes = Quote.objects.bulk_create(
        Quote(
            customer=customer,
            author=customer,
            channel="phone",
            revision=1,
            created_at=now,
            expires_at=now,
            operating_version_id=template.operating_version_id,
            policy_id=template.policy_id,
            currency="USD",
            currency_exponent=2,
            rent_minor=template.rent_minor,
            deposit_minor=template.deposit_minor,
            agreement=template.agreement,
        )
        for _ in range(5000)
    )
    # Outside the range of real numbers. Random ones would repeat inside one batch.
    bookings = Booking.objects.bulk_create(
        Booking(customer=customer, number=f"RN-{index:06d}") for index in range(len(quotes))
    )
    start = datetime.fromisoformat(template.agreement["pickup_starts_at"])
    due = datetime.fromisoformat(template.agreement["return_due_at"])
    revisions = Revision.objects.bulk_create(
        Revision(
            booking=booking,
            quote=quote,
            sequence=1,
            pickup_at=start,
            due_at=due,
            operating_version_id=template.operating_version_id,
            policy_id=template.policy_id,
            currency="USD",
            currency_exponent=2,
            rent_minor=template.rent_minor,
            deposit_minor=template.deposit_minor,
            agreement=template.agreement,
        )
        for booking, quote in zip(bookings, quotes, strict=True)
    )
    for booking, revision in zip(bookings, revisions, strict=True):
        booking.current_revision = revision
    Booking.objects.bulk_update(bookings, ["current_revision"], batch_size=500)
    from uuid import uuid4

    offset = first - start.date()
    CapacityDemand.objects.bulk_create(
        CapacityDemand(
            booking=booking,
            model=models[number % len(models)],
            line_key=uuid4(),
            quantity=1,
            period=DateTimeTZRange(
                start + offset + timedelta(days=number // 300),
                start + offset + timedelta(days=2 + number // 300),
                "[)",
            ),
        )
        for number, booking in enumerate(bookings)
    )


def benchmark(port, owner, finance, operations, booking_id, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import fund_wallet, next_rental_day
    from apps.rentals.models import Revision
    from apps.rentals.quotes import create_phone_quote

    seed_benchmark_catalog()
    history_owner = User.objects.get(username="fixture39")
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    template = Revision.objects.select_related("quote").get(booking_id=booking_id).quote
    seed_booking_history(history_owner, template, models, next_rental_day(12))
    report["fixture"].update(
        booking_history=5000,
        benchmark_models=len(models),
        benchmark_units=1500,
        large_wallet_ledger_entries=seed_large_ledger(history_owner, finance),
    )
    customers = list(User.objects.filter(pk__gte=100).order_by("pk")[:240])
    Profile.objects.filter(user__in=customers).update(phone="+970599000000")
    day = next_rental_day()
    attempts = []
    for index, (customer, equipment) in enumerate(zip(customers, models[:240], strict=True)):
        fund_wallet(customer, finance, 2000)
        quote = create_phone_quote(
            operations,
            customer.pk,
            day,
            day,
            [{"model": equipment.slug, "quantity": 1}],
            {"kind": "personal"},
        )
        attempts.append((str(AccessToken.for_user(customer)), quote, f"bench-{index}"))

    base = f"http://127.0.0.1:{port}"
    routes = (
        ("booking_list", "/api/v1/bookings/", str(AccessToken.for_user(history_owner)), 250),
        (
            "booking_detail",
            f"/api/v1/bookings/{booking_id}/",
            str(AccessToken.for_user(owner)),
            250,
        ),
        ("confirmation", None, None, 1000),
    )
    for name, path, token, target in routes:
        for concurrency in (1, 5):
            offset = 0 if concurrency == 1 else 120

            def measure(index, path=path, token=token, offset=offset, name=name):
                if path:
                    client = Client(base, token)
                    start = perf_counter()
                    actual = client.request("GET", path)[0]
                    expected = 200
                else:
                    access, quote, key = attempts[offset + index]
                    client = Client(base, access)
                    start = perf_counter()
                    actual = client.request(
                        "POST",
                        "/api/v1/bookings/",
                        {"quote_id": str(quote.public_id), "revision": quote.revision},
                        headers={"Idempotency-Key": key},
                    )[0]
                    expected = 201
                if actual != expected:
                    raise AssertionError(f"{name} benchmark returned HTTP {actual}.")
                return (perf_counter() - start) * 1000

            for index in range(20):
                measure(index)
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                samples = sorted(pool.map(measure, range(20, 120)))
            report["benchmarks"].append(
                {
                    "route": name,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": 100,
                    "p50_ms": round(statistics.median(samples), 2),
                    "p95_ms": round(samples[94], 2),
                    "target_p95_ms": target,
                }
            )
            if samples[94] > target:
                raise AssertionError(f"{name} exceeded the approved {target} ms p95 target.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from apps.accounts.models import Profile, StaffAccess, User
    from apps.rentals.booking_fixtures import set_booking_gate
    from apps.rentals.models import Unit
    from apps.rentals.test_capacity import make_model

    owner, other, operations, finance = [
        User.objects.get(username=f"fixture{number}") for number in (5, 7, 9, 11)
    ]
    Profile.objects.filter(user=owner).update(phone="+970599000000", organization_name="Studio")
    StaffAccess.objects.filter(user=operations).update(grants=["operations"])
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    equipment = make_model()
    Unit.objects.bulk_create(Unit(model=equipment, asset_no=f"booking-{n}") for n in range(3))
    set_booking_gate(manager, False)
    booking_id = verify_postman(
        proxy_port, manager, owner, other, operations, finance, equipment, check
    )
    report["benchmarks_skipped"] = functional_only
    if not functional_only:
        benchmark(web_port, owner, finance, operations, booking_id, report)
    verify_redis_outage(proxy_port, owner, operations, equipment, check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    options = parser.parse_args()
    os.environ["DEMO_MODE"] = "true"
    run(
        options.output.resolve(),
        functional_only=options.functional_only,
        scenario=scenario,
        name="booking",
    )
