"""Exercise reviewed booking changes and the no-show worker in a disposable stack."""

import argparse
import gc
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import median
from time import perf_counter

from scenario_booking import seed_booking_history
from scenario_catalog import matches_example, seed_benchmark_catalog
from scenario_harness import BACKEND, Client, run, wait_until
from scenario_topups import curl, seed_large_ledger


def fixture_booking(actor, operations, model, day, key, quantity=1):
    from apps.rentals.booking import confirm_booking
    from apps.rentals.quotes import create_phone_quote

    quote = create_phone_quote(
        operations,
        actor.pk,
        day,
        day,
        [{"model": model.slug, "quantity": quantity}],
        {"kind": "personal"},
    )
    revision, _ = confirm_booking(actor, quote.public_id, quote.revision, key)
    return revision


def verify_postman(port, owner, other, operations, manager, initial, unable, check):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate

    variables = {
        "base_url": f"http://127.0.0.1:{port}",
        "customer_token": str(AccessToken.for_user(owner)),
        "other_customer_token": str(AccessToken.for_user(other)),
        "booking_operations_token": str(AccessToken.for_user(operations)),
        "change_booking_id": str(initial.booking_id),
        "change_company_booking_id": str(unable.booking_id),
        "change_company_line_key": str(unable.lines.get().line_key),
        "change_copy_day": str(next_rental_day(9)),
        "change_commit_key": "booking-changes-change-example",
        "change_other_key": "booking-changes-other-example",
        "change_increase_key": "booking-changes-increase-example",
        "change_inability_key": "booking-changes-inability-example",
    }
    collection = BACKEND.parent / "postman" / "Rentiva.postman_collection.json"
    folder = next(
        item
        for item in json.loads(collection.read_text())["item"]
        if item["name"].startswith("Slice 06 ")
    )
    for number, item in enumerate(folder["item"], start=1):
        if number in (3, 11):
            set_booking_gate(manager, False)
        if number in (7, 13):
            set_booking_gate(manager, True)
        status, response, headers = curl(item["request"], variables)
        expected = item["response"][0]
        check(item["name"], status, expected["code"])
        check(f"{number:02} example", matches_example(response, json.loads(expected["body"])), True)
        check(f"{number:02} no shared caching", b"no-store" in headers.lower(), True)
        if number == 1:
            variables["change_line_key"] = response["lines"][0]["line_key"]
        if number == 2:
            variables["change_preview_id"] = response["preview_id"]
            returns = sorted(
                int(part["rent_refund_minor"]) for part in response["difference"]["sources"]
            )
            check("refund splits across original sources", returns, [80, 120])
        if number == 7:
            variables["change_increase_preview"] = response["preview_id"]
        if number == 12:
            check(
                "staff result excludes funding-source details",
                "sources" in response["difference"],
                False,
            )


def verify_worker(owner, operations, item, check):
    from django.utils import timezone

    from apps.notifications.models import Event
    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.models import Booking, CapacityDemand
    from apps.rentals.tasks import close_booking_no_show, scan_booking_no_shows
    from apps.wallet.models import LedgerEntry

    revision = fixture_booking(owner, operations, item, next_rental_day(12), "no-show-fixture")
    booking = revision.booking
    check("saved no-show deadline is after pickup", booking.no_show_at > revision.pickup_at, True)
    # Advance only the disposable row's due marker, so the real worker can run now.
    Booking.objects.filter(pk=booking.pk).update(no_show_at=timezone.now())
    scan = scan_booking_no_shows.delay()
    scan.get(timeout=20)
    scan.forget()
    wait_until(lambda: Booking.objects.get(pk=booking.pk).state == Booking.State.NO_SHOW)
    duplicate = close_booking_no_show.delay(str(booking.pk), revision.sequence)
    check("worker rejects duplicate no-show", duplicate.get(timeout=20), False)
    duplicate.forget()
    check(
        "no-show clears capacity",
        CapacityDemand.objects.filter(booking=booking, active=True).count(),
        0,
    )
    event = Event.objects.get(kind="booking.no_show", resource_ref=booking.pk)
    entries = LedgerEntry.objects.filter(operation_ref=event.occurrence_ref, actor__isnull=True)
    check("exactly one deposit release", entries.filter(kind=LedgerEntry.Kind.RELEASE).count(), 1)


def benchmark(port, ops, finance, initial, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import fund_wallet, next_rental_day

    seed_benchmark_catalog()
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    day = next_rental_day(6)
    history_owner = User.objects.get(username="fixture100")
    seed_booking_history(history_owner, initial.quote, models, initial.pickup_at.date())
    ledger_entries = seed_large_ledger(history_owner, finance)
    report["fixture"].update(
        models=300, units=1500, historical_bookings=5000, ledger_entries=ledger_entries
    )

    cases = []
    for index, model in enumerate(models[:240]):
        actor = User.objects.get(username=f"fixture{index + 200}")
        Profile.objects.filter(user=actor).update(phone="+970599000000")
        fund_wallet(actor, finance, 3000)
        booking = fixture_booking(actor, ops, model, day, f"benchmark-{index}")
        client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(actor)))
        cases.append((client, booking.booking_id))

    def measure(case):
        client, booking_id = case
        path = f"/api/v1/bookings/{booking_id}/"
        start = perf_counter()
        status, preview, _ = client.request(
            "POST", path + "preview/", {"revision": 1, "action": "cancel"}
        )
        if status != 200:
            raise AssertionError(f"Benchmark preview returned HTTP {status}.")
        preview_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        status, _, _ = client.request(
            "POST",
            path + "changes/",
            {"preview_id": preview["preview_id"]},
            headers={"Idempotency-Key": "benchmark"},
        )
        if status != 201:
            raise AssertionError(f"Benchmark returned HTTP {status}.")
        return preview_ms, (perf_counter() - start) * 1000

    for concurrency, start in ((1, 0), (5, 120)):
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(measure, cases[start : start + 20]))
            samples = list(pool.map(measure, cases[start + 20 : start + 120]))
        for index, (route, target) in enumerate(
            (("preview cancellation", 800), ("commit cancellation", 1000))
        ):
            times = sorted(sample[index] for sample in samples)
            report["benchmarks"].append(
                {
                    "route": route,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": len(times),
                    "p50_ms": round(median(times), 2),
                    "p95_ms": round(times[94], 2),
                    "target_p95_ms": target,
                }
            )
            if times[94] > target:
                raise AssertionError(f"{route} missed the {target} ms p95 target.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from apps.accounts.models import Profile, StaffAccess, User
    from apps.rentals.booking_fixtures import fund_wallet, next_rental_day, set_booking_gate
    from apps.rentals.models import Unit
    from apps.rentals.test_capacity import make_model
    from apps.wallet.ledger import reconcile_wallet

    owner, other, operations, finance = (
        User.objects.get(username=f"fixture{number}") for number in (5, 7, 9, 11)
    )
    Profile.objects.filter(user__in=[owner, other]).update(phone="+970599000000")
    StaffAccess.objects.filter(user=operations).update(grants=["operations"])
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    item = make_model()
    Unit.objects.bulk_create(Unit(model=item, asset_no=f"booking-changes-{n}") for n in range(3))
    set_booking_gate(manager, True)
    wallet = fund_wallet(owner, finance, 320)
    fund_wallet(owner, finance, 2200)
    other_wallet = fund_wallet(other, finance, 1100)
    initial = fixture_booking(owner, operations, item, next_rental_day(), "initial", quantity=2)
    unable = fixture_booking(other, operations, item, next_rental_day(7), "unable")
    verify_postman(proxy_port, owner, other, operations, manager, initial, unable, check)
    try:
        verify_worker(owner, operations, item, check)
    finally:
        # Finalize Celery's result promise cycles while their broker is still running.
        gc.collect()
    reconcile_wallet(wallet.pk)
    reconcile_wallet(other_wallet.pk)
    if not functional_only:
        benchmark(web_port, operations, finance, initial, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ["DEMO_MODE"] = "true"
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        scenario=scenario,
        name="booking_changes",
    )
