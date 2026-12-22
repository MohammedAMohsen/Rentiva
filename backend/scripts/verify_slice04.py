"""Run the wallet Postman flow and benchmarks with a disposable database and real worker."""

import argparse
import json
import os
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch
from uuid import uuid4

from verify_slice01 import BACKEND, Client, run, wait_until
from verify_slice02 import matches_example, resolve


def curl(request, variables, *, receipt=None, cookie_jar=None):
    url = resolve(request["url"], variables)
    config = [
        f"url = {json.dumps(url)}",
        f"request = {json.dumps(request['method'])}",
        "silent",
        "show-error",
        "max-time = 15",
        'dump-header = "-"',
    ]
    if cookie_jar is not None:
        config.extend(
            [
                f"cookie = {json.dumps(str(cookie_jar))}",
                f"cookie-jar = {json.dumps(str(cookie_jar))}",
            ]
        )
    headers = []
    if request["auth"]["type"] == "bearer":
        token = resolve(request["auth"]["bearer"][0]["value"], variables)
        headers.append(f"Authorization: Bearer {token}")
    headers.extend(f"{row['key']}: {resolve(row['value'], variables)}" for row in request["header"])
    config.extend(f"header = {json.dumps(header)}" for header in headers)
    body = request.get("body")
    if body and body["mode"] == "raw":
        config.append(f"data-binary = {json.dumps(resolve(body['raw'], variables))}")
    elif body and body["mode"] == "formdata":
        for field in body["formdata"]:
            value = f"@{receipt}" if field["type"] == "file" else resolve(field["value"], variables)
            config.append(f"form = {json.dumps(field['key'] + '=' + value)}")
    response = subprocess.run(
        ["curl", "--disable", "--config", "-"],
        input=("\n".join(config) + "\n").encode(),
        capture_output=True,
        timeout=20,
        check=True,
    )
    head, _, payload = response.stdout.partition(b"\r\n\r\n")
    status = int(head.splitlines()[0].split()[1])
    if b"content-type: application/json" in head.lower():
        return status, json.loads(payload), head
    return status, payload, head


def numbered_requests(folder_name, count):
    collection = BACKEND.parent / "postman" / "Rentiva.postman_collection.json"
    folder = next(
        item for item in json.loads(collection.read_text())["item"] if item["name"] == folder_name
    )
    requests = []
    for item in folder["item"]:
        prefix = item["name"].split(maxsplit=1)[0]
        if prefix.isdecimal():
            requests.append((int(prefix), item))
    if [number for number, _ in requests] != list(range(1, count + 1)):
        raise ValueError(f"Unexpected numbered requests in {folder_name}")
    return requests


def verify_postman(port, manager, customer, other, finance, support, check, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.wallet.test_fixtures import receipt, set_operating

    variables = {"base_url": f"http://127.0.0.1:{port}"}
    for key, user in (
        ("customer_token", customer),
        ("other_customer_token", other),
        ("finance_token", finance),
        ("support_token", support),
    ):
        variables[key] = str(AccessToken.for_user(user))
    captures = {
        2: ("transfer_proof_id", ("id",)),
        5: ("topup_id", ("id",)),
        10: ("owner_proof_reference", ("proof", "download_reference")),
        12: ("finance_proof_reference", ("proof", "download_reference")),
        15: ("mismatched_review_id", ("review", "id")),
        17: ("verified_review_id", ("review", "id")),
        23: ("reject_proof_id", ("id",)),
        25: ("reject_topup_id", ("id",)),
    }
    worker_started = {}
    worker_ms = []
    finance_client = Client(variables["base_url"], variables["finance_token"])
    with TemporaryDirectory(prefix="rentiva04-proofs-") as scratch:
        for number, item in numbered_requests("Slice 04 — isolated wallet and manual top-ups", 28):
            request = item["request"]
            proof_path = None
            if number == 6:
                set_operating(manager, False)
            if number in (2, 23):
                proof_path = Path(scratch) / f"synthetic-{number}.png"
                proof_path.write_bytes(receipt(f"Synthetic receipt {number}").read())
                worker_started[number + 1] = perf_counter()
            if number == 21:
                path = f"/api/v1/staff/topups/{variables['topup_id']}/correction-preview/"
                code, preview, _ = finance_client.request("GET", path)
                check("correction preview status", code, 200)
                check("correction preview amount", preview["deductible_minor"], "12300")
                variables["topup_deductible_minor"] = preview["deductible_minor"]
            status, response, headers = curl(request, variables, receipt=proof_path)
            if number in (3, 24):
                # Poll the actual status endpoint until the real worker finishes.
                def proof_ready(request=request):
                    code, payload, _ = curl(request, variables)
                    return code == 200 and payload.get("state") == "ready"

                wait_until(proof_ready)
                status, response, headers = curl(request, variables)
                worker_ms.append(round((perf_counter() - worker_started[number]) * 1000, 2))
            example = item["response"][0]
            check(item["name"], status, example["code"])
            if example["body"] is not None:
                check(
                    f"{number:02} response fields",
                    matches_example(response, json.loads(example["body"])),
                    True,
                )
            else:
                check(
                    f"{number:02} private PNG",
                    (
                        response.startswith(b"\x89PNG\r\n\x1a\n")
                        and b"cache-control: private, no-store" in headers.lower()
                    ),
                    True,
                )
            if number in captures:
                name, fields = captures[number]
                value = response
                for field in fields:
                    value = value[field]
                variables[name] = value
            if number == 4:
                set_operating(manager, True)
            if number == 6:
                check(
                    "submission replay after closing keeps request ID",
                    response["id"] == variables["topup_id"],
                    True,
                )
                set_operating(manager, True)
    report["proof_upload_to_worker_ready_ms"] = worker_ms


def verified_case(customer, finance, number, *, amount=12500):
    from apps.files.services import process_file
    from apps.wallet.services import match_transfer, submit_topup
    from apps.wallet.test_fixtures import match_values, upload_proof

    with patch("apps.files.tasks.enqueue_file"):
        proof = upload_proof(customer, text=f"Synthetic transfer {number}")
    process_file(proof.pk)
    reference = f"{number:09}"
    topup, _ = submit_topup(customer, proof.public_id, amount, reference)
    match_transfer(finance, topup.public_id, **match_values(reference, amount))
    return topup, topup.reviews.first()


def seed_large_ledger(customer, finance):
    from django.db import transaction

    from apps.wallet.ledger import create_hold, reconcile_wallet
    from apps.wallet.models import FundAllocation, Hold, LedgerEntry
    from apps.wallet.services import approve_topup

    total = 20000
    topup, review = verified_case(customer, finance, 1, amount=total)
    approve_topup(finance, topup.public_id, review.public_id)
    with transaction.atomic():
        wallet = topup.wallet
        hold = create_hold(wallet.pk, customer, Hold.Kind.DEPOSIT, uuid4(), total - 1)
        original = hold.allocations.get()
        releases = LedgerEntry.objects.bulk_create(
            [
                LedgerEntry(
                    wallet=wallet,
                    actor=customer,
                    kind=LedgerEntry.Kind.RELEASE,
                    operation_ref=uuid4(),
                    delta_available=1,
                    delta_held=-1,
                    original_entry=original.entry,
                )
                for _ in range(total - 2)
            ],
            batch_size=1000,
        )
        FundAllocation.objects.bulk_create(
            [
                FundAllocation(
                    entry=entry,
                    source=original.source,
                    hold=hold,
                    amount_minor=1,
                    original_allocation=original,
                )
                for entry in releases
            ],
            batch_size=1000,
        )
        hold.remaining_minor = 1
        hold.save(update_fields=["remaining_minor"])
        wallet.sources.update(available_minor=total - 1, held_minor=1)
        wallet.available_minor = total - 1
        wallet.held_minor = 1
        wallet.save(update_fields=["available_minor", "held_minor"])
    reconcile_wallet(wallet.pk)
    return wallet.entries.count()


def benchmark(port, wallet_owner, finance, report):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User

    customer = User.objects.get(username="fixture29")
    report["fixture"]["large_wallet_ledger_entries"] = seed_large_ledger(customer, finance)
    staff = list(User.objects.filter(username__in=[f"fixture{i}" for i in range(30, 50)]))
    StaffAccess.objects.filter(user__in=staff).update(grants=["finance"])
    customers = list(User.objects.filter(pk__gte=100).order_by("pk")[:240])
    cases = [verified_case(owner, finance, 1000 + index) for index, owner in enumerate(customers)]
    report["fixture"]["pre_matched_approval_requests"] = len(cases)
    base = f"http://127.0.0.1:{port}"
    wallet_token = str(AccessToken.for_user(wallet_owner))
    ledger_token = str(AccessToken.for_user(customer))
    tokens = [str(AccessToken.for_user(user)) for user in staff]
    for name, path, target in (
        ("wallet", "/api/v1/wallet/", 250),
        ("ledger", "/api/v1/wallet/ledger/", 250),
        ("finance_queue", "/api/v1/staff/topups/?state=matched", 250),
        ("topup_approval", None, 1000),
    ):
        for concurrency in (1, 5):
            offset = 0 if concurrency == 1 else 120

            def measure(index, path=path, name=name, offset=offset):
                staff_token = tokens[(offset + index) % len(tokens)]
                token = {"wallet": wallet_token, "ledger": ledger_token}.get(name, staff_token)
                client = Client(base, token)
                start = perf_counter()
                if path:
                    status, _, _ = client.request("GET", path)
                else:
                    topup, review = cases[offset + index]
                    status, _, _ = client.request(
                        "POST",
                        f"/api/v1/staff/topups/{topup.public_id}/approve/",
                        {"review_id": str(review.public_id)},
                    )
                if status != 200:
                    raise AssertionError(f"{name} benchmark returned HTTP {status}.")
                return (perf_counter() - start) * 1000

            for index in range(20):
                measure(index)
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                samples = sorted(pool.map(measure, range(20, 120)))
            report["benchmarks"].append(
                {
                    "route": name,
                    "concurrency": concurrency,
                    "warmup": 20,
                    "samples": 100,
                    "p50_ms": round(statistics.median(samples), 2),
                    "p95_ms": round(samples[94], 2),
                    "target_p95_ms": target,
                }
            )
            if samples[94] > target:
                raise AssertionError(f"{name} exceeded the reviewed {target} ms p95.")


def verify_broker_outage(port, customer, finance, check):
    from redis import Redis
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.notifications.models import Delivery
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import LedgerEntry

    topup, review = verified_case(customer, finance, 900001)
    Redis.from_url(os.environ["REDIS_URL"]).shutdown(nosave=True)
    client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(finance)))
    check("readiness during Redis shutdown", client.request("GET", "/api/ready/")[0], 200)
    endpoint = f"/api/v1/staff/topups/{topup.public_id}/approve/"
    body = {"review_id": str(review.public_id)}
    for step in ("approval", "approval replay"):
        status, response, _ = client.request("POST", endpoint, body)
        check(f"{step} while Redis is stopped", status, 200)
        check(f"{step} remains approved", response["state"], "approved")
    check(
        "one credit during Redis outage",
        LedgerEntry.objects.filter(
            wallet=topup.wallet,
            operation_ref=topup.public_id,
            kind=LedgerEntry.Kind.TOPUP,
        ).count(),
        1,
    )
    check(
        "one durable pending delivery during Redis outage",
        Delivery.objects.filter(
            notification__event__kind="topup.approved",
            notification__event__resource_ref=topup.public_id,
            state=Delivery.State.PENDING,
        ).count(),
        1,
    )
    reconcile_wallet(topup.wallet_id)


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from apps.accounts.models import StaffAccess, User
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import TopUpRequest, VerifiedTransfer
    from apps.wallet.test_fixtures import set_operating

    customer, other, finance, support = [
        User.objects.get(username=f"fixture{number}") for number in (5, 7, 9, 10)
    ]
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    set_operating(manager, False)
    verify_postman(proxy_port, manager, customer, other, finance, support, check, report)
    check("one verified transfer across the Postman flow", VerifiedTransfer.objects.count(), 1)
    for topup in TopUpRequest.objects.all():
        reconcile_wallet(topup.wallet_id)
    report["benchmarks_skipped"] = functional_only
    if not functional_only:
        benchmark(web_port, customer, finance, report)
    verify_broker_outage(proxy_port, customer, finance, check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    options = parser.parse_args()
    os.environ["ISOLATED_TOPUPS"] = "true"
    run(
        options.output.resolve(),
        functional_only=options.functional_only,
        catalog_scenario=scenario,
        scenario_name="slice04",
    )
