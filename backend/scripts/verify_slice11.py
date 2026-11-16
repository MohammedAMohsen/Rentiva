"""Exercise A11/A16 with a private fake provider and disposable real services."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from urllib.parse import urlparse
from uuid import uuid4

from verify_slice01 import BACKEND, Client, free_port, run, wait_until
from verify_slice02 import matches_example, seed_benchmark_catalog
from verify_slice04 import curl, seed_large_ledger
from verify_slice05 import seed_booking_history


def new_intent(owner, *, kind="topup.approved"):
    from django.utils import timezone

    from apps.notifications.models import Delivery, Event, Notification

    event = Event.objects.create(kind=kind, resource_ref=uuid4())
    notice = Notification.objects.create(event=event, recipient=owner)
    return Delivery.objects.create(notification=notice, channel="email", due_at=timezone.now())


def state(identifier):
    from apps.notifications.models import Delivery

    return Delivery.objects.get(pk=identifier).state


def scanner(report):
    process = subprocess.Popen(
        [sys.executable, "manage.py", "scan_deliveries"],
        cwd=BACKEND,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        stdout, stderr = process.communicate(timeout=45)
    except subprocess.TimeoutExpired:
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pid, state, wait_event_type, wait_event, pg_blocking_pids(pid), "
                "left(query, 100) FROM pg_stat_activity WHERE datname = current_database() "
                "AND pid <> pg_backend_pid()"
            )
            activity = cursor.fetchall()
        process.kill()
        stdout, stderr = process.communicate()
        report.setdefault("scanner_timeouts", []).append(
            {"load": os.getloadavg(), "activity": activity, "stdout": stdout, "stderr": stderr}
        )
        raise
    report.setdefault("scanner_runs", []).append(
        {
            "exit_code": process.returncode,
            "stdout": stdout.strip(),
            "stderr": stderr.strip(),
        }
    )
    if process.returncode:
        raise RuntimeError("The independent scanner process failed.")


def verify_postman(port, owner, other, reviewer, staff, check, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess
    from apps.notifications.dispatch import wake_delivery
    from apps.notifications.local_provider import acceptance_count, configure

    delivery, foreign = new_intent(owner), new_intent(other)
    configure(delivery.logical_key, "accept_lost", matching=False)
    wake_delivery(delivery.pk)
    wait_until(lambda: state(delivery.pk) == "unknown")
    check(
        "independent provider acceptance precedes local unknown result",
        acceptance_count(delivery.logical_key),
        1,
    )
    attempt = delivery.history.get()
    variables = {
        "base_url": f"http://127.0.0.1:{port}",
        "notification_id": delivery.notification_id,
        "foreign_notification_id": foreign.notification_id,
        "delivery_id": delivery.pk,
        "attempt_id": str(attempt.pk),
    }
    for key, user in (
        ("notification_owner_token", owner),
        ("notification_other_token", other),
        ("delivery_reviewer_token", reviewer),
        ("notification_staff_token", staff),
    ):
        variables[key] = str(AccessToken.for_user(user))
    collection = json.loads(
        (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
    )
    folder = next(item for item in collection["item"] if item["name"].startswith("Slice 11 "))
    for number, item in enumerate(folder["item"], 1):
        if number == 16:
            StaffAccess.objects.filter(user=reviewer).update(grants=[])
        if number == 17:
            StaffAccess.objects.filter(user=reviewer).update(grants=["notifications.review"])
        status, body, headers = curl(item["request"], variables)
        example = item["response"][0]
        check(item["name"], status, example["code"])
        check(f"Postman {number:02} body", matches_example(body, json.loads(example["body"])), True)
        check(f"Postman {number:02} private cache", b"no-store" in headers.lower(), True)
    check("manual matching never sends again", acceptance_count(delivery.logical_key), 1)
    check("manual matching retains one attempt", delivery.history.count(), 1)
    report["postman_requests"] = len(folder["item"])


def verify_recovery(owner, check, report):
    from django.utils import timezone

    from apps.notifications.dispatch import claim_queue, dispatch_delivery, wake_delivery
    from apps.notifications.local_provider import acceptance_count, configure
    from apps.notifications.models import Delivery
    from apps.notifications.services import record_result

    with patch("apps.notifications.dispatch.wake_delivery"):
        notice = record_result("topup.approved", uuid4(), owner.pk)
    lost = Delivery.objects.get(notification=notice)
    check("lost post-commit signal leaves durable pending intent", lost.state, "pending")
    scanner(report)
    wait_until(lambda: state(lost.pk) == "accepted")
    check("independent scanner recovers lost signal", acceptance_count(lost.logical_key), 1)
    queued = new_intent(owner)
    old_token = claim_queue(queued.pk)
    Delivery.objects.filter(pk=queued.pk).update(lease_until=timezone.now() - timedelta(seconds=1))
    scanner(report)
    wait_until(lambda: state(queued.pk) == "accepted")
    dispatch_delivery(queued.pk, old_token)
    check(
        "lost queued task and stale duplicate accept only once",
        acceptance_count(queued.logical_key),
        1,
    )
    check("queue loss does not spend a channel attempt", queued.history.count(), 1)

    temporary = new_intent(owner)
    configure(temporary.logical_key, "temporary")
    wake_delivery(temporary.pk)
    wait_until(lambda: temporary.history.exists() and state(temporary.pk) == "pending")
    temporary.refresh_from_db()
    check("known temporary failure owns retry in PostgreSQL", temporary.attempts, 1)
    gap = (temporary.available_at - temporary.history.get().resolved_at).total_seconds()
    check("first retry uses approved 60-second gap", gap, 60)
    configure(temporary.logical_key, "accept")
    # Fixture staging avoids waiting a policy minute; the saved policy gap was checked above.
    Delivery.objects.filter(pk=temporary.pk).update(available_at=timezone.now())
    scanner(report)
    wait_until(lambda: state(temporary.pk) == "accepted")
    check("known non-acceptance can retry once safely", acceptance_count(temporary.logical_key), 1)
    check("known failure then acceptance retain both attempts", temporary.history.count(), 2)

    lost_rejection = new_intent(owner)
    configure(lost_rejection.logical_key, "temporary_lost")
    wake_delivery(lost_rejection.pk)
    wait_until(lambda: state(lost_rejection.pk) == "unknown")
    scanner(report)
    wait_until(lambda: state(lost_rejection.pk) == "pending")
    check(
        "authoritative same-attempt rejection resolves unknown without sending",
        lost_rejection.history.count(),
        1,
    )
    permanent = new_intent(owner)
    configure(permanent.logical_key, "permanent")
    wake_delivery(permanent.pk)
    wait_until(lambda: state(permanent.pk) == "needs_review")
    check("permanent rejection is visible for review", permanent.history.count(), 1)


def verify_broker_outage(port, manager, owner, operations, finance, check, report, start):
    from django.conf import settings
    from redis import Redis, RedisError
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.files.models import FileObject
    from apps.notifications.local_provider import acceptance_count
    from apps.notifications.models import Delivery, Notification
    from apps.rentals.booking_fixtures import fund_wallet, next_rental_day, set_booking_gate
    from apps.rentals.models import Booking, Unit
    from apps.rentals.quotes import create_phone_quote
    from apps.rentals.test_capacity import make_model
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import LedgerEntry
    from apps.wallet.test_fixtures import match_values, upload_proof

    set_booking_gate(manager, True)
    model = make_model("delivery-outage-camera")
    Unit.objects.create(model=model, asset_no="delivery-outage-unit")
    wallet = fund_wallet(owner, finance, 10000)
    quote = create_phone_quote(
        operations,
        owner.pk,
        next_rental_day(),
        next_rental_day(),
        [{"model": model.slug, "quantity": 1}],
        {"kind": "personal"},
    )
    proof = upload_proof(owner, text="Synthetic outage transfer")
    wait_until(lambda: FileObject.objects.get(pk=proof.pk).state == "ready")
    client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(owner)))
    check("ready before isolated broker outage", client.request("GET", "/api/ready/")[0], 200)
    check(
        "dependency health before isolated broker outage",
        client.request("GET", "/api/health/")[0],
        200,
    )
    parsed = urlparse(settings.REDIS_URL)
    if parsed.hostname != "127.0.0.1" or not parsed.port:
        raise RuntimeError("Only this verifier's disposable Redis may be stopped.")
    Redis.from_url(settings.REDIS_URL).shutdown(nosave=True)
    check(
        "ready remains healthy with real Redis stopped",
        client.request("GET", "/api/ready/")[0],
        200,
    )
    check(
        "dependency health degrades with real Redis stopped",
        client.request("GET", "/api/health/")[0],
        503,
    )
    body = {"quote_id": str(quote.public_id), "revision": quote.revision}
    status, result, _ = client.request(
        "POST", "/api/v1/bookings/", body, headers={"Idempotency-Key": "slice11-outage-booking"}
    )
    check("authorized booking commits behind Nginx during outage", status, 201)
    booking_id = result["booking_id"]
    check(
        "outage booking replay is a read",
        client.request(
            "POST", "/api/v1/bookings/", body, headers={"Idempotency-Key": "slice11-outage-booking"}
        )[0],
        200,
    )
    topup_body = {
        "evidence_id": str(proof.public_id),
        "requested_minor": "12500",
        "submitted_reference": "00110071",
    }
    status, topup, _ = client.request("POST", "/api/v1/topups/", topup_body)
    check("authorized topup submission commits during outage", status, 201)
    finance_client = Client(client.base_url, str(AccessToken.for_user(finance)))
    topup_path = f"/api/v1/staff/topups/{topup['id']}/"
    values = match_values("00110071", 12500)
    values["transferred_on"] = str(values["transferred_on"])
    values["amount_minor"] = str(values["amount_minor"])
    status, matched, _ = finance_client.request("POST", topup_path + "match/", values)
    check("finance matches synthetic topup during outage", status, 200)
    status, _, _ = finance_client.request(
        "POST", topup_path + "approve/", {"review_id": matched["review"]["id"]}
    )
    check("finance approval commits one credit during outage", status, 200)
    topup_delivery = Delivery.objects.get(
        notification__event__kind="topup.approved", notification__event__resource_ref=topup["id"]
    )
    check("outage topup result leaves a durable pending channel", topup_delivery.state, "pending")
    notice = Notification.objects.get(
        event__kind="booking.confirmed", event__resource_ref=booking_id
    )
    delivery = Delivery.objects.get(notification=notice)
    check(
        "outage leaves one site notice",
        Notification.objects.filter(event__resource_ref=booking_id).count(),
        1,
    )
    check("outage delivery remains pending", delivery.state, "pending")
    check("broker failure consumes no channel attempt", delivery.attempts, 0)
    before = LedgerEntry.objects.filter(wallet=wallet).count()
    start(
        [
            shutil.which("redis-server"),
            "--bind",
            "127.0.0.1",
            "--port",
            str(parsed.port),
            "--save",
            "",
            "--appendonly",
            "no",
            "--dir",
            settings.NOTIFICATION_FAKE_ROOT,
        ],
        "redis-recovered",
    )

    def redis_healthy():
        try:
            return Redis.from_url(settings.REDIS_URL).ping()
        except RedisError:
            return False

    wait_until(redis_healthy)
    scanner(report)
    wait_until(lambda: state(delivery.pk) == "accepted", timeout=35)
    wait_until(lambda: state(topup_delivery.pk) == "accepted", timeout=35)
    check(
        "recovery accepts topup notice without a second credit",
        acceptance_count(topup_delivery.logical_key),
        1,
    )
    check(
        "recovered broker/worker/scanner accepts pending notice",
        acceptance_count(delivery.logical_key),
        1,
    )
    scanner(report)
    check(
        "recovery repeats no ledger effect",
        LedgerEntry.objects.filter(wallet=wallet).count(),
        before,
    )
    check("recovery repeats no booking", Booking.objects.filter(pk=booking_id).count(), 1)
    check("recovered dependency health", client.request("GET", "/api/health/")[0], 200)
    check("recovered readiness", client.request("GET", "/api/ready/")[0], 200)
    reconcile_wallet(wallet.pk)
    report["a16"] = (
        "Real isolated Redis outage/recovery with Nginx, committed booking/topup, "
        "durable pending notice and no repeated financial effect."
    )


def verify_worker_death(owner, check, report, start):
    from django.utils import timezone

    from apps.notifications.dispatch import wake_delivery
    from apps.notifications.local_provider import acceptance_count, configure
    from apps.notifications.models import Delivery

    for index, mode in enumerate(("die_after_accept", "die_before_accept"), 1):
        delivery = new_intent(owner)
        configure(delivery.logical_key, mode)
        wake_delivery(delivery.pk)
        wait_until(lambda delivery=delivery: state(delivery.pk) == "sending")
        if mode == "die_after_accept":
            wait_until(lambda delivery=delivery: acceptance_count(delivery.logical_key) == 1)
        from apps.notifications.local_provider import exit_record

        attempt_id = delivery.history.get().pk
        wait_until(lambda attempt_id=attempt_id: exit_record(attempt_id) is not None)
        pid, _ = exit_record(attempt_id)

        def exited(pid=pid):
            status = Path(f"/proc/{pid}/stat")
            return not status.exists() or status.read_text().rsplit(")", 1)[1].strip().startswith(
                "Z"
            )

        wait_until(exited)
        check(f"{mode}: worker process actually exited before expiry staging", exited(), True)
        # Stage only lease expiry, after observing the process exit, to avoid a minute wait.
        Delivery.objects.filter(pk=delivery.pk).update(
            lease_until=timezone.now() - timedelta(seconds=1)
        )
        start(
            [
                sys.executable,
                "-m",
                "celery",
                "-A",
                "config",
                "worker",
                "--pool=solo",
                "--loglevel=WARNING",
                "--without-gossip",
                "--without-mingle",
                "--without-heartbeat",
            ],
            f"worker-recovered-{index}",
        )
        scanner(report)
        expected = "accepted" if mode == "die_after_accept" else "needs_review"
        wait_until(
            lambda delivery=delivery, expected=expected: state(delivery.pk) == expected, timeout=35
        )
        check(f"{mode}: same started attempt is reconciled", delivery.history.count(), 1)
        check(
            f"{mode}: no blind duplicate acceptance",
            acceptance_count(delivery.logical_key),
            1 if mode == "die_after_accept" else 0,
        )
        scanner(report)
        check(f"{mode}: repeated scan never adds an attempt", delivery.history.count(), 1)
    report["worker_death"] = (
        "Real solo-worker exit before/after independent fake acceptance; "
        "expiry staged after observing the process exit."
    )


def verify_reminder_revisions(owner, operations, check, report):
    from django.utils import timezone

    from apps.notifications.local_provider import acceptance_count
    from apps.notifications.models import Delivery, Reminder
    from apps.notifications.reminders import emit_due_reminders
    from apps.rentals.booking import confirm_booking
    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.calendar import RentalCalendar
    from apps.rentals.changes import commit_change, preview_change
    from apps.rentals.models import Unit
    from apps.rentals.quotes import create_phone_quote
    from apps.rentals.test_capacity import make_model

    model = make_model("delivery-reminder-camera")
    Unit.objects.create(model=model, asset_no="delivery-reminder-unit")
    day = next_rental_day()
    quote = create_phone_quote(
        operations, owner.pk, day, day, [{"model": model.slug, "quantity": 1}], {"kind": "personal"}
    )
    revision, _ = confirm_booking(
        owner, quote.public_id, quote.revision, "slice11-reminder-booking"
    )
    old = Reminder.objects.get(booking_id=revision.booking_id)
    Reminder.objects.filter(pk=old.pk).update(due_at=timezone.now() - timedelta(seconds=1))
    emit_due_reminders()
    old.refresh_from_db()
    pending = Delivery.objects.get(notification__event=old.event)
    calendar = RentalCalendar.from_configuration(revision.operating_version.configuration)
    preview = preview_change(
        owner, revision.booking_id, 1, "amend", {"end_date": str(calendar.next_workday(day))}
    )
    result, _ = commit_change(owner, revision.booking_id, preview.pk, "slice11-reminder-amendment")
    scanner(report)
    wait_until(lambda: state(pending.pk) == "suppressed")
    check(
        "real worker suppresses old reminder after saved revision changes",
        pending.history.count(),
        0,
    )
    current = Reminder.objects.get(
        booking_id=revision.booking_id, revision=result, cancelled_at__isnull=True
    )
    Reminder.objects.filter(pk=current.pk).update(due_at=timezone.now() - timedelta(seconds=1))
    scanner(report)
    current.refresh_from_db()
    fresh = Delivery.objects.get(notification__event=current.event)
    wait_until(lambda: state(fresh.pk) == "accepted")
    check(
        "real scanner/worker dispatches current useful reminder",
        acceptance_count(fresh.logical_key),
        1,
    )


def benchmark(port, owner, other, reviewer, finance, operations, manager, check, report):
    from django.db import connection
    from django.utils import timezone
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.catalog.models import EquipmentModel
    from apps.notifications.models import Delivery, Event, Notification
    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.quotes import create_phone_quote
    from apps.support.models import Conversation, Message

    seed_benchmark_catalog()
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    day = next_rental_day(5)
    quote = create_phone_quote(
        operations,
        owner.pk,
        day,
        day,
        [{"model": models[0].slug, "quantity": 1}],
        {"kind": "personal"},
    )
    seed_booking_history(owner, quote, models, day)
    ledger_entries = seed_large_ledger(User.objects.get(username="fixture39"), finance)
    conversations = Conversation.objects.bulk_create(Conversation(owner=owner) for _ in range(100))
    Message.objects.bulk_create(
        Message(
            conversation=c,
            sender=owner,
            seq=i + 1,
            body="Synthetic benchmark",
            client_key=f"bench-{i}",
            request_hash="fixture",
        )
        for c in conversations
        for i in range(100)
    )
    for _ in range(100):
        new_intent(owner)
        new_intent(other)
    for recipient in (owner, other):
        historical = Event.objects.bulk_create(
            Event(kind="topup.approved", resource_ref=uuid4()) for _ in range(10000)
        )
        Notification.objects.bulk_create(
            Notification(event=event, recipient=recipient, read_at=timezone.now())
            for event in historical
        )
    report["fixture"].update(
        sectors=3,
        categories=30,
        models=300,
        units=1500,
        packages=30,
        accounts=500,
        historical_bookings=5000,
        ledger_entries=ledger_entries,
        conversations=100,
        messages=10000,
        benchmark_notice_pairs=100,
        historical_read_notices_per_account=10000,
    )
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    report["unread_query_plan"] = Notification.objects.filter(
        recipient=owner, read_at__isnull=True
    ).explain()
    second_reviewer = User.objects.get(username="fixture171")
    StaffAccess.objects.filter(user=second_reviewer).update(grants=["notifications.review"])
    detail_id = Delivery.objects.filter(attempts__gt=0).first().pk
    for concurrency in (1, 5):
        customer = owner if concurrency == 1 else other
        reader = reviewer if concurrency == 1 else second_reviewer
        for label, actor, path in (
            ("notification inbox", customer, "/api/v1/notifications/"),
            ("unread count", customer, "/api/v1/notifications/unread/"),
            ("delivery review", reader, "/api/v1/staff/deliveries/"),
            ("delivery detail", reader, f"/api/v1/staff/deliveries/{detail_id}/"),
        ):
            client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(actor)))

            def measure(_, client=client, path=path, label=label):
                started = perf_counter()
                status, _, _ = client.request("GET", path)
                if status != 200:
                    raise AssertionError(f"Benchmark {label}: HTTP {status}")
                return (perf_counter() - started) * 1000

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, range(20)))
                durations = sorted(pool.map(measure, range(100)))
            report["benchmarks"].append(
                dict(
                    route=label,
                    concurrency=concurrency,
                    warmup=20,
                    samples=100,
                    p50_ms=round(durations[49], 2),
                    p95_ms=round(durations[94], 2),
                    target_p95_ms=250,
                )
            )
            check(f"{label} p95 concurrency {concurrency}", durations[94] <= 250, True)
    benchmark_mutations(port, report, check)


def benchmark_mutations(port, report, check):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.notifications.dispatch import dispatch_delivery
    from apps.notifications.local_provider import configure

    actors = list(
        User.objects.filter(username__in=[f"fixture{i}" for i in range(50, 170)]).order_by("pk")
    )
    StaffAccess.objects.filter(user__in=actors).update(grants=["notifications.review"])
    report["fixture"]["mutation_actors"] = len(actors)
    report["fixture"]["mutation_cases_per_run"] = 120
    for concurrency in (1, 5):
        reads, matches = [], []
        for actor in actors:
            read = new_intent(actor)
            match = new_intent(actor)
            configure(match.logical_key, "accept_lost", matching=False)
            # Independent acceptance is setup, outside the timed API action.
            dispatch_delivery(match.pk)
            client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(actor)))
            reads.append((client, f"/api/v1/notifications/{read.notification_id}/read/", None))
            attempt = match.history.get()
            matches.append(
                (
                    client,
                    f"/api/v1/staff/deliveries/{match.pk}/match/",
                    {
                        "attempt_id": str(attempt.pk),
                        "outcome": "accepted",
                        "reason": "Independent synthetic acceptance record",
                        "evidence": f"local:{attempt.pk}",
                    },
                )
            )
        for label, requests, target in (
            ("notification read", reads, 250),
            ("delivery match", matches, 1000),
        ):

            def measure(index, requests=requests, label=label):
                client, path, body = requests[index]
                started = perf_counter()
                status, _, _ = client.request("POST", path, body)
                if status != 200:
                    raise AssertionError(f"Benchmark {label}: HTTP {status}")
                return (perf_counter() - started) * 1000

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, range(20)))
                durations = sorted(pool.map(measure, range(20, 120)))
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
            check(f"{label} p95 concurrency {concurrency}", durations[94] <= target, True)


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from django.conf import settings
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User

    owner, other, reviewer, operations, finance = [
        User.objects.get(username=f"fixture{number}") for number in (5, 7, 9, 11, 13)
    ]
    Profile.objects.filter(user__in=[owner, other]).update(phone="+970599000000")
    for actor, grants in (
        (reviewer, ["notifications.review"]),
        (operations, ["operations"]),
        (finance, ["finance"]),
    ):
        StaffAccess.objects.filter(user=actor).update(grants=grants)
    processes, streams = [], []
    output_dir = Path(os.environ["SLICE11_EVIDENCE_DIR"])
    output_dir.mkdir(parents=True, exist_ok=True)

    def start(command, label):
        stream = (output_dir / f"runtime-{label}.txt").open("w")
        streams.append(stream)
        process = subprocess.Popen(
            command, cwd=BACKEND, env=os.environ.copy(), stdout=stream, stderr=subprocess.STDOUT
        )
        processes.append(process)
        return process

    try:
        verify_postman(proxy_port, owner, other, reviewer, operations, check, report)
        verify_recovery(owner, check, report)
        verify_broker_outage(proxy_port, manager, owner, operations, finance, check, report, start)
        verify_worker_death(owner, check, report, start)
        verify_reminder_revisions(owner, operations, check, report)
        runserver_port = free_port()
        start(
            [sys.executable, "manage.py", "runserver", "--noreload", f"127.0.0.1:{runserver_port}"],
            "runserver",
        )
        client = Client(f"http://127.0.0.1:{runserver_port}", str(AccessToken.for_user(owner)))
        wait_until(lambda: client.request("GET", "/api/ready/")[0] == 200)
        check(
            "runserver own notification API",
            client.request("GET", "/api/v1/notifications/")[0],
            200,
        )
        check(
            "runserver own unread API",
            client.request("GET", "/api/v1/notifications/unread/")[0],
            200,
        )
        mail_files = list((Path(settings.NOTIFICATION_FAKE_ROOT) / "mailbox").glob("*"))
        check("real worker writes private file mailbox", bool(mail_files), True)
        check(
            "private mailbox files are mode 0600",
            all(path.stat().st_mode & 0o777 == 0o600 for path in mail_files),
            True,
        )
        report["benchmarks_skipped"] = functional_only
        if not functional_only:
            benchmark(web_port, owner, other, reviewer, finance, operations, manager, check, report)
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        for stream in streams:
            stream.close()
        for path in output_dir.glob("runtime-*.txt"):
            contents = re.sub(r"eyJ[\w-]+\.eyJ[\w-]+\.[\w-]+", "<redacted>", path.read_text())
            path.write_text(contents)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="rentiva-notification-provider-") as provider:
        os.environ.update(
            ISOLATED_NOTIFICATIONS="true",
            ISOLATED_TOPUPS="true",
            ISOLATED_SUPPORT="true",
            NOTIFICATION_FAKE_ROOT=provider,
            SLICE11_EVIDENCE_DIR=str(args.output.resolve().parent),
        )
        run(
            args.output.resolve(),
            functional_only=args.functional_only,
            catalog_scenario=scenario,
            scenario_name="slice11",
        )
