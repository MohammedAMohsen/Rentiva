"""Verify portals and public contracts in disposable PostgreSQL/HTTP/worker services."""

import argparse
import csv
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from verify_slice01 import BACKEND, Client, free_port, run, wait_until
from verify_slice02 import matches_example, resolve, seed_benchmark_catalog
from verify_slice04 import curl, seed_large_ledger
from verify_slice05 import seed_booking_history
from verify_slice11 import new_intent, state


def source_manifest():
    root = BACKEND.parent
    paths = [
        *BACKEND.joinpath("apps").rglob("*.py"),
        *BACKEND.joinpath("config").rglob("*.py"),
        *BACKEND.joinpath("scripts").glob("*.py"),
        *BACKEND.joinpath("locale").rglob("*.po"),
        *BACKEND.joinpath("locale").rglob("*.mo"),
        *root.joinpath("postman").glob("*.json"),
        root / ".github/workflows/ci.yml",
        BACKEND / "requirements.txt",
    ]
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(paths)
    }


def verify_postman(port, manager, owner, operator, reader, day, check, report):
    from rest_framework_simplejwt.tokens import AccessToken

    variables = {
        "base_url": f"http://127.0.0.1:{port}",
        "report_start_date": str(day),
        "report_end_date": str(day),
        "guide_slug": "bench-0",
    }
    for key, actor in (
        ("access_token", manager),
        ("customer_token", owner),
        ("operations_token", operator),
        ("reports_token", reader),
    ):
        variables[key] = str(AccessToken.for_user(actor))
    collection = json.loads(
        (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
    )
    folder = next(item for item in collection["item"] if item["name"].startswith("Slice 13"))
    examples = 0
    for item in folder["item"]:
        for number, expected in enumerate(item["response"]):
            request = item["request"] if number == 0 else expected["originalRequest"]
            status, data, headers = curl(request, variables)
            label = item["name"] + f" example{number + 1}"
            check(label + " status", status, expected["code"])
            if "Export finance" in item["name"] and number == 0:
                check("CSV attachment type", b"text/csv" in headers.lower(), True)
                check("empty CSV documented columns", data.decode(), expected["body"])
            else:
                check(
                    label + " body",
                    matches_example(data, json.loads(resolve(expected["body"], variables))),
                    True,
                )
            if "snapshot" not in item["name"] or status >= 400:
                check(label + " is not cacheable", b"no-store" in headers.lower(), True)
            examples += 1
    report["postman_requests"] = len(folder["item"])
    report["postman_examples"] = examples


def seed_history(manager, owner, finance, operations, report):
    from django.db import connection

    from apps.accounts.models import User
    from apps.accounts.portal import portal_metadata
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate
    from apps.rentals.quotes import create_phone_quote
    from apps.support.models import Conversation, Message

    set_booking_gate(manager, True)
    report["history_start_local_date"] = str(portal_metadata()["local_date"])
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    day = next_rental_day(5)
    template = create_phone_quote(
        operations,
        owner.pk,
        day,
        day,
        [{"model": models[0].slug, "quantity": 1}],
        {"kind": "personal"},
    )
    seed_booking_history(owner, template, models, day)
    ledger_entries = seed_large_ledger(User.objects.get(username="fixture39"), finance)
    conversations = Conversation.objects.bulk_create(Conversation(owner=owner) for _ in range(100))
    Message.objects.bulk_create(
        Message(
            conversation=c,
            sender=owner,
            seq=i + 1,
            body="Synthetic history",
            client_key=f"history-{i}",
            request_hash="fixture",
        )
        for c in conversations
        for i in range(100)
    )
    report["fixture"].update(
        sectors=3,
        categories=30,
        models=300,
        units=1500,
        packages=30,
        historical_bookings=5000,
        ledger_entries=ledger_entries,
        conversations=100,
        messages=10000,
    )
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")


def dashboard_queries(owner):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.accounts.portal import customer_dashboard
    from apps.accounts.portal_serializers import DashboardSerializer

    with CaptureQueriesContext(connection) as queries:
        data = DashboardSerializer(customer_dashboard(owner)).data
        if "bookings" not in data:
            raise AssertionError("Missing dashboard bookings")
    return len(queries)


def benchmark(port, owner, reader, check, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.portal import portal_metadata

    # Cover the whole seed interval even when the fixture crosses HQ midnight.
    day = portal_metadata()["local_date"]
    query = f"start_date={report['history_start_local_date']}&end_date={day}"
    for concurrency in (1, 5):
        for label, actor, path, target in (
            ("dashboard", owner, "/api/v1/dashboard/", 250),
            ("operations report", reader, "/api/v1/staff/reports/?" + query, 400),
            ("finance report", reader, "/api/v1/staff/reports/?" + query + "&kind=finance", 400),
            ("finance export", reader, "/api/v1/staff/reports/export/?" + query, 500),
        ):
            # Reset only this isolated Redis throttle cache between measurements;
            # the real permissions/queries and production rate settings stay active.
            from django.core.cache import cache

            cache.clear()
            token = str(AccessToken.for_user(actor))
            probe = Client(f"http://127.0.0.1:{port}", token).request("GET", path)
            check(label + " fixture probe status", probe[0], 200)
            if label.endswith("report"):
                expected = (
                    5000 if label == "operations report" else report["fixture"]["ledger_entries"]
                )
                check(
                    label + " contains measured history",
                    sum(row["count"] for row in probe[1]["results"]),
                    expected,
                )
            elif label == "finance export":
                rows = csv.DictReader(StringIO(probe[1].decode()))
                check(
                    "finance CSV contains measured ledger history",
                    sum(int(row["count"]) for row in rows),
                    report["fixture"]["ledger_entries"],
                )

            def measure(_, token=token, path=path, label=label):
                client = Client(f"http://127.0.0.1:{port}", token)
                start = perf_counter()
                status = client.request("GET", path)[0]
                if status != 200:
                    raise AssertionError(f"{label} returned HTTP {status}")
                return (perf_counter() - start) * 1000

            for n in range(20):
                measure(n)
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                durations = sorted(pool.map(measure, range(100)))
            report["benchmarks"].append(
                dict(
                    route=label,
                    concurrency=concurrency,
                    warmup=20,
                    samples=100,
                    p50_ms=round(durations[49], 2),
                    p95_ms=round(durations[94], 2),
                    target_p95_ms=target,
                )
            )
            check(f"{label} p95 C{concurrency}", durations[94] <= target, True)


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User
    from apps.accounts.portal import portal_metadata
    from apps.notifications.dispatch import scan_deliveries
    from apps.notifications.models import Delivery
    from apps.rentals.booking_fixtures import set_booking_gate

    report["source_before"] = source_manifest()
    owner, other, operations, finance, reader = [
        User.objects.get(username=f"fixture{n}") for n in (5, 7, 9, 11, 13)
    ]
    for user, grants in (
        (operations, ["operations"]),
        (finance, ["finance"]),
        (reader, ["reports.view", "finance.export"]),
    ):
        StaffAccess.objects.filter(user=user).update(grants=grants)
    Profile.objects.filter(user__in=[manager, owner, other, reader]).update(
        preferred_language="en", phone="+970599000000"
    )
    set_booking_gate(manager, False)
    seed_benchmark_catalog()
    verify_postman(
        proxy_port,
        manager,
        owner,
        operations,
        reader,
        portal_metadata()["local_date"],
        check,
        report,
    )
    before = dashboard_queries(owner)
    seed_history(manager, owner, finance, operations, report)
    after = dashboard_queries(owner)
    report["dashboard_queries"] = {"before": before, "after": after}
    check("dashboard query count stable after history growth", after, before)
    check("dashboard query bound", after <= 12, True)
    token = str(AccessToken.for_user(owner))
    client = Client(f"http://127.0.0.1:{web_port}", token)
    check(
        "owner dashboard includes5000 bookings",
        client.request("GET", "/api/v1/dashboard/")[1]["upcoming"],
        5000,
    )
    other_client = Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(other)))
    check(
        "other dashboard excludes5000 bookings",
        other_client.request("GET", "/api/v1/dashboard/")[1]["upcoming"],
        0,
    )
    delivery = new_intent(owner)
    scan_deliveries()
    wait_until(lambda: state(delivery.pk) == Delivery.State.ACCEPTED)
    check(
        "real worker accepted English notice", Delivery.objects.get(pk=delivery.pk).language, "en"
    )
    Profile.objects.filter(user=owner).update(preferred_language="ar")
    delivery = new_intent(owner)
    scan_deliveries()
    wait_until(lambda: state(delivery.pk) == Delivery.State.ACCEPTED)
    check("real worker accepted Arabic notice", Delivery.objects.get(pk=delivery.pk).language, "ar")
    Profile.objects.filter(user=owner).update(preferred_language="en")
    with TemporaryDirectory(prefix="rentiva13-runserver-") as scratch:
        port = free_port()
        log = Path(scratch) / "server.txt"
        with log.open("w") as stream:
            process = subprocess.Popen(
                [sys.executable, "manage.py", "runserver", "--noreload", f"127.0.0.1:{port}"],
                cwd=BACKEND,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
            try:
                manual = Client(f"http://127.0.0.1:{port}", token)
                wait_until(lambda: manual.request("GET", "/api/ready/")[0] == 200)
                check(
                    "development server dashboard",
                    manual.request("GET", "/api/v1/dashboard/")[0],
                    200,
                )
                check(
                    "development server public HQ",
                    manual.request("GET", "/api/v1/headquarters/")[0],
                    200,
                )
            finally:
                process.terminate()
                process.wait(timeout=10)
        report["runserver_log_clean"] = "Traceback (most recent call last)" not in log.read_text()
        check("development server no unexpected traceback", report["runserver_log_clean"], True)
    report["benchmarks_skipped"] = functional_only
    if not functional_only:
        benchmark(web_port, owner, reader, check, report)
    report["source_after"] = source_manifest()
    check("runtime source stable", report["source_after"], report["source_before"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(ISOLATED_NOTIFICATIONS="true", ISOLATED_TOPUPS="true")
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        catalog_scenario=scenario,
        scenario_name="slice13",
    )
