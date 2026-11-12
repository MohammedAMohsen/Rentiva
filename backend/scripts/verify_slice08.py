"""Exercise versioned claims through Postman and an isolated real worker."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

from verify_slice01 import BACKEND, Client, run, wait_until
from verify_slice02 import matches_example, seed_benchmark_catalog
from verify_slice04 import curl, seed_large_ledger
from verify_slice05 import seed_booking_history


def stage_decision_fixture(revision):
    """Move only a disposable fixture past its deadline for the final request."""
    from datetime import timedelta
    from zoneinfo import ZoneInfo

    from django.db import connection
    from django.utils import timezone

    from apps.wallet.models import SettlementRevision

    if not connection.settings_dict["NAME"].startswith("rentiva_slice08_"):
        raise RuntimeError("Only a disposable slice-08 fixture can be retimed.")
    deadline = timezone.now() - timedelta(seconds=1)
    SettlementRevision.objects.filter(pk=revision.pk).update(
        published_at=deadline - timedelta(days=10),
        deadline_exclusive_at=deadline,
        deadline_local_date=deadline.astimezone(ZoneInfo(revision.timezone)).date(),
    )


def benchmark(port, owner, finance, revision, report):
    from django.db import connection
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.models import Unit
    from apps.wallet.models import SettlementRevision
    from apps.wallet.settlement_fixtures import inspected_booking
    from apps.wallet.settlement_views import settlement_details
    from apps.wallet.settlements import publish_settlement

    seed_benchmark_catalog()
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    history_owner = User.objects.get(username="fixture39")
    Profile.objects.filter(user=history_owner).update(phone="+970599000000")
    seed_booking_history(history_owner, revision.quote, models, next_rental_day(5))
    entries = seed_large_ledger(history_owner, finance)
    ops = User.objects.get(username="fixture9")
    for index, model in enumerate(models[:10]):
        unit = Unit.objects.filter(model=model).first()
        sample, allocation, _ = inspected_booking(history_owner, ops, model, unit)
        publish_settlement(
            finance,
            f"benchmark-case-{index}",
            booking_id=sample.booking_id,
            allocation_id=allocation.pk,
            expected_revision=0,
            reason="Synthetic repair estimate",
            lines=[{"kind": "damaged", "amount_minor": 30, "rationale": "Synthetic repair cost"}],
        )
    report["fixture"].update(
        models=300,
        units=1500,
        historical_bookings=5000,
        ledger_entries=entries,
        settlement_cases=11,
    )
    # Bulk fixture inserts have no autovacuum statistics yet.
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    report["detail_query_plan"] = json.loads(
        settlement_details(
            SettlementRevision.objects.filter(case_id=revision.settlement_case_id)
            .select_related("case__booking__current_revision")
            .defer("case__booking__current_revision__agreement")
        ).explain(analyze=True, buffers=True, format="json")
    )
    clients = [
        Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(actor)))
        for actor in (history_owner, owner, finance)
    ]
    for name, path, client, target in (
        ("owner settlement list", "/api/v1/settlements/", clients[0], 250),
        (
            "owner settlement detail",
            f"/api/v1/settlements/{revision.settlement_case_id}/",
            clients[1],
            250,
        ),
        ("finance settlement list", "/api/v1/staff/settlements/", clients[2], 250),
    ):

        def measure(_, client=client, path=path, name=name):
            start = perf_counter()
            status, _, _ = client.request("GET", path)
            if status != 200:
                raise AssertionError(f"{name}: HTTP {status}")
            return (perf_counter() - start) * 1000

        for concurrency in (1, 5):
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, range(20)))
                times = sorted(pool.map(measure, range(100)))
            report["benchmarks"].append(
                {
                    "route": name,
                    "concurrency": concurrency,
                    "p50_ms": times[49],
                    "p95_ms": times[94],
                    "target_p95_ms": target,
                }
            )
            if times[94] > target:
                raise AssertionError(f"{name} exceeded {target} ms p95.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from django.db import transaction
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User
    from apps.files.models import FileObject
    from apps.files.services import create_upload
    from apps.rentals.booking_fixtures import fund_wallet, set_booking_gate
    from apps.rentals.inspection_photos import link_inspection_photos
    from apps.rentals.models import Booking, Unit
    from apps.rentals.test_capacity import make_model
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import LedgerEntry, SettlementRevision
    from apps.wallet.settlement_fixtures import inspected_booking
    from apps.wallet.tasks import scan_settlement_deadlines
    from apps.wallet.test_fixtures import receipt

    owner, other, ops, finance = (User.objects.get(username=f"fixture{n}") for n in (5, 7, 9, 11))
    Profile.objects.filter(user=owner).update(phone="+970599000000")
    StaffAccess.objects.filter(user=ops).update(grants=["operations"])
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    set_booking_gate(manager, True)
    model = make_model("settlement-runtime")
    model.prices.all().update(daily_minor=20, deposit_minor=100)
    unit = Unit.objects.create(model=model, asset_no="settlement-runtime")
    wallet = fund_wallet(owner, finance, 50)
    fund_wallet(owner, finance, 70)
    booking, allocation, inspection = inspected_booking(owner, ops, model, unit)
    photo = create_upload(
        ops, receipt("Synthetic inspection"), "inspection_photo", booking_id=booking.booking_id
    )
    wait_until(lambda: FileObject.objects.filter(pk=photo.pk, state="ready").exists())
    with transaction.atomic():
        locked = Booking.objects.select_for_update().get(pk=booking.booking_id)
        link_inspection_photos(ops, locked, inspection, [photo.public_id])
    variables = {
        "base_url": f"http://127.0.0.1:{proxy_port}",
        "settlement_booking_id": str(booking.booking_id),
        "settlement_allocation_id": str(allocation.pk),
        "settlement_photo_id": str(photo.public_id),
    }
    for key, actor in (
        ("customer_token", owner),
        ("other_customer_token", other),
        ("booking_operations_token", ops),
        ("finance_token", finance),
    ):
        variables[key] = str(AccessToken.for_user(actor))
    collection = json.loads(
        (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
    )
    folder = next(row for row in collection["item"] if row["name"].startswith("Slice 08 "))
    for number, item in enumerate(folder["item"], start=1):
        if number == 16:
            current = SettlementRevision.objects.get(pk=variables["settlement_revision_s2"])
            stage_decision_fixture(current)
            entries = LedgerEntry.objects.count()
            for _ in range(2):
                task = scan_settlement_deadlines.delay()
                task.get(timeout=20)
                task.forget()
            current.refresh_from_db()
            check("worker flags current revision", current.review_due, True)
            check("worker cannot post money", LedgerEntry.objects.count(), entries)
        start = perf_counter()
        status, data, headers = curl(item["request"], variables)
        if number in (1, 5, 6, 10, 16):
            report.setdefault("transaction_timings", []).append(
                {"request": number, "milliseconds": (perf_counter() - start) * 1000}
            )
        expected = item["response"][0]
        check(item["name"], status, expected["code"])
        check(f"{number:02} private cache", b"no-store" in headers.lower(), True)
        if expected["body"] is not None:
            check(f"{number:02} example", matches_example(data, json.loads(expected["body"])), True)
        if number in (1, 6):
            suffix = "s1" if number == 1 else "s2"
            variables.update(settlement_case_id=data["case_id"])
            variables[f"settlement_revision_{suffix}"] = data["id"]
            variables[f"settlement_line_{suffix}"] = data["lines"][0]["id"]
        if number in (5, 10):
            variables[f"settlement_dispute_{'s1' if number == 5 else 's2'}"] = data["id"]
        if number == 13:
            variables["settlement_photo_reference"] = data["download_reference"]
        if number == 14:
            check("verified PNG evidence", data.startswith(b"\x89PNG\r\n\x1a\n"), True)
    check("one financial decision effect", LedgerEntry.objects.filter(kind="settlement").count(), 1)
    reconcile_wallet(wallet.pk)
    wallet.refresh_from_db()
    check("original-source released amount remains available", wallet.available_minor, 70)
    check("no held deposit after decision", wallet.held_minor, 0)
    if not functional_only:
        booking.settlement_case_id = variables["settlement_case_id"]
        benchmark(web_port, owner, finance, booking, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(ISOLATED_TOPUPS="true", ISOLATED_INSPECTION_PHOTOS="true")
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        catalog_scenario=scenario,
        scenario_name="slice08",
    )
