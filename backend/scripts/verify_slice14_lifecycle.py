"""Continue the same disposable14 booking through physical and financial closure."""

import gc
import json
import os
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from verify_slice01 import BACKEND, Client, wait_until
from verify_slice02 import matches_example, resolve
from verify_slice04 import curl
from verify_slice07 import stage_pickup_window
from verify_slice11 import scanner


def require_disposable():
    from django.db import connection

    if not connection.settings_dict["NAME"].startswith("rentiva_slice14_"):
        raise RuntimeError("Slice14 fixture changes require its disposable database.")


def stop_broker(variables, check):
    from django.conf import settings
    from redis import Redis

    require_disposable()
    parsed = urlparse(settings.REDIS_URL)
    if parsed.hostname != "127.0.0.1" or not parsed.port:
        raise RuntimeError("Only the disposable loopback Redis may be stopped.")
    client = Client(variables["base_url"], variables["journey_token"])
    check("connected stack ready before outage", client.request("GET", "/api/ready/")[0], 200)
    check(
        "connected dependencies healthy before outage",
        client.request("GET", "/api/health/")[0],
        200,
    )
    Redis.from_url(settings.REDIS_URL).shutdown(nosave=True)
    check("ready survives actual Redis outage", client.request("GET", "/api/ready/")[0], 200)
    check(
        "dependency health detects actual Redis outage",
        client.request("GET", "/api/health/")[0],
        503,
    )


def step(folder, number, variables, check, *, captures=None, receipt=None):
    item = folder["item"][number - 1]
    status, data, headers = curl(item["request"], variables, receipt=receipt)
    expected = item["response"][0]
    label = folder["name"].split(" — ")[0] + " " + item["name"]
    check(label, status, expected["code"])
    check(label + " no shared cache", b"no-store" in headers.lower(), True)
    for name, path in (captures or {}).items():
        value = data
        for field in path:
            value = value[field]
        variables[name] = value
    check(
        label + " documented fields",
        matches_example(data, json.loads(resolve(expected["body"], variables))),
        True,
    )
    return data


def verify_operations(folder, variables, manager, owner, check, report):
    from apps.accounts.models import User
    from apps.catalog.models import EquipmentModel
    from apps.catalog.services import publish_price
    from apps.rentals.calendar import RentalCalendar
    from apps.rentals.models import Allocation, Booking, ReturnRecord, Revision, Unit
    from apps.rentals.services import update_unit
    from apps.wallet.models import Wallet
    from apps.wallet.test_fixtures import receipt

    require_disposable()
    booking = Booking.objects.get(pk=variables["journey_booking_id"])
    original = booking.current_revision
    saved_agreement = original.agreement
    calendar = RentalCalendar.from_configuration(original.operating_version.configuration)
    amend_day = calendar.next_workday(date.fromisoformat(variables["journey_guest_day"]))
    variables.update(
        journey_amend_day=str(amend_day), journey_extend_day=str(calendar.next_workday(amend_day))
    )
    model = EquipmentModel.objects.get(slug="alpha-7")
    units = list(Unit.objects.filter(model=model).order_by("pk"))
    ops = User.objects.get(username="fixture9")
    variables.update(journey_unit_a=units[0].pk, journey_unit_b=units[1].pk)
    publish_price(manager, model.pk, 150, 500)
    wallet = Wallet.objects.get(owner=owner)
    before = (wallet.available_minor, wallet.held_minor, wallet.entries.count())
    step(folder, 1, variables, check)
    preview = step(
        folder, 2, variables, check, captures={"journey_change_preview": ("preview_id",)}
    )
    check(
        "scheduled additions use current price",
        preview["difference"]["agreement"]["items"][0]["segments"][-1]["daily_minor"],
        "150",
    )
    update_unit(ops, units[1].pk, {"physical_state": "maintenance"})
    step(folder, 3, variables, check)
    wallet.refresh_from_db()
    booking.refresh_from_db()
    check("failed change keeps current revision", booking.current_revision_id, original.pk)
    check(
        "failed change keeps money and entry count",
        (wallet.available_minor, wallet.held_minor, wallet.entries.count()),
        before,
    )
    step(folder, 4, variables, check)
    update_unit(ops, units[1].pk, {"physical_state": "ready"})
    step(folder, 5, variables, check)
    step(folder, 6, variables, check)
    step(folder, 7, variables, check)
    operations = step(folder, 8, variables, check)
    variables.update(
        journey_slot_a=operations["slots"][0]["slot_id"],
        journey_slot_b=operations["slots"][1]["slot_id"],
    )
    photo = Path(os.environ["NOTIFICATION_FAKE_ROOT"]) / "synthetic-condition.png"
    photo.write_bytes(receipt("Synthetic damage evidence").read())
    step(folder, 9, variables, check, captures={"journey_condition_id": ("id",)}, receipt=photo)
    poll = folder["item"][9]["request"]
    wait_until(lambda: curl(poll, variables)[1].get("state") == "ready")
    step(folder, 10, variables, check)
    # The future booking is retimed only in this disposable fixture, never by API.
    current = Revision.objects.get(booking=booking, sequence=2)
    stage_pickup_window(current)
    report["fixture_retiming"] = ["saved current pickup window; original revision unchanged"]
    step(folder, 11, variables, check)
    check("failed preparation creates no allocation", Allocation.objects.count(), 0)
    step(folder, 12, variables, check)
    prepared = step(
        folder, 13, variables, check, captures={"journey_prepared_at": ("prepared_at",)}
    )
    check(
        "customer operational response hides team notes", "team_note" in json.dumps(prepared), False
    )
    step(folder, 14, variables, check)
    step(folder, 15, variables, check, captures={"journey_pickup_code": ("code",)})
    handed = step(folder, 16, variables, check)
    allocations = {row["slot_id"]: row["id"] for row in handed["allocations"]}
    variables.update(
        journey_allocation_a=allocations[variables["journey_slot_a"]],
        journey_allocation_b=allocations[variables["journey_slot_b"]],
    )
    step(folder, 17, variables, check)
    returned = step(folder, 18, variables, check)
    replay = step(folder, 19, variables, check)
    check("return replay recovers same physical record", replay["id"], returned["id"])
    step(folder, 20, variables, check)
    wallet.refresh_from_db()
    check("clear partial return releases only one deposit", wallet.held_minor, 500)
    extension = step(
        folder, 21, variables, check, captures={"journey_extend_preview": ("preview_id",)}
    )
    check(
        "outstanding extension adds no second deposit",
        extension["difference"]["new_deposit_minor"],
        "0",
    )
    expected_added = (date.fromisoformat(variables["journey_extend_day"]) - amend_day).days * 150
    check(
        "only outstanding slot gains new paid days",
        int(extension["difference"]["new_rent_minor"]),
        expected_added,
    )
    extended = step(folder, 22, variables, check)
    variables["journey_final_rent"] = int(extended["rent_minor"])
    step(folder, 23, variables, check)
    step(folder, 24, variables, check)
    step(folder, 25, variables, check)
    facts = step(folder, 26, variables, check)
    check("return inspection hides internal notes", "team_note" in json.dumps(facts), False)
    check(
        "exactly two physical returns",
        ReturnRecord.objects.filter(allocation__demand__booking=booking).count(),
        2,
    )
    check(
        "no outstanding allocation after returns",
        Allocation.objects.filter(demand__booking=booking, active=True).count(),
        0,
    )
    original.refresh_from_db()
    check(
        "catalog and later changes preserve original agreement", original.agreement, saved_agreement
    )
    check("connected booking has three immutable revisions", booking.revisions.count(), 3)


def verify_financial(folder, variables, manager, owner, check, report):
    from django.utils import timezone

    from apps.rentals.booking_fixtures import set_booking_gate
    from apps.wallet.models import (
        IndependentSettlement,
        LedgerEntry,
        RefundAttempt,
        RefundPart,
        SettlementRevision,
        Wallet,
    )
    from apps.wallet.tasks import scan_settlement_deadlines

    step(
        folder,
        1,
        variables,
        check,
        captures={
            "journey_case_id": ("case_id",),
            "journey_claim_s1": ("id",),
            "journey_claim_line_s1": ("lines", 0, "id"),
        },
    )
    step(folder, 2, variables, check, captures={"journey_dispute_s1": ("id",)})
    step(
        folder,
        3,
        variables,
        check,
        captures={"journey_claim_s2": ("id",), "journey_claim_line_s2": ("lines", 0, "id")},
    )
    step(folder, 4, variables, check)
    step(folder, 5, variables, check, captures={"journey_dispute_s2": ("id",)})
    step(folder, 6, variables, check)
    step(folder, 7, variables, check)
    require_disposable()
    current = SettlementRevision.objects.get(pk=variables["journey_claim_s2"])
    deadline = timezone.now() - timedelta(seconds=1)
    SettlementRevision.objects.filter(pk=current.pk).update(
        published_at=deadline - timedelta(days=10),
        deadline_exclusive_at=deadline,
        deadline_local_date=deadline.astimezone(ZoneInfo(current.timezone)).date(),
    )
    before = LedgerEntry.objects.count()
    for _ in range(2):
        task = scan_settlement_deadlines.delay()
        task.get(timeout=20)
        task.forget()
    current.refresh_from_db()
    check("real deadline worker flags human review", current.review_due, True)
    check("deadline worker does not collect money", LedgerEntry.objects.count(), before)
    report["fixture_retiming"].append(
        "current settlement deadline after both disputes, for explicit human decision"
    )
    step(folder, 8, variables, check)
    step(folder, 9, variables, check)
    remainder = IndependentSettlement.objects.get(case_id=variables["journey_case_id"])
    check("independent remainder after decision", remainder.amount_minor, 50)
    check("independent remainder is not secretly collected", remainder.collected_minor, 0)
    wallet = Wallet.objects.get(owner=owner)
    check("decision consumes only remaining deposit", wallet.held_minor, 0)
    step(folder, 10, variables, check)
    step(folder, 11, variables, check)
    step(folder, 12, variables, check)
    step(folder, 13, variables, check, captures={"journey_source_id": ("results", 0, "source_id")})
    step(folder, 14, variables, check)
    set_booking_gate(manager, False)
    step(folder, 15, variables, check, captures={"journey_refund_preview": ("preview_id",)})
    step(
        folder,
        16,
        variables,
        check,
        captures={"journey_refund_id": ("id",), "journey_refund_part": ("parts", 0, "id")},
    )
    step(folder, 17, variables, check)
    step(folder, 18, variables, check)
    step(
        folder,
        19,
        variables,
        check,
        captures={
            "journey_send_reference": ("attempt", "send_reference"),
            "journey_destination_id": ("destination_id",),
        },
    )
    step(folder, 20, variables, check)
    first_attempt = RefundPart.objects.get(pk=variables["journey_refund_part"]).attempt.pk
    step(folder, 21, variables, check)
    check(
        "unknown outcome recovers same send attempt",
        str(RefundPart.objects.get(pk=variables["journey_refund_part"]).attempt.pk),
        str(first_attempt),
    )
    step(folder, 22, variables, check)
    step(folder, 23, variables, check)
    step(folder, 24, variables, check)
    step(folder, 25, variables, check)
    check("one refund attempt", RefundAttempt.objects.count(), 1)
    check(
        "one external refund movement",
        wallet.entries.filter(kind=LedgerEntry.Kind.EXTERNAL_REFUND).count(),
        1,
    )


def verify_support(folder, variables, owner, check):
    from apps.accounts.models import StaffAccess, User
    from apps.notifications.models import Notification
    from apps.support.models import Message, MessageReceipt

    variables.update(journey_agent_id=User.objects.get(username="fixture13").pk)
    dispatcher = User.objects.get(username="fixture15")
    StaffAccess.objects.filter(user=dispatcher).update(grants=["support.assign"])
    from rest_framework_simplejwt.tokens import AccessToken

    variables["journey_dispatcher_token"] = str(AccessToken.for_user(dispatcher))
    step(folder, 1, variables, check, captures={"journey_conversation": ("id",)})
    step(folder, 2, variables, check)
    step(folder, 3, variables, check, captures={"journey_question_id": ("id",)})
    step(folder, 4, variables, check)
    check(
        "background fetch creates no read receipt",
        MessageReceipt.objects.filter(message_id=variables["journey_question_id"]).count(),
        0,
    )
    step(folder, 5, variables, check)
    step(folder, 6, variables, check, captures={"journey_support_after": ("after",)})
    step(folder, 7, variables, check, captures={"journey_reply_id": ("id",)})
    step(folder, 8, variables, check)
    step(folder, 9, variables, check)
    step(folder, 10, variables, check)
    step(folder, 11, variables, check)
    for number in range(12, 19):
        step(folder, number, variables, check)
    messages = Message.objects.filter(conversation_id=variables["journey_conversation"])
    check(
        "one visible staff reply after replay",
        messages.filter(from_staff=True, internal=False).count(),
        1,
    )
    check("one protected internal note", messages.filter(internal=True).count(), 1)
    check(
        "one account notice for actual support reply",
        Notification.objects.filter(
            recipient=owner,
            event__kind="support.reply",
            event__resource_ref=variables["journey_conversation"],
        ).count(),
        1,
    )
    check(
        "explicit display receipts only",
        MessageReceipt.objects.filter(message__in=messages).count(),
        2,
    )


def complete_journey(port, manager, owner, variables, check, report):
    from django.conf import settings
    from redis import Redis, RedisError

    from apps.notifications.local_provider import acceptance_count
    from apps.notifications.models import Delivery
    from apps.rentals.models import Booking
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import LedgerEntry, Wallet

    require_disposable()
    parsed = urlparse(settings.REDIS_URL)
    pending = Delivery.objects.filter(
        notification__recipient=owner,
        notification__event__kind__in=["booking.confirmed", "topup.approved"],
    )
    check("same connected confirmation and credit have two pending intents", pending.count(), 2)
    check(
        "outage consumes no confirmation attempts",
        list(pending.values_list("attempts", flat=True)),
        [0, 0],
    )
    wallet = Wallet.objects.get(owner=owner)
    before = wallet.entries.count()
    evidence = Path(os.environ["SLICE14_EVIDENCE_DIR"])
    evidence.mkdir(parents=True, exist_ok=True)
    process = None
    with (evidence / "runtime-redis-recovered.txt").open("w") as stream:
        try:
            process = subprocess.Popen(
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
                stdout=stream,
                stderr=subprocess.STDOUT,
            )

            def healthy():
                try:
                    return Redis.from_url(settings.REDIS_URL).ping()
                except RedisError:
                    return False

            wait_until(healthy)
            scanner(report)
            wait_until(lambda: pending.exclude(state="accepted").count() == 0, timeout=45)
            for delivery in pending:
                check(
                    "one independent provider acceptance: " + delivery.notification.event.kind,
                    acceptance_count(delivery.logical_key),
                    1,
                )
                check("one recovered delivery attempt", delivery.history.count(), 1)
            scanner(report)
            check("delivery recovery never repeats money", wallet.entries.count(), before)
            check(
                "delivery recovery keeps same booking",
                Booking.objects.filter(customer=owner).count(),
                1,
            )
            check(
                "dependencies healthy after recovery",
                Client(variables["base_url"]).request("GET", "/api/health/")[0],
                200,
            )
            report["connected_a16"] = (
                "Same worker-verified topup approved and same customer booking confirmed "
                "with Redis stopped; independent scanner/worker recovers both notices exactly once."
            )
            collection = json.loads(
                (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
            )
            folders = [
                folder for folder in collection["item"] if folder["name"].startswith("Slice 14 B")
            ]
            verify_operations(folders[0], variables, manager, owner, check, report)
            verify_financial(folders[1], variables, manager, owner, check, report)
            verify_support(folders[2], variables, owner, check)
            wallet.refresh_from_db()
            check(
                "final available equals original source minus rent and actual collections",
                wallet.available_minor,
                5000 - variables["journey_final_rent"] - 300 - 100,
            )
            check("no held money after claim decision and refund", wallet.held_minor, 0)
            check(
                "one connected booking through all phases",
                Booking.objects.filter(customer=owner).count(),
                1,
            )
            check(
                "one funding credit through all phases",
                wallet.entries.filter(kind=LedgerEntry.Kind.TOPUP).count(),
                1,
            )
            reconcile_wallet(wallet.pk)
            check("final source/ledger reconciliation", True, True)
            report["postman_requests"] += sum(len(folder["item"]) for folder in folders)
            report["checkpoint"] = (
                "14-B connected lifecycle/recovery functional proof; final14-C acceptance pending"
            )
            report["final_money"] = {
                "available_minor": wallet.available_minor,
                "held_minor": wallet.held_minor,
                "paid_rent_minor": variables["journey_final_rent"],
                "collected_settlement_minor": 300,
                "uncollected_independent_minor": 50,
                "external_refund_minor": 100,
            }
        finally:
            gc.collect()
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
