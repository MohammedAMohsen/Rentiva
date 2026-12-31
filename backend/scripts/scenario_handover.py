"""Exercise operations through Postman, the proxy and a real worker."""

import argparse
import gc
import json
import os
from concurrent.futures import ThreadPoolExecutor
from itertools import cycle
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from scenario_booking import seed_booking_history
from scenario_booking_changes import fixture_booking
from scenario_catalog import matches_example, seed_benchmark_catalog
from scenario_harness import BACKEND, Client, run, wait_until
from scenario_topups import curl, seed_large_ledger


def stage_pickup_window(revision):
    """Retiming applies only to the disposable fixture, so it can run any hour."""
    from datetime import timedelta

    from django.db import transaction
    from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
    from django.utils import timezone

    from apps.rentals.models import Booking, CapacityDemand, Revision

    now = timezone.now()
    pickup, close = now - timedelta(minutes=5), now + timedelta(hours=1)
    agreement = dict(
        revision.agreement,
        pickup_starts_at=pickup.isoformat(),
        pickup_ends_at=close.isoformat(),
    )
    with transaction.atomic():
        Booking.objects.filter(pk=revision.booking_id).update(no_show_at=close)
        Revision.objects.filter(pk=revision.pk).update(pickup_at=pickup, agreement=agreement)
        for demand in CapacityDemand.objects.filter(booking_id=revision.booking_id, active=True):
            demand.period = DateTimeTZRange(pickup, demand.period.upper, "[)")
            demand.save(update_fields=["period"])
    revision.refresh_from_db()


def exercise_postman(port, owner, other, ops, revision, units, check):
    from PIL import Image
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess
    from apps.rentals.booking_fixtures import next_rental_day

    variables = {
        "base_url": f"http://127.0.0.1:{port}",
        "customer_token": str(AccessToken.for_user(owner)),
        "other_customer_token": str(AccessToken.for_user(other)),
        "booking_operations_token": str(AccessToken.for_user(ops)),
        "operations_booking_id": str(revision.booking_id),
        "operations_unit_a": str(units[0].pk),
        "operations_unit_b": str(units[1].pk),
        "operations_recipient": revision.agreement["contact"]["name"],
        "operations_extension_day": str(next_rental_day(5)),
        "operations_extension_key": "handover-extension",
        "operations_booking_number": revision.booking.number,
        "closure_starts_at": f"{next_rental_day(30)}T09:00:00Z",
        "closure_ends_at": f"{next_rental_day(30)}T12:00:00Z",
    }
    StaffAccess.objects.filter(user=ops).update(
        grants=["operations", "operations.emergency_close"]
    )
    collection = BACKEND.parent / "postman" / "Rentiva.postman_collection.json"
    folder = next(
        row
        for row in json.loads(collection.read_text())["item"]
        if row["name"].startswith("Slice 07 ")
    )
    with TemporaryDirectory(prefix="rentiva07-photos-") as scratch:
        picture = Path(scratch) / "synthetic-condition.png"
        Image.new("RGB", (80, 80), "blue").save(picture)
        for number, item in enumerate(folder["item"], start=1):
            request = item["request"]
            if number == 4:

                def ready(request=request):
                    status, data, _ = curl(request, variables)
                    return status == 200 and data.get("state") == "ready"

                wait_until(ready)
            status, data, headers = curl(request, variables, receipt=picture)
            expected = item["response"][0]
            check(item["name"], status, expected["code"])
            check(f"{number:02} no shared caching", b"no-store" in headers.lower(), True)
            if expected["body"] is not None:
                match = matches_example(data, json.loads(expected["body"]))
                check(f"{number:02} example", match, True)
            if number == 1:
                variables.update(
                    operations_slot_a=str(data["slots"][0]["slot_id"]),
                    operations_slot_b=str(data["slots"][1]["slot_id"]),
                )
            if number == 3:
                variables["inspection_photo_id"] = data["id"]
            if number == 7:
                check(
                    "owner cannot read team note",
                    "team_note" in data["allocations"][1]["inspections"][0],
                    False,
                )
                variables["operations_prepared_at"] = data["prepared_at"]
            if number == 9:
                variables["pickup_code"] = data["code"]
            if number == 10:
                variables["operations_allocation"] = str(data["allocations"][0]["id"])
            if number == 12:
                return_id = data["id"]
            if number == 13:
                check("return replay identifies the same record", data["id"] == return_id, True)
            if number == 15:
                variables["operations_extension_preview"] = data["preview_id"]
                check("extension adds rent", int(data["difference"]["new_rent_minor"]) > 0, True)
                check("extension adds no deposit", data["difference"]["new_deposit_minor"], "0")
            if number == 21:
                variables["closure_id"] = str(data["id"])
            if number == 18:
                variables["inspection_photo_reference"] = data["download_reference"]
            if number == 19:
                check("download is PNG", data.startswith(b"\x89PNG\r\n\x1a\n"), True)


def verify_late_worker(revision, check):
    from datetime import timedelta

    from django.utils import timezone

    from apps.rentals.models import Allocation, OperationalIssue
    from apps.rentals.tasks import scan_operational_issues

    out = Allocation.objects.get(demand__booking_id=revision.booking_id, active=True)
    Allocation.objects.filter(pk=out.pk).update(due_at=timezone.now() - timedelta(minutes=1))
    for _ in range(2):
        result = scan_operational_issues.delay()
        result.get(timeout=20)
        result.forget()
    check(
        "exactly one late issue after replay",
        OperationalIssue.objects.filter(allocation=out, kind=OperationalIssue.Kind.LATE).count(),
        1,
    )


def benchmark(port, ops, finance, revision, report):
    from django.db import connection
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day

    seed_benchmark_catalog()
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    owner = User.objects.get(username="fixture100")
    day = next_rental_day(5)
    seed_booking_history(owner, revision.quote, models, day)
    ledger_entries = seed_large_ledger(owner, finance)
    report["fixture"].update(
        models=300,
        units=1500,
        historical_bookings=5000,
        ledger_entries=ledger_entries,
    )
    # Bulk fixture inserts need planner statistics before timed requests.
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    report["fixture"]["planner_statistics"] = "ANALYZE after bulk history and ledger seed"
    additional = list(User.objects.filter(username__in=["fixture90", "fixture91", "fixture92"]))
    for actor in additional:
        StaffAccess.objects.update_or_create(user=actor, defaults={"grants": ["operations"]})
    clients = [
        Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(actor)))
        for actor in [ops, *additional]
    ]
    report["fixture"]["benchmark_operations_accounts"] = len(clients)
    paths = {
        "staff today": "/api/v1/staff/today/",
        "staff calendar": f"/api/v1/staff/calendar/?start_date={day}&end_date={day}",
    }

    def measure(client, path):
        start = perf_counter()
        status, _, _ = client.request("GET", path)
        if status != 200:
            raise AssertionError(f"Operations benchmark returned HTTP {status}.")
        return (perf_counter() - start) * 1000

    for label, path in paths.items():
        for concurrency in (1, 5):
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, cycle(clients), [path] * 20))
                times = sorted(pool.map(measure, cycle(clients), [path] * 100))
            report["benchmarks"].append(
                {
                    "route": label,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": len(times),
                    "p50_ms": round(median(times), 2),
                    "p95_ms": round(times[94], 2),
                    "target_p95_ms": 400,
                }
            )
            if times[94] > 400:
                raise AssertionError(f"{label} missed the 400 ms p95 target.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from apps.accounts.models import Profile, StaffAccess, User
    from apps.rentals.booking_fixtures import fund_wallet, next_rental_day, set_booking_gate
    from apps.rentals.models import Unit
    from apps.rentals.test_capacity import make_model
    from apps.wallet.ledger import reconcile_wallet

    owner, other, ops, finance = (
        User.objects.get(username=f"fixture{number}") for number in (5, 7, 9, 11)
    )
    User.objects.filter(pk=owner.pk).update(first_name="Rental", last_name="Customer")
    owner.refresh_from_db()
    Profile.objects.filter(user=owner).update(phone="+970599000000")
    StaffAccess.objects.filter(user=ops).update(grants=["operations"])
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    model = make_model()
    units = Unit.objects.bulk_create(Unit(model=model, asset_no=f"handover-{n}") for n in range(2))
    set_booking_gate(manager, True)
    wallet = fund_wallet(owner, finance, 600)
    fund_wallet(owner, finance, 5000)
    revision = fixture_booking(owner, ops, model, next_rental_day(), "operations", quantity=2)
    stage_pickup_window(revision)
    exercise_postman(proxy_port, owner, other, ops, revision, units, check)
    wallet.refresh_from_db()
    check("one unit deposit remains", wallet.held_minor, 900)
    check("handover clears refundable-rent headroom", wallet.refundable_rent_minor, 0)
    reconcile_wallet(wallet.pk)
    if not functional_only:
        benchmark(web_port, ops, finance, revision, report)
    try:
        verify_late_worker(revision, check)
    finally:
        gc.collect()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(DEMO_MODE="true")
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        scenario=scenario,
        name="handover",
    )
