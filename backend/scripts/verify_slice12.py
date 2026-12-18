"""Exercise the local assistant with disposable PostgreSQL, HTTP and real workers."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import perf_counter, sleep
from uuid import uuid4

from verify_slice01 import BACKEND, Client, free_port, run, wait_until
from verify_slice02 import matches_example
from verify_slice04 import curl, seed_large_ledger
from verify_slice05 import seed_booking_history

ACCOUNTING = {
    "input_token_units": 1,
    "output_token_units": 4,
    "daily_budget_units": 100000000,
    "schema_version": "local-v1",
}
SUGGEST = "/api/v1/assistant/suggestions/"
END = "/api/v1/assistant/sessions/end/"


def task(day, **extra):
    return {
        "task": "Synthetic camera rental",
        "query": "LUMA-P7",
        "language": "en",
        "start_date": str(day),
        "end_date": str(day),
        **extra,
    }


def client_for(port, owner):
    from rest_framework_simplejwt.tokens import AccessToken

    return Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(owner)))


def slow_suggestion(port, owner, day):
    client = client_for(port, owner)
    # The shared ordinary HTTP helper has a ten-second client timeout. Two valid
    # six-second fake rounds need curl's existing fifteen-second transport bound.
    return curl(
        {
            "url": client.base_url + SUGGEST,
            "method": "POST",
            "header": [{"key": "Content-Type", "value": "application/json"}],
            "auth": {"type": "bearer", "bearer": [{"value": client.access}]},
            "body": {"mode": "raw", "raw": json.dumps(task(day))},
        },
        {},
    )


@contextmanager
def fake_server(report, scenario="default", delay=0, accounting=ACCOUNTING):
    port = free_port()
    with TemporaryDirectory(prefix="rentiva-assistant-server-") as scratch:
        log_path = Path(scratch) / "server.txt"
        with log_path.open("w") as stream:
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "gunicorn",
                    "config.wsgi:application",
                    "--bind",
                    f"127.0.0.1:{port}",
                    "--workers",
                    "3",
                    "--timeout",
                    "60",
                    "--log-level",
                    "warning",
                ],
                cwd=BACKEND,
                env={
                    **os.environ,
                    "ASSISTANT_FAKE_SCENARIO": scenario,
                    "ASSISTANT_FAKE_DELAY": str(delay),
                    "ASSISTANT_ACCOUNTING": json.dumps(accounting),
                },
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
            try:
                wait_until(
                    lambda: (
                        Client(f"http://127.0.0.1:{port}").request("GET", "/api/ready/")[0] == 200
                    )
                )
                yield port
            finally:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        contents = log_path.read_text()
        report.setdefault("local_fake_servers", []).append(
            {
                "scenario": scenario,
                "injected_delay_seconds": delay,
                "unexpected_traceback": "Traceback (most recent call last)" in contents,
                "workers": 3,
            }
        )
        if "Traceback (most recent call last)" in contents:
            raise AssertionError(f"Unexpected traceback in isolated {scenario} server.")


def verify_postman(port, owner, other, day, check, report):
    from rest_framework_simplejwt.tokens import AccessToken

    guest = Client(f"http://127.0.0.1:{port}")
    guest.request("GET", "/api/v1/auth/csrf/")
    variables = {
        "base_url": guest.base_url,
        "assistant_customer_token": str(AccessToken.for_user(owner)),
        "assistant_other_token": str(AccessToken.for_user(other)),
        "assistant_day": str(day),
        "assistant_session_id": "",
        "assistant_csrf": next(c.value for c in guest.cookies if c.name == "csrftoken"),
        "assistant_guest_cookies": "; ".join(f"{c.name}={c.value}" for c in guest.cookies),
    }
    collection = json.loads(
        (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
    )
    folder = next(item for item in collection["item"] if item["name"].startswith("Slice 12 "))
    for number, item in enumerate(folder["item"], 1):
        status, body, headers = curl(item["request"], variables)
        expected = item["response"][0]
        check(item["name"], status, expected["code"])
        check(
            f"Postman12 {number:02} body", matches_example(body, json.loads(expected["body"])), True
        )
        if number == 1:
            check(
                "exact public SKU ranks first through HTTP", body["results"][0]["slug"], "luma-p7"
            )
        if number == 2:
            variables["assistant_session_id"] = body["session_id"]
        if number in (2, 3, 9, 10, 13, 14, 17, 18):
            check(f"Postman12 {number:02} private cache", b"no-store" in headers.lower(), True)
    report["postman_requests"] = len(folder["item"])


def verify_authority(port, manager, owner, other, equipment, day, check, report):
    from apps.assistant.models import AssistantSession
    from apps.catalog.services import publish_price
    from apps.rentals.models import Booking, CartLine, Quote, Unit
    from apps.wallet.models import LedgerEntry

    client, foreign = client_for(port, owner), client_for(port, other)
    before = [m.objects.count() for m in (Booking, Quote, CartLine, LedgerEntry)]
    status, response, _ = client.request("POST", SUGGEST, task(day))
    check("HTTP suggestion", status, 200)
    check("published catalogue-backed suggestion", response["status"], "suggested")
    check(
        "suggestion has no cart/quote/booking/ledger effect",
        [m.objects.count() for m in (Booking, Quote, CartLine, LedgerEntry)],
        before,
    )
    denied = foreign.request("POST", SUGGEST, task(day, session_id=response["session_id"]))
    check("other account cannot use opaque session UUID", denied[0], 409)
    session = AssistantSession.objects.get(pk=response["session_id"])
    check(
        "retained context excludes account identifiers",
        sorted(
            set(session.context)
            & {"owner_id", "email", "phone", "wallet", "transcript", "raw_response"}
        ),
        [],
    )
    publish_price(manager, equipment.pk, 1600, 2800)
    current = client.request("POST", SUGGEST, task(day))[1]
    check("next response uses current price", current["items"][0]["daily_minor"], "1600")
    Unit.objects.filter(model=equipment).update(physical_state="maintenance")
    unavailable = client.request("POST", SUGGEST, task(day))[1]
    check("next response rechecks current capacity", unavailable["status"], "unavailable")
    Unit.objects.filter(model=equipment).update(physical_state="ready")
    end = client.request("POST", END, {"session_id": response["session_id"]})
    check("explicit session end", end[0], 200)
    session.refresh_from_db()
    check("explicit end clears context immediately", session.context, {})
    report["authority"] = "Current server price/capacity rechecked; no assistant mutation."


def verify_failures(actors, day, check, report):
    from apps.assistant.models import UsageReservation

    scenarios = (
        "refused",
        "malformed",
        "incomplete",
        "invented",
        "forbidden_tool",
        "essential_loss",
        "wrong_price",
        "missing_usage",
        "429",
        "5xx",
        "lost_response",
    )
    for scenario, owner in zip(scenarios, actors, strict=False):
        with fake_server(report, scenario) as port:
            before = set(UsageReservation.objects.values_list("pk", flat=True))
            status, body, _ = client_for(port, owner).request(
                "POST",
                SUGGEST,
                task(
                    day,
                    **({"package": "luma-portrait-kit"} if scenario == "essential_loss" else {}),
                ),
            )
            check(f"controlled fake {scenario} HTTP", status, 200)
            if scenario not in ("wrong_price", "missing_usage"):
                check(f"controlled fake {scenario} handled", body["status"], "fallback")
                check(f"controlled fake {scenario} no unsafe selection", body["items"], [])
            elif scenario == "wrong_price":
                check("untrusted simulated price replaced", body["items"][0]["daily_minor"], "1600")
            if scenario in ("missing_usage", "lost_response"):
                reservations = UsageReservation.objects.exclude(pk__in=before)
                check(
                    f"{scenario} retains worst-case charge",
                    all(r.state == "reserved" and r.units == 14000 for r in reservations),
                    True,
                )
    with fake_server(report, accounting=None) as port:
        client = client_for(port, actors[-1])
        check(
            "missing local accounting disables assistant",
            client.request("POST", SUGGEST, task(day))[0],
            503,
        )
        check(
            "missing accounting leaves direct search usable",
            client.request("GET", "/api/v1/catalog/?q=LUMA-P7")[0],
            200,
        )
        check(
            "missing accounting leaves cart usable", client.request("GET", "/api/v1/cart/")[0], 200
        )


def verify_cleanup(port, owner, day, check):
    from django.conf import settings
    from django.core import signing
    from django.test import RequestFactory
    from rest_framework_simplejwt.tokens import RefreshToken

    from apps.assistant.accounting import begin_turn, finish_turn
    from apps.assistant.identity import GUEST_SALT, guest_identity
    from apps.assistant.models import AssistantSession

    # Only accounts can open assistant sessions now. Seed a legacy guest brief so
    # the live HTTP logout check still exercises cleanup of data from older clients.
    identifier = str(uuid4())
    cookie = signing.dumps(identifier, salt=GUEST_SALT)
    guest_principal = guest_identity(RequestFactory().get("/"), identifier, cookie)
    legacy, turn = begin_turn(guest_principal, context={"task": "Synthetic legacy guest brief"})
    check("legacy guest fixture completes", finish_turn(turn.pk, "fallback"), True)
    guest_cookie = f"{settings.ASSISTANT_GUEST_COOKIE_NAME}={cookie}"

    client = client_for(port, owner)
    client.request("GET", "/api/v1/auth/csrf/")
    body = client.request("POST", SUGGEST, task(day))[1]
    guest = Client(client.base_url)
    check(
        "guest cookie cannot open an assistant session",
        guest.request("POST", SUGGEST, task(day), headers={"Cookie": guest_cookie})[0],
        401,
    )
    check("legacy guest context is present before logout", bool(legacy.context), True)
    refresh = RefreshToken.for_user(owner)
    status = client.request(
        "POST",
        "/api/v1/auth/users/logout/",
        {},
        headers={
            "Cookie": "; ".join(
                [
                    f"{settings.REFRESH_COOKIE_NAME}={refresh}",
                    guest_cookie,
                    *[f"{c.name}={c.value}" for c in client.cookies],
                ]
            )
        },
    )[0]
    check("HTTP logout", status, 205)
    check(
        "HTTP logout clears assistant context",
        AssistantSession.objects.get(pk=body["session_id"]).context,
        {},
    )
    legacy.refresh_from_db()
    check("HTTP logout clears legacy guest context", legacy.context, {})
    check(
        "late logged-out guest cookie cannot restore context",
        guest.request(
            "POST", SUGGEST, task(day, session_id=str(legacy.pk)), headers={"Cookie": guest_cookie}
        )[0],
        401,
    )

def seed_history(fixture, owner, finance, operations, day, report):
    from apps.catalog.models import EquipmentModel
    from apps.notifications.models import Event, Notification
    from apps.rentals.quotes import create_phone_quote
    from apps.support.models import Conversation, Message

    models = list(EquipmentModel.objects.filter(status="published").order_by("pk"))
    template = create_phone_quote(
        operations,
        owner.pk,
        day,
        day,
        [{"model": models[0].slug, "quantity": 1}],
        {"kind": "personal"},
    )
    seed_booking_history(owner, template, models, day + timedelta(days=40))
    ledger = seed_large_ledger(owner, finance)
    conversations = Conversation.objects.bulk_create(Conversation(owner=owner) for _ in range(100))
    Message.objects.bulk_create(
        Message(
            conversation=c,
            sender=owner,
            seq=i + 1,
            body="Synthetic runtime context",
            client_key=f"runtime-{i}",
            request_hash="synthetic",
        )
        for c in conversations
        for i in range(100)
    )
    events = Event.objects.bulk_create(
        Event(kind="topup.approved", resource_ref=uuid4()) for _ in range(1000)
    )
    Notification.objects.bulk_create(Notification(event=e, recipient=owner) for e in events)
    report["fixture"].update(
        models=len(fixture["models"]),
        units=sum(m.units.count() for m in fixture["models"].values()),
        booking_history=5000,
        large_wallet_ledger_entries=ledger,
        support_conversations=100,
        support_messages=10000,
        notification_events=1000,
    )


def seed_packages(fixture):
    from apps.catalog.models import Package, PackageComponent, PackageVersion

    source = fixture["packages"]["luma-portrait-kit"].current_version
    components = list(source.components.all())
    for number in range(3, 31):
        package = Package.objects.create(slug=f"runtime-kit-{number}", status="published")
        version = PackageVersion.objects.create(
            package=package,
            version=1,
            labels={"en": f"Synthetic runtime kit {number}", "ar": f"حزمة اختبار {number}"},
        )
        PackageComponent.objects.bulk_create(
            PackageComponent(
                package_version=version,
                model_id=part.model_id,
                quantity=part.quantity,
                essential=part.essential,
            )
            for part in components
        )
        package.current_version = version
        package.save(update_fields=["current_version"])


def seed_runtime_categories():
    from apps.catalog.models import Category, Sector
    from apps.catalog.validation import search_key

    sectors = list(Sector.objects.filter(published=True).order_by("pk"))
    for number in range(30 - Category.objects.count()):
        labels = {"en": f"Synthetic runtime category {number}", "ar": f"فئة اختبار {number}"}
        Category.objects.create(
            sector=sectors[number % len(sectors)],
            slug=f"runtime-category-{number}",
            labels=labels,
            label_key=search_key(" ".join(labels.values())),
        )


def source_manifest():
    files = [
        *BACKEND.joinpath("apps").rglob("*.py"),
        *BACKEND.joinpath("config").rglob("*.py"),
        Path(__file__),
        BACKEND.parent / "postman/Rentiva.postman_collection.json",
        BACKEND.parent / "postman/Rentiva-local.postman_environment.json",
    ]
    return {
        str(path.relative_to(BACKEND.parent)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(files)
    }


def tool_query_counts(day):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.assistant.tools import catalog_search, estimate

    with CaptureQueriesContext(connection) as queries:
        catalog_search({"query": "LUMA-P7"})
    search = len(queries)
    with CaptureQueriesContext(connection) as queries:
        estimate([{"model": "luma-p7", "quantity": 1}], task(day))
    return {"search": search, "estimate": len(queries)}


def verify_quota_and_cleanup(port, owner, day, check, report):
    from django.utils import timezone

    from apps.assistant.models import AssistantSession
    from apps.assistant.tasks import purge_assistant_data

    client = client_for(port, owner)
    now = timezone.now()
    # The approved quota uses fixed UTC minute buckets. Start near a bucket's
    # beginning rather than accidentally testing two independent windows.
    if now.second >= 10:
        sleep(60 - now.second - now.microsecond / 1_000_000)
    bucket = timezone.now().replace(second=0, microsecond=0)
    report["quota_bucket_started_at_utc"] = bucket.isoformat()
    for number in range(6):
        status, _, _ = client.request("POST", SUGGEST, task(day))
        check(
            f"HTTP account quota turn {number + 1} stays in one UTC bucket",
            timezone.now().replace(second=0, microsecond=0) == bucket,
            True,
        )
        check(
            f"HTTP account quota allowed {number + 1}"
            if number < 5
            else "HTTP account sixth turn refused",
            status,
            200 if number < 5 else 429,
        )
    expired = AssistantSession.objects.create(
        owner=owner,
        principal_key="synthetic-expiry-key",
        kind="account",
        context={"task": "synthetic expiry"},
        last_active_at=timezone.now() - timedelta(minutes=31),
    )
    purge_assistant_data.delay()
    wait_until(lambda: AssistantSession.objects.get(pk=expired.pk).context == {})
    check("real Celery worker purges expired assistant context", True, True)
    AssistantSession.objects.filter(pk=expired.pk).update(
        ended_at=None, context={"task": "synthetic restore"}
    )
    result = subprocess.run(
        [sys.executable, "manage.py", "purge_assistant_data"],
        cwd=BACKEND,
        text=True,
        capture_output=True,
        timeout=30,
        check=True,
    )
    check("independent restore cleanup command", result.returncode, 0)
    check(
        "command purges context before restored access",
        AssistantSession.objects.get(pk=expired.pk).context,
        {},
    )
    report["cleanup_command"] = result.stdout.strip()


def benchmark_catalog(port, day, check, report):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from apps.accounts.models import User
    from apps.assistant.tools import catalog_search, estimate
    from apps.catalog.queries import model_details, search_models

    paths = (
        ("direct_search", "/api/v1/catalog/?q=LUMA-P7", 400),
        ("availability", f"/api/v1/catalog/luma-p7/?start_date={day}&end_date={day}", 800),
    )
    for name, path, maximum in paths:
        offset = 280 if name == "direct_search" else 320
        for concurrency in (1, 5):
            first = offset if concurrency == 1 else offset + 6
            clients = [
                client_for(port, User.objects.get(username=f"fixture{i}"))
                for i in range(first, first + 6)
            ]

            def measure(index, path=path, name=name, clients=clients):
                started = perf_counter()
                code = clients[index % len(clients)].request("GET", path)[0]
                if code != 200:
                    raise AssertionError(f"{name} HTTP {code}")
                return (perf_counter() - started) * 1000

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, range(20)))
                samples = sorted(pool.map(measure, range(20, 120)))
            report["benchmarks"].append(
                {
                    "route": name,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": 100,
                    "p50_ms": round(samples[49], 2),
                    "p95_ms": round(samples[94], 2),
                    "target_p95_ms": maximum,
                }
            )
            check(f"{name} p95 concurrency {concurrency}", samples[94] <= maximum, True)
    with CaptureQueriesContext(connection) as queries:
        catalog_search({"query": "LUMA-P7"})
    report["tool_search_queries"] = len(queries)
    with CaptureQueriesContext(connection) as queries:
        estimate([{"model": "luma-p7", "quantity": 1}], task(day))
    report["tool_estimate_queries"] = len(queries)
    report["search_explain"] = json.loads(
        search_models(model_details(), {"q": "LUMA-P7"}).explain(format="JSON")
    )[0]


def benchmark_booking_under_slow_fake(actors, operations, finance, fixture, day, check, report):
    from django.utils import timezone

    from apps.accounts.models import Profile
    from apps.assistant.models import AssistantTurn
    from apps.catalog.queries import published_models
    from apps.rentals.booking_fixtures import fund_wallet
    from apps.rentals.quotes import create_phone_quote

    attempts = []
    models = list(published_models().order_by("pk"))
    for index, owner in enumerate(actors[:120]):
        Profile.objects.filter(user=owner).update(phone="+970599000000")
        fund_wallet(owner, finance, 100000)
        model = models[index % len(models)]
        quote = create_phone_quote(
            operations,
            owner.pk,
            day,
            day,
            [{"model": model.slug, "quantity": 1}],
            {"kind": "personal"},
        )
        attempts.append((owner, quote))
    with fake_server(report, delay=6) as port:
        stop = Event()

        def keep_worker_busy(slot):
            outcomes = []
            for cycle in range(6):
                if stop.is_set():
                    break
                owner = actors[120 + 2 * cycle + slot]
                outcomes.append(slow_suggestion(port, owner, day))
            return outcomes

        def stable_leases():
            now = timezone.now()
            return list(
                AssistantTurn.objects.filter(
                    finished_at__isnull=True,
                    deadline_at__gt=now,
                    created_at__gt=now - timedelta(seconds=8),
                ).values_list("pk", flat=True)
            )

        def confirm(attempt):
            wait_until(lambda: len(stable_leases()) == 2)
            leases = set(stable_leases())
            owner, quote = attempt
            started = perf_counter()
            status = client_for(port, owner).request(
                "POST",
                "/api/v1/bookings/",
                {"quote_id": str(quote.public_id), "revision": quote.revision},
                headers={"Idempotency-Key": uuid4().hex},
            )[0]
            elapsed = (perf_counter() - started) * 1000
            check("ordinary booking while fake is slow", status, 201)
            after = set(
                AssistantTurn.objects.filter(finished_at__isnull=True, pk__in=leases).values_list(
                    "pk", flat=True
                )
            )
            check("same two worker leases span the complete booking request", after == leases, True)
            return elapsed

        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = [pool.submit(keep_worker_busy, slot) for slot in range(2)]
            try:
                wait_until(lambda: len(stable_leases()) == 2)
                check(
                    "third slow fake rejected without queue",
                    client_for(port, actors[132]).request("POST", SUGGEST, task(day))[0],
                    429,
                )
                for attempt in attempts[:20]:
                    confirm(attempt)
                samples = sorted(confirm(attempt) for attempt in attempts[20:120])
            finally:
                stop.set()
            results = [result for future in pending for result in future.result(timeout=15)]
        for result in results:
            check(
                "two slow local rounds complete within turn deadline",
                result[1]["code"],
                "review_selection",
            )
        report["benchmarks"].append(
            {
                "route": "booking_during_two_slow_fake_calls",
                "concurrency": 1,
                "warmup": 20,
                "samples": 100,
                "p50_ms": round(samples[49], 2),
                "p95_ms": round(samples[94], 2),
                "target_p95_ms": 1000,
                "injected_fake_delay_seconds_per_round": 6,
                "all_warmups_and_samples_overlap_two_in_flight_calls": True,
                "verified_unchanged_worker_leases": 120,
                "slow_fake_turns": len(results),
                "maximum_slow_turns_per_worker": 6,
            }
        )
        check("ordinary booking p95 during slow fake", samples[94] <= 1000, True)
    with fake_server(report, delay=8) as port:
        started = perf_counter()
        response = client_for(port, actors[133]).request("POST", SUGGEST, task(day))
        elapsed = perf_counter() - started
        check(
            "eight-second simulated round timeout returns fallback", response[1]["code"], "timeout"
        )
        check("real local round deadline bounds injected delay", 7.5 <= elapsed <= 10, True)
        report["simulated_timeout_elapsed_seconds"] = round(elapsed, 3)


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from apps.accounts.models import Profile, StaffAccess, User
    from apps.assistant_evaluation.fixture import seed_catalog
    from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate

    report["source_manifest_before"] = source_manifest()
    fixture = seed_catalog()
    seed_packages(fixture)
    seed_runtime_categories()
    owner, other, authority, foreign, logout, operations, finance, history = [
        User.objects.get(username=f"fixture{i}") for i in (5, 7, 13, 15, 17, 9, 11, 39)
    ]
    StaffAccess.objects.filter(user=operations).update(grants=["operations"])
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    Profile.objects.filter(user__in=[owner, authority, history]).update(phone="+970599000000")
    set_booking_gate(manager, True)
    day = next_rental_day(5)
    verify_postman(proxy_port, owner, other, day, check, report)
    verify_authority(
        proxy_port, manager, authority, foreign, fixture["models"]["luma-p7"], day, check, report
    )
    verify_cleanup(proxy_port, logout, day, check)
    verify_quota_and_cleanup(proxy_port, User.objects.get(username="fixture91"), day, check, report)
    actors = [User.objects.get(username=f"fixture{i}") for i in range(100, 260)]
    verify_failures(actors[135:150], day, check, report)
    before_growth = tool_query_counts(day)
    seed_history(fixture, history, finance, operations, day, report)
    report["fixture"]["packages"] = 30
    from apps.catalog.models import Category, Sector

    report["fixture"]["categories"] = Category.objects.count()
    report["fixture"]["sectors"] = Sector.objects.count()
    report["fixture"]["published_sectors"] = Sector.objects.filter(published=True).count()
    report["fixture"]["frozen_evaluation_packages"] = 2
    report["tool_queries_before_history_growth"] = before_growth
    report["tool_queries_after_history_growth"] = tool_query_counts(day)
    check(
        "tool query counts do not grow with unrelated domain history",
        report["tool_queries_after_history_growth"],
        before_growth,
    )
    report["benchmarks_skipped"] = functional_only
    if not functional_only:
        benchmark_catalog(web_port, day, check, report)
        benchmark_booking_under_slow_fake(actors, operations, finance, fixture, day, check, report)
    report["scope"] = "Local fake only; zero external provider calls or spending."
    report["source_manifest_after"] = source_manifest()
    check(
        "runtime application/fixture/Postman source remains stable",
        report["source_manifest_after"],
        report["source_manifest_before"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(
        ISOLATED_ASSISTANT="true",
        ISOLATED_TOPUPS="true",
        ISOLATED_SUPPORT="true",
        ASSISTANT_ACCOUNTING=json.dumps(ACCOUNTING),
        ASSISTANT_FAKE_SCENARIO="default",
        ASSISTANT_FAKE_DELAY="0",
    )
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        catalog_scenario=scenario,
        scenario_name="slice12",
    )
