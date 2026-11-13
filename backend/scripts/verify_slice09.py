"""Exercise refund matching and closure through curl in a disposable environment."""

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


def benchmark(web_port, manager, finance, ops, report):
    from django.db import connection
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate
    from apps.rentals.quotes import create_phone_quote
    from apps.wallet.models import FundingSource, RefundRequest
    from apps.wallet.refund_destinations import verify_refund_destination
    from apps.wallet.refund_views import refund_details
    from apps.wallet.refunds import preview_refund, request_refund

    seed_benchmark_catalog()
    owner = User.objects.get(username="fixture39")
    Profile.objects.filter(user=owner).update(phone="+970599000000")
    set_booking_gate(manager, True)
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    day = next_rental_day(5)
    quote = create_phone_quote(
        ops, owner.pk, day, day, [{"model": models[0].slug, "quantity": 1}], {"kind": "personal"}
    )
    seed_booking_history(owner, quote, models, day)
    entries = seed_large_ledger(owner, finance)
    source = FundingSource.objects.filter(wallet__owner=owner).latest("pk")
    verify_refund_destination(
        finance,
        source.pk,
        transfer_reference=source.transfer.canonical_reference,
        payer_reference="payer-benchmark",
        account="test-benchmark-account",
        verification_reference="benchmark-verification",
        reason="Trusted synthetic benchmark payer",
        expected_version=0,
    )
    samples = []
    for number in range(20):
        preview = preview_refund(owner, 1)
        refund, _ = request_refund(owner, f"benchmark-{number}", preview["preview_id"])
        samples.append(refund)
    report["fixture"].update(
        models=300,
        units=1500,
        historical_bookings=5000,
        large_wallet_ledger_entries=entries,
        refund_requests=RefundRequest.objects.count(),
    )
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    report["detail_query_plan"] = json.loads(
        refund_details(RefundRequest.objects.filter(pk=samples[0].pk)).explain(
            analyze=True, buffers=True, format="json"
        )
    )
    from apps.wallet.refund_fixtures import refund_source

    detail_owner = User.objects.get(username="fixture41")
    source_finance = User.objects.get(username="fixture43")
    StaffAccess.objects.filter(user=source_finance).update(grants=["finance"])
    refund_source(detail_owner, finance, 1, "benchmark-detail")
    detail_preview = preview_refund(detail_owner, 1)
    detail_refund, _ = request_refund(
        detail_owner, "benchmark-detail", detail_preview["preview_id"]
    )
    detail_client = Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(detail_owner)))
    source_client = Client(
        f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(source_finance))
    )
    owner_client = Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(owner)))
    finance_client = Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(finance)))
    for name, path, client in (
        ("owner refund list", "/api/v1/refunds/", owner_client),
        ("owner refund detail", f"/api/v1/refunds/{detail_refund.pk}/", detail_client),
        ("finance refund list", "/api/v1/staff/refunds/", finance_client),
        ("finance source list", "/api/v1/staff/refund-sources/", source_client),
    ):

        def measure(_, path=path, client=client, name=name):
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
                    "samples": 100,
                    "warmup": 20,
                    "p50_ms": round(times[49], 2),
                    "p95_ms": round(times[94], 2),
                    "target_p95_ms": 250,
                }
            )
            if times[94] > 250:
                raise AssertionError(f"{name} exceeded the reviewed p95 target.")


def benchmark_transactions(web_port, finance, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import User
    from apps.wallet.refund_fixtures import refund_source
    from apps.wallet.refunds import preview_refund

    owners = list(
        User.objects.filter(username__in=[f"fixture{n}" for n in range(100, 200)]).order_by("pk")
    )
    clients = []
    for owner in owners:
        refund_source(owner, finance, 1000, f"bench-write-{owner.pk}")
        clients.append(Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(owner))))
    # Each account performs at most eight writes. Keep normal 20/min throttling intact.
    for route, path, expected, target in (
        ("refund preview", "/api/v1/refunds/preview/", 200, 800),
        ("refund request commit", "/api/v1/refunds/", 201, 1000),
    ):
        for concurrency in (1, 5):

            def inputs(indices, phase, expected=expected, concurrency=concurrency):
                rows = []
                for index in indices:
                    body = {"amount_minor": "1"}
                    if expected == 201:
                        body = {"preview_id": str(preview_refund(owners[index], 1)["preview_id"])}
                    rows.append((clients[index], body, f"bench-{concurrency}-{phase}-{index}"))
                return rows

            def measure(row, path=path, expected=expected, route=route):
                client, body, key = row
                start = perf_counter()
                status, _, _ = client.request("POST", path, body, headers={"Idempotency-Key": key})
                if status != expected:
                    raise AssertionError(f"{route}: HTTP {status}")
                return (perf_counter() - start) * 1000

            warmup = inputs(range(20), "warmup")
            measured = inputs(range(100), "measured")
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, warmup))
                times = sorted(pool.map(measure, measured))
            report["benchmarks"].append(
                {
                    "route": route,
                    "concurrency": concurrency,
                    "samples": 100,
                    "warmup": 20,
                    "p50_ms": round(times[49], 2),
                    "p95_ms": round(times[94], 2),
                    "target_p95_ms": target,
                }
            )
            if times[94] > target:
                raise AssertionError(f"{route} exceeded the reviewed transaction p95 target.")
    report["fixture"]["transaction_benchmark_accounts"] = len(owners)


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    import secrets
    from datetime import timedelta

    from django.utils import timezone
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.files.models import FileObject
    from apps.files.services import create_upload
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import LedgerEntry, RefundAttempt, RefundPart
    from apps.wallet.refund_fixtures import refund_source
    from apps.wallet.refund_processing import match_refund_part, start_refund_part
    from apps.wallet.refunds import preview_refund, request_refund
    from apps.wallet.tasks import scan_refund_attempts
    from apps.wallet.test_fixtures import receipt, set_operating

    owner, other, ops, finance = (User.objects.get(username=f"fixture{n}") for n in (5, 7, 9, 11))
    StaffAccess.objects.filter(user=finance).update(grants=["finance", "finance.export"])
    StaffAccess.objects.filter(user=ops).update(grants=["operations"])
    password = secrets.token_urlsafe(24)
    owner.set_password(password)
    owner.save(update_fields=["password"])
    first, _ = refund_source(owner, finance, 100, "runtime-first")
    second, _ = refund_source(owner, finance, 80, "runtime-second")
    set_operating(manager, False)
    proof = create_upload(owner, receipt("Synthetic original payer transfer"), "transfer_proof")
    wait_until(lambda: FileObject.objects.filter(pk=proof.pk, state="ready").exists())
    check(
        "real worker normalizes synthetic evidence",
        FileObject.objects.get(pk=proof.pk).state,
        "ready",
    )
    variables = {
        "base_url": f"http://127.0.0.1:{proxy_port}",
        "refund_current_password": password,
        "refund_source_second": str(second.pk),
        "refund_transfer_second": second.transfer.canonical_reference,
    }
    for key, actor in (
        ("customer_token", owner),
        ("other_customer_token", other),
        ("booking_operations_token", ops),
        ("finance_token", finance),
    ):
        variables[key] = str(AccessToken.for_user(actor))
    folder = next(
        row
        for row in json.loads(
            (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
        )["item"]
        if row["name"].startswith("Slice 09 ")
    )
    for number, item in enumerate(folder["item"], start=1):
        error_example = item["response"][1]
        error_status, error_data, _ = curl(error_example["originalRequest"], variables)
        check(f"{number:02} anonymous example status", error_status, error_example["code"])
        check(
            f"{number:02} anonymous example body",
            matches_example(error_data, json.loads(error_example["body"])),
            True,
        )
        start = perf_counter()
        status, data, headers = curl(item["request"], variables)
        elapsed = (perf_counter() - start) * 1000
        expected = item["response"][0]
        check(item["name"], status, expected["code"])
        check(f"{number:02} private cache", b"no-store" in headers.lower(), True)
        if expected["body"] is not None:
            check(f"{number:02} example", matches_example(data, json.loads(expected["body"])), True)
        if item["request"]["method"] != "GET":
            report.setdefault("transaction_timings", []).append(
                {"request": number, "milliseconds": round(elapsed, 2), "target_ms": 1000}
            )
        if number in (1, 16, 19, 23):
            variables["refund_preview_id"] = data["preview_id"]
        if number == 2:
            variables.update(
                refund_id=data["id"],
                refund_part_first=data["parts"][0]["id"],
                refund_part_second=data["parts"][1]["id"],
            )
        if number == 17:
            variables["refund_part_small"] = data["parts"][0]["id"]
        if number == 20:
            variables.update(refund_final_id=data["id"], refund_part_final=data["parts"][0]["id"])
        if number in (8, 11, 25):
            variables.update(
                refund_send_reference=data["attempt"]["send_reference"],
                refund_destination_id=data["attempt"]["destination_id"],
            )
        if number == 13:
            check(
                "durable reference unchanged on recovery",
                data["attempt"]["send_reference"],
                variables["refund_send_reference"],
            )
    wallet = first.wallet
    reconcile_wallet(wallet.pk)
    wallet.refresh_from_db()
    check(
        "all customer funds returned with no extra fee",
        (wallet.available_minor, wallet.held_minor),
        (0, 0),
    )
    check("closed account preserved", User.objects.get(pk=owner.pk).closed_at is not None, True)
    check("financial history preserved", wallet.entries.count() > 0, True)
    # A separate synthetic interrupted attempt proves actual worker recovery without resending.
    source, destination = refund_source(other, finance, 5, "recovery")
    preview = preview_refund(other, 5)
    refund, _ = request_refund(other, "worker-recovery", preview["preview_id"])
    part = refund.parts.get()
    start_refund_part(finance, "worker-start", part.pk)
    RefundAttempt.objects.filter(part=part).update(
        started_at=timezone.now() - timedelta(minutes=16)
    )
    before = LedgerEntry.objects.count()
    for expected in (1, 0):
        task = scan_refund_attempts.delay()
        check("worker flags abandoned attempt once", task.get(timeout=20), expected)
        task.backend.remove_pending_result(task)
        task.forget()
        del task
    check("worker cannot send or release money", LedgerEntry.objects.count(), before)
    part = RefundPart.objects.get(pk=part.pk)
    check("abandoned attempt becomes unknown", part.state, "unknown")
    match_refund_part(
        finance,
        "worker-matched",
        part.pk,
        send_reference=part.attempt.send_reference,
        amount_minor=5,
        currency="USD",
        destination_id=destination.pk,
        outcome="unsent",
        verification_reference="worker-matching-record",
        reason="Trusted synthetic unsent result",
    )
    reconcile_wallet(source.wallet_id)
    if not functional_only:
        benchmark(web_port, manager, finance, ops, report)
        benchmark_transactions(web_port, finance, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(
        ISOLATED_TOPUPS="true", ISOLATED_REFUNDS="true", ISOLATED_ACCOUNT_CLOSURE="true"
    )
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        catalog_scenario=scenario,
        scenario_name="slice09",
    )
