"""Guest and account carts, merging and quotes, and the worker that expires old carts."""

import argparse
import concurrent.futures
import json
import statistics
import subprocess
import tempfile
import time
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from scenario_catalog import matches_example, resolve, seed_benchmark_catalog
from scenario_harness import BACKEND, Client, run, wait_until


def seed_scenario(manager):
    from django.utils import timezone

    from apps.accounts.models import User
    from apps.accounts.operating import publish_operating_version
    from apps.catalog.models import Brand, Category, EquipmentModel, Package, Sector
    from apps.rentals.calendar import RentalCalendar
    from apps.rentals.management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY
    from apps.rentals.models import Unit

    configuration = {"calendar": DEMO_CALENDAR, "currency": DEMO_CURRENCY}
    publish_operating_version(
        manager, configuration, terms={"en": "Illustrative rental terms", "ar": "شروط تجريبية"}
    )
    labels = {"en": "Scenario", "ar": "تجربة"}
    sector = Sector.objects.create(slug="scenario", labels=labels, published=True)
    category = Category.objects.create(sector=sector, slug="cameras", labels=labels)
    brand = Brand.objects.create(slug="scenario", labels=labels)
    equipment = []
    for slug in ("alpha-7", "alpha-70"):
        model = EquipmentModel.objects.create(
            category=category,
            brand=brand,
            sku=slug.upper(),
            sku_key=slug,
            slug=slug,
            names=labels,
            status="published",
        )
        model.prices.create(version=1, daily_minor=100, deposit_minor=500)
        equipment.append(model)
    package = Package.objects.create(slug="photo-kit", status="published")
    version = package.versions.create(version=1, labels=labels)
    version.components.create(model=equipment[0], quantity=1, essential=True)
    version.components.create(model=equipment[1], quantity=2, essential=False)
    package.current_version = version
    package.save(update_fields=["current_version"])
    for suffix in ("1", "2"):
        Unit.objects.create(model=equipment[0], asset_no=f"TEST-ALPHA-{suffix}")

    calendar = RentalCalendar.from_configuration(configuration)
    tomorrow = timezone.now().astimezone(calendar.zone).date() + timedelta(days=1)
    days = [tomorrow + timedelta(days=offset) for offset in range(14)]
    first, second = [day for day in days if calendar.is_open(day)][:2]
    customer = User.objects.get(username="fixture5")
    other = User.objects.get(username="fixture7")
    return customer, other, first, second


def curl_request(request, variables, jar):
    command = [
        "curl",
        "--disable",
        "-sS",
        "--max-time",
        "10",
        "-w",
        "\n%{http_code}",
        "-b",
        str(jar),
        "-c",
        str(jar),
        "-X",
        request["method"],
    ]
    if request["auth"]["type"] == "bearer":
        token = resolve(request["auth"]["bearer"][0]["value"], variables)
        command.extend(["-H", f"Authorization: Bearer {token}"])
    for header in request["header"]:
        command.extend(["-H", f"{header['key']}: {resolve(header['value'], variables)}"])
    payload = None
    if "body" in request:
        command += ["--data-binary", "@-"]
        payload = resolve(request["body"]["raw"], variables).encode()
    result = subprocess.run(
        [*command, resolve(request["url"], variables)], input=payload, capture_output=True
    )
    if result.returncode:
        raise RuntimeError(f"curl exited with {result.returncode} during the cart exercise.")
    content, code = result.stdout.rsplit(b"\n", 1)
    return int(code), json.loads(content)


def verify_postman(proxy_port, customer, other, first, second, check):
    from secrets import token_urlsafe

    from rest_framework_simplejwt.tokens import AccessToken

    from apps.rentals.models import Allocation, CapacityDemand, Cart, Quote, Unit

    password = token_urlsafe(30)
    customer.set_password(password)
    customer.save(update_fields=["password"])
    variables = {
        "base_url": f"http://127.0.0.1:{proxy_port}",
        "customer_token": str(AccessToken.for_user(customer)),
        "other_customer_token": str(AccessToken.for_user(other)),
        "cart_customer_email": customer.email,
        "cart_customer_password": password,
        "cart_account_date": first,
        "cart_guest_date": second,
    }
    collection = BACKEND.parent / "postman" / "Rentiva.postman_collection.json"
    folder = next(
        item
        for item in json.loads(collection.read_text())["item"]
        if item["name"].startswith("Slice 03 ")
    )
    with tempfile.TemporaryDirectory(prefix="rentiva-cart-http-") as scratch:
        jar = Path(scratch) / "browser.txt"
        for item in folder["item"]:
            title = item["name"]
            code, data = curl_request(item["request"], variables, jar)
            example = item["response"][0]
            check(title, code, example["code"])
            check(
                f"{title} response fields",
                matches_example(data, json.loads(example["body"])),
                True,
            )
            number = title.split(" ", 1)[0]
            if number == "05":
                variables["csrf_token"] = data["csrfToken"]
            elif number == "07":
                variables["customer_token"] = data["access"]
            elif number == "08":
                guest = data["merges"][0]
                variables.update(
                    cart_revision=data["revision"],
                    account_line_id=data["lines"][0]["id"],
                    merge_id=guest["id"],
                    guest_line_id=guest["guest"]["lines"][0]["id"],
                )
                check(
                    "Conflicting dates are both preserved",
                    guest["guest"]["start_date"],
                    str(second),
                )
            elif number == "11":
                variables["cart_revision"] = data["revision"]
            elif number == "12":
                variables["quote_id"] = data["quote_id"]
                check("Quote remains non-binding", data["agreement"]["commercial_enabled"], False)
            elif number == "15":
                check(
                    "Rejected quantity leaves the saved cart revision intact",
                    Cart.objects.get(owner=customer).revision,
                    variables["cart_revision"],
                )
                # Availability can change after the cart is saved. The quote
                # must check today's stock even without a new cart revision.
                changed = Unit.objects.filter(asset_no="TEST-ALPHA-2").update(
                    physical_state=Unit.State.MAINTENANCE
                )
                check("One fixture unit became unavailable before quoting", changed, 1)
    check("Exactly one quote survives", Quote.objects.filter(customer=customer).count(), 1)
    check("No demand was reserved", CapacityDemand.objects.exists(), False)
    check("No unit was allocated", Allocation.objects.exists(), False)


def verify_worker(check):
    from django.utils import timezone

    from apps.rentals.cart import digest
    from apps.rentals.models import Cart
    from apps.rentals.tasks import cleanup_guest_carts

    now = timezone.now()
    expired = Cart.objects.create(
        guest_digest=digest("expired"), expires_at=now - timedelta(days=1)
    )
    valid = Cart.objects.create(guest_digest=digest("valid"), expires_at=now + timedelta(days=1))
    cleanup_guest_carts.delay()
    wait_until(lambda: not Cart.objects.filter(pk=expired.pk).exists())
    check("Worker deleted expired guest cart", Cart.objects.filter(pk=expired.pk).exists(), False)
    check("Worker preserved valid guest cart", Cart.objects.filter(pk=valid.pk).exists(), True)


def seed_capacity_benchmark(first):
    from django.db.backends.postgresql.psycopg_any import DateTimeTZRange

    from apps.accounts.models import User
    from apps.accounts.operating import current_operating_version
    from apps.catalog.models import EquipmentModel
    from apps.rentals.calendar import RentalCalendar
    from apps.rentals.models import Booking, CapacityDemand

    seed_benchmark_catalog()
    models = list(
        EquipmentModel.objects.filter(slug__startswith="bench-")
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    calendar = RentalCalendar.from_configuration(current_operating_version().configuration)
    start = calendar.instant(first, calendar.pickup_start)
    customer = User.objects.create(
        username="capacity-fixture", email="capacity-fixture@example.test"
    )
    # Outside the range of real numbers. Random ones would repeat inside one batch.
    bookings = Booking.objects.bulk_create(
        Booking(customer=customer, number=f"RN-{index:06d}") for index in range(5000)
    )
    CapacityDemand.objects.bulk_create(
        CapacityDemand(
            model_id=models[number % 300],
            booking=booking,
            line_key=uuid4(),
            quantity=1,
            period=DateTimeTZRange(
                start + timedelta(days=number // 300),
                start + timedelta(days=2 + number // 300),
                "[)",
            ),
        )
        for number, booking in enumerate(bookings)
    )
    return CapacityDemand.objects.filter(
        model_id=models[0],
        active=True,
        period__overlap=DateTimeTZRange(start, start + timedelta(days=1), "[)"),
    ).explain(analyze=True)


def benchmark(web_port, first, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import User

    report["fixture"]["catalog_benchmark"] = {
        "sectors": 3,
        "categories": 30,
        "models": 300,
        "units": 1500,
        "packages": 30,
        "active_capacity_demands": 5000,
    }
    report["capacity_index_explain"] = seed_capacity_benchmark(first)
    query = f"?start_date={first}&end_date={first}"
    for route, path, target in (
        ("dated-list", "/api/v1/catalog/" + query + "&q=fixture", 400),
        ("dated-detail", "/api/v1/catalog/bench-0/" + query, 800),
        ("quote", "/api/v1/cart/quote/", 800),
    ):
        for concurrency in (1, 5):
            offset = 40 + 12 * len(report["benchmarks"])
            users = User.objects.filter(
                username__in=[f"fixture{number}" for number in range(offset, offset + 12)]
            ).order_by("pk")
            clients = [
                Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(user)))
                for user in users
            ]
            if route == "quote":
                for client in clients:
                    code, _, _ = client.request(
                        "PATCH",
                        "/api/v1/cart/",
                        {
                            "revision": 0,
                            "start_date": str(first),
                            "end_date": str(first),
                            "lines": [{"model": "bench-0", "quantity": 1}],
                        },
                    )
                    if code != 200:
                        raise AssertionError(f"Quote benchmark cart setup returned {code}.")

            def measure(number, clients=clients, path=path, route=route):
                client = clients[number % len(clients)]
                start = time.perf_counter()
                if route == "quote":
                    code, _, _ = client.request(
                        "POST", path, {"revision": 1, "agreement": {"kind": "personal"}}
                    )
                else:
                    code, _, _ = client.request("GET", path)
                expected = 201 if route == "quote" else 200
                if code != expected:
                    raise AssertionError(f"{route} benchmark returned {code}.")
                return (time.perf_counter() - start) * 1000

            for number in range(20):
                measure(number)
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                samples = sorted(pool.map(measure, range(20, 120)))
            report["benchmarks"].append(
                {
                    "route": route,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": 100,
                    "p50_ms": round(statistics.median(samples), 2),
                    "p95_ms": round(samples[94], 2),
                    "target_p95_ms": target,
                }
            )
            if samples[94] > target:
                raise AssertionError(f"{route} exceeded the reviewed {target} ms p95.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    customer, other, first, second = seed_scenario(manager)
    verify_postman(proxy_port, customer, other, first, second, check)
    verify_worker(check)
    report["benchmarks_skipped"] = functional_only
    if not functional_only:
        benchmark(web_port, first, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    options = parser.parse_args()
    run(
        options.output.resolve(),
        functional_only=options.functional_only,
        scenario=scenario,
        name="cart_and_quote",
    )
