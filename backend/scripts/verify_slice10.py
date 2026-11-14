"""Run support/Postman HTTP and worker checks in disposable local services."""

import argparse
import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

from verify_slice01 import BACKEND, Client, run, wait_until
from verify_slice02 import curl_postman, matches_example, seed_benchmark_catalog
from verify_slice04 import seed_large_ledger
from verify_slice05 import seed_booking_history


def benchmark(port, owner, agent, manager, report):
    from django.db import connection
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate
    from apps.rentals.quotes import create_phone_quote
    from apps.support.models import Conversation, Message
    from apps.support.services import assign_conversation, create_conversation

    seed_benchmark_catalog()
    finance = User.objects.get(username="fixture31")
    operations = User.objects.get(username="fixture33")
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    StaffAccess.objects.filter(user=operations).update(grants=["operations"])
    history_owner = User.objects.get(username="fixture39")
    Profile.objects.filter(user=history_owner).update(phone="+970599000000")
    set_booking_gate(manager, True)
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    day = next_rental_day(5)
    quote = create_phone_quote(
        operations,
        history_owner.pk,
        day,
        day,
        [{"model": models[0].slug, "quantity": 1}],
        {"kind": "personal"},
    )
    seed_booking_history(history_owner, quote, models, day)
    entries = seed_large_ledger(history_owner, finance)
    report["fixture"].update(
        sectors=3,
        categories=30,
        models=300,
        units=1500,
        packages=30,
        historical_bookings=5000,
        ledger_entries=entries,
    )
    conversations = [create_conversation(owner) for _ in range(100)]
    for conversation in conversations:
        assign_conversation(manager, conversation.pk, agent.pk)
    Message.objects.bulk_create(
        [
            Message(
                conversation=conversation,
                sender=owner,
                seq=number + 1,
                body="Synthetic message",
                client_key=f"fixture-{number}",
                request_hash="fixture",
            )
            for conversation in conversations
            for number in range(100)
        ]
    )
    Conversation.objects.filter(pk__in=[c.pk for c in conversations]).update(next_seq=101)
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    report["fixture"].update(conversations=100, messages=10000)
    # Different accounts avoid counting the two concurrency runs against a single throttle bucket.
    for concurrency in (1, 5):
        viewer = owner if concurrency == 1 else agent
        client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(viewer)))
        for label, path in (
            ("support message page", f"/api/v1/conversations/{conversations[0].pk}/messages/"),
            ("support conversation list", "/api/v1/conversations/"),
        ):

            def measure(_, client=client, path=path, label=label):
                started = perf_counter()
                status, _, _ = client.request("GET", path)
                if status != 200:
                    raise AssertionError(f"{label}: HTTP {status}")
                return (perf_counter() - started) * 1000

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, range(20)))
                times = sorted(pool.map(measure, range(100)))
            report["benchmarks"].append(
                dict(
                    route=label,
                    concurrency=concurrency,
                    warmup=20,
                    samples=100,
                    p50_ms=round(times[49], 2),
                    p95_ms=round(times[94], 2),
                    target_p95_ms=250,
                )
            )
            if times[94] > 250:
                raise AssertionError(f"{label} exceeded p95 target")
    benchmark_replies(port, manager, report)
    benchmark_files(port, manager, report)
    report["fixture"]["accounts"] = User.objects.count()


def benchmark_files(port, manager, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.files.models import FileObject
    from apps.files.services import create_upload
    from apps.support.services import assign_conversation, create_conversation, send_message
    from apps.wallet.test_fixtures import receipt

    owner = User.objects.get(username="fixture40")
    agent = User.objects.get(username="fixture41")
    StaffAccess.objects.filter(user=agent).update(grants=["support"])
    conversation = create_conversation(owner)
    assign_conversation(manager, conversation.pk, agent.pk)
    for concurrency, actor in ((1, owner), (5, agent)):
        image = create_upload(actor, receipt("Benchmark support image"), "support_image")
        wait_until(lambda image_id=image.pk: FileObject.objects.get(pk=image_id).state == "ready")
        send_message(
            actor,
            conversation.pk,
            f"benchmark-file-{concurrency}",
            "Benchmark image",
            files=[image.public_id],
            internal=actor.pk == agent.pk,
        )
        client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(actor)))
        for label, path in (
            ("linked support file metadata", f"/api/v1/files/{image.public_id}/"),
            ("support image descriptor", f"/api/v1/support/attachments/{image.public_id}/"),
        ):

            def measure(_, client=client, path=path, label=label):
                start = perf_counter()
                status, _, _ = client.request("GET", path)
                if status != 200:
                    raise AssertionError(f"{label}: HTTP {status}")
                return (perf_counter() - start) * 1000

            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(measure, range(20)))
                times = sorted(pool.map(measure, range(100)))
            report["benchmarks"].append(
                dict(
                    route=label,
                    concurrency=concurrency,
                    warmup=20,
                    samples=100,
                    p50_ms=round(times[49], 2),
                    p95_ms=round(times[94], 2),
                    target_p95_ms=250,
                )
            )
            if times[94] > 250:
                raise AssertionError(f"{label} exceeded the private file p95 target")
    report["fixture"]["file_benchmark_conversations"] = 1
    report["fixture"]["file_benchmark_images"] = 2


def benchmark_replies(port, manager, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.support.services import assign_conversation, create_conversation

    rows = []
    for number in range(100):
        agent = User.objects.get(username=f"fixture{100 + number}")
        owner = User.objects.get(username=f"fixture{200 + number}")
        StaffAccess.objects.filter(user=agent).update(grants=["support"])
        conversation = create_conversation(owner)
        assign_conversation(manager, conversation.pk, agent.pk)
        rows.append(
            (
                Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(agent))),
                f"/api/v1/conversations/{conversation.pk}/messages/",
            )
        )
    for concurrency in (1, 5):

        def measure(row, phase, index, concurrency=concurrency):
            client, path = row
            start = perf_counter()
            status, _, _ = client.request(
                "POST",
                path,
                {"body": "Benchmark visible reply"},
                headers={"Idempotency-Key": f"benchmark-{concurrency}-{phase}-{index}"},
            )
            if status != 201:
                raise AssertionError(f"Visible reply commit: HTTP {status}")
            return (perf_counter() - start) * 1000

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(measure, rows[:20], ["warmup"] * 20, range(20)))
            times = sorted(pool.map(measure, rows, ["measured"] * 100, range(100)))
        report["benchmarks"].append(
            dict(
                route="visible support reply commit",
                concurrency=concurrency,
                warmup=20,
                samples=100,
                p50_ms=round(times[49], 2),
                p95_ms=round(times[94], 2),
                target_p95_ms=1000,
            )
        )
        if times[94] > 1000:
            raise AssertionError("Visible support reply exceeded p95 target")
    report["fixture"]["reply_benchmark_accounts"] = 100
    report["fixture"]["reply_benchmark_conversations"] = 100


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from datetime import timedelta

    from django.utils import timezone
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.files.models import FileObject
    from apps.files.services import create_upload
    from apps.files.tasks import cleanup_private_files
    from apps.notifications.models import Delivery, Notification
    from apps.support.models import MessageReceipt
    from apps.support.services import (
        assign_conversation,
        change_state,
        eligible_support_email,
        send_message,
    )
    from apps.wallet.test_fixtures import receipt

    owner, agent, assigner, other = [
        User.objects.get(username=f"fixture{n}") for n in (5, 7, 9, 11)
    ]
    StaffAccess.objects.filter(user=agent).update(grants=["support"])
    StaffAccess.objects.filter(user=assigner).update(grants=["support.assign"])

    def verify(condition, label):
        check(label, condition, True)

    variables = {"base_url": f"http://127.0.0.1:{proxy_port}", "agent_id": agent.pk}
    for name, user in (
        ("customer", owner),
        ("support", agent),
        ("assign", assigner),
        ("other", other),
    ):
        variables[f"{name}_token"] = str(AccessToken.for_user(user))
    collection = json.loads(
        (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
    )
    folder = next(
        item for item in collection["item"] if item["name"] == "Slice 10 — Support and receipts"
    )
    for item in folder["item"]:
        status = item["response"][0]["code"]
        response, content = curl_postman(
            item["request"], variables, Path("/tmp/unused-support-image")
        )
        verify(response == status, item["name"])
        body = json.loads(content)
        verify(
            matches_example(body, json.loads(item["response"][0]["body"])),
            "Success example: " + item["name"],
        )
        for example in item["response"][1:]:
            code, content = curl_postman(
                example["originalRequest"], variables, Path("/tmp/unused-support-image")
            )
            verify(
                code == example["code"]
                and matches_example(json.loads(content), json.loads(example["body"])),
                "Error example: " + item["name"],
            )

        if item["name"] == "Create general conversation":
            variables["conversation_id"] = body["id"]
        if item["name"] == "Account notifications":
            variables["notice_id"] = body["results"][0]["id"]
        if item["name"] == "Customer message":
            variables["question_id"] = body["id"]
        if item["name"] == "Visible reply":
            variables["reply_id"] = body["id"]
        if item["name"] in ("List conversations without reading", "Fetch displayed candidates"):
            verify(not MessageReceipt.objects.exists(), "Background/list fetch is unread")
        if item["name"] == "Reconnect visible messages":
            verify(
                len(body["results"]) == 2 and "Team-only" not in str(body),
                "Internal note stays hidden",
            )
            verify("seq" not in body["results"][0], "No internal sequence in output")
    verify(
        Notification.objects.filter(event__kind="support.reply").count() == 1,
        "One reply notice on replay",
    )
    delivery = Delivery.objects.select_related("notification__event").get(
        notification__event__kind="support.reply"
    )
    verify(
        not eligible_support_email(delivery, now=timezone.now() + timedelta(hours=1)),
        "Displayed reply suppresses optional email",
    )
    owner_client = Client(variables["base_url"], variables["customer_token"])
    staff_client = Client(variables["base_url"], variables["support_token"])
    other_client = Client(variables["base_url"], str(AccessToken.for_user(other)))
    path = f"/api/v1/conversations/{variables['conversation_id']}/messages/"
    verify(other_client.request("GET", path)[0] == 404, "Other account cannot fetch messages")
    cursor = owner_client.request("GET", path)[1]["after"]
    for number in range(23):
        send_message(
            agent, variables["conversation_id"], f"missed-{number}", "Missed visible reply"
        )
    count = 0
    while True:
        status, body, _ = owner_client.request("GET", path + f"?after={cursor}")
        verify(status == 200, "Reconnect batch authorized")
        count += len(body["results"])
        cursor = body["after"]
        if not body["has_more"]:
            break
    verify(count == 23, "Reconnect fetches all missed batches")
    boundary = "rentiva-support-image-boundary"
    raw = (
        (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="purpose"\r\n\r\nsupport_image\r\n'
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="support.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode()
        + receipt().read()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    status, uploaded, _ = owner_client.request(
        "POST",
        "/api/v1/files/",
        raw,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    verify(status == 202, "HTTP private support image upload")
    image = FileObject.objects.get(public_id=uploaded["id"])

    wait_until(lambda image_id=image.pk: FileObject.objects.get(pk=image_id).state == "ready")
    verify(
        FileObject.objects.get(pk=image.pk).verified_type == "image/png",
        "Real Celery validates private support image",
    )
    send_message(
        owner, variables["conversation_id"], "attachment", "Attached image", files=[image.public_id]
    )
    descriptor_path = f"/api/v1/support/attachments/{image.public_id}/"
    descriptor = staff_client.request("GET", descriptor_path)[1]
    verify(
        staff_client.request(
            "GET", descriptor["url"], headers={"X-File-Reference": descriptor["download_reference"]}
        )[0]
        == 200,
        "Current assignee downloads private image",
    )
    assign_conversation(assigner, variables["conversation_id"], None)
    verify(
        staff_client.request(
            "GET", descriptor["url"], headers={"X-File-Reference": descriptor["download_reference"]}
        )[0]
        == 404,
        "Old download reference loses assignment access",
    )
    orphan = create_upload(owner, receipt(), "support_image")
    wait_until(lambda: FileObject.objects.get(pk=orphan.pk).state == "ready")
    FileObject.objects.filter(pk=orphan.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
    cleanup_private_files.delay().get(timeout=15)
    verify(
        not FileObject.objects.filter(pk=orphan.pk).exists(), "Real worker cleans expired orphan"
    )
    change_state(owner, variables["conversation_id"], "closed")
    if not functional_only:
        benchmark(web_port, other, agent, assigner, report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(ISOLATED_SUPPORT="true", ISOLATED_TOPUPS="true")
    run(
        args.output.resolve(),
        functional_only=args.functional_only,
        catalog_scenario=scenario,
        scenario_name="slice10",
    )
