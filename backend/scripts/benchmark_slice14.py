"""Measure settlement publication and avatar writes on the final local fixture."""

import argparse
import hashlib
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from statistics import median
from time import perf_counter
from uuid import uuid4

from PIL import Image
from verify_backend import source_manifest
from verify_slice01 import Client, run, wait_until
from verify_slice02 import seed_benchmark_catalog
from verify_slice13 import seed_history


def record(report, check, route, concurrency, samples, target):
    values = sorted(samples)
    report["benchmarks"].append(
        {
            "route": route,
            "concurrency": concurrency,
            "warmup": 20,
            "samples": len(values),
            "p50_ms": round(median(values), 2),
            "p95_ms": round(values[94], 2),
            "target_p95_ms": target,
        }
    )
    check(f"{route} p95 C{concurrency}", values[94] <= target, True)


def avatar_benchmark(proxy_port, web_port, report, check):
    from django.core.files.base import ContentFile
    from django.utils import timezone
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import User
    from apps.files.models import FileObject
    from apps.files.storage import private_storage

    actor = User.objects.get(username="fixture450")
    client = Client(f"http://127.0.0.1:{proxy_port}", str(AccessToken.for_user(actor)))
    image = BytesIO()
    Image.new("RGB", (700, 350), color="teal").save(image, "PNG")
    boundary = "rentiva-benchmark-avatar"
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n\r\navatar\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fixture.png"'
            "\r\nContent-Type: image/png\r\n\r\n"
        ).encode()
        + image.getvalue()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    start = perf_counter()
    status, metadata, _ = client.request(
        "POST",
        "/api/v1/files/",
        body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    upload_ms = (perf_counter() - start) * 1000
    check("avatar upload for timing", status, 202)
    file_path = f"/api/v1/files/{metadata['id']}/"
    wait_until(lambda: client.request("GET", file_path)[1]["state"] == "ready")
    ready_ms = (perf_counter() - start) * 1000
    check(
        "link real worker avatar",
        client.request("PATCH", "/api/v1/profile/me/", {"avatar_file": metadata["id"]})[0],
        200,
    )
    descriptor = client.request("GET", "/api/v1/profile/me/")[1]["avatar"]
    start = perf_counter()
    status, content, headers = client.request(
        "GET",
        descriptor["download_url"],
        raw=True,
        headers={"X-File-Reference": descriptor["download_reference"]},
    )
    download_ms = (perf_counter() - start) * 1000
    check("private timed avatar download", status, 200)
    check("timed avatar private cache", headers.get("Cache-Control"), "private, no-store")
    start = perf_counter()
    decoded = Image.open(BytesIO(content))
    decoded.load()
    decode_ms = (perf_counter() - start) * 1000
    check("real normalized avatar dimensions", list(decoded.size), [512, 256])
    report["avatar_pipeline"] = {
        "source_dimensions": [700, 350],
        "normalized_dimensions": list(decoded.size),
        "upload_response_ms": round(upload_ms, 2),
        "upload_to_ready_observed_ms": round(ready_ms, 2),
        "download_ms": round(download_ms, 2),
        "local_client_decode_ms": round(decode_ms, 3),
        "scope": "One actual Nginx upload/Celery normalization/private download; ready timing "
        "includes polling, not isolated worker CPU time or a p95/browser decode claim.",
    }
    cases = []
    for n in range(400, 440):
        user = User.objects.get(username=f"fixture{n}")
        identifier = uuid4()
        key = f"avatars/{identifier}.webp"
        private_storage().save(key, ContentFile(content))
        item = FileObject.objects.create(
            owner=user,
            public_id=identifier,
            purpose="avatar",
            state="ready",
            source_key=f"quarantine/{identifier}.upload",
            storage_key=key,
            bytes=len(content),
            checksum=hashlib.sha256(content).hexdigest(),
            verified_type="image/webp",
            expires_at=timezone.now() + timedelta(days=1),
        )
        cases.append(
            (Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(user))), item)
        )

    def measure(index):
        client, item = cases[index % len(cases)]
        times = []
        for value in (str(item.public_id), None):
            start = perf_counter()
            status = client.request("PATCH", "/api/v1/profile/me/", {"avatar_file": value})[0]
            times.append((perf_counter() - start) * 1000)
            if status != 200:
                raise AssertionError(f"Avatar mutation: HTTP {status}")
        return times

    for concurrency in (1, 5):
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(measure, range(20)))
            samples = list(pool.map(measure, range(20, 120)))
        for index, route in enumerate(("avatar link", "avatar clear")):
            record(report, check, route, concurrency, [s[index] for s in samples], 250)
    report["fixture"]["avatar_benchmark_accounts"] = len(cases)


def settlement_benchmark(web_port, operations, finance, report, check):
    from django.db import connection
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import fund_wallet
    from apps.rentals.models import Unit
    from apps.wallet.settlement_fixtures import inspected_booking

    owners = [User.objects.get(username=f"fixture{n}") for n in range(100, 340)]
    Profile.objects.filter(user__in=owners).update(phone="+970599000000")
    reviewers = [User.objects.get(username=f"fixture{n}") for n in range(20, 44)]
    StaffAccess.objects.filter(user__in=reviewers).update(grants=["finance"])
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    cases = []
    for index, owner in enumerate(owners):
        model = models[index]
        fund_wallet(owner, finance, 3000)
        revision, allocation, _ = inspected_booking(
            owner, operations, model, Unit.objects.filter(model=model).order_by("pk").first()
        )
        cases.append(
            (
                Client(
                    f"http://127.0.0.1:{web_port}",
                    str(AccessToken.for_user(reviewers[index % len(reviewers)])),
                ),
                {
                    "booking_id": str(revision.booking_id),
                    "allocation_id": allocation.pk,
                    "expected_revision": 0,
                    "reason": "Synthetic repair estimate",
                    "lines": [
                        {
                            "kind": "damaged",
                            "amount_minor": "30",
                            "rationale": "Synthetic case repair, wear excluded",
                        }
                    ],
                },
                f"s14-benchmark-settlement-{index}",
            )
        )
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")

    def measure(case):
        client, body, key = case
        start = perf_counter()
        status = client.request(
            "POST", "/api/v1/staff/settlements/", body, headers={"Idempotency-Key": key}
        )[0]
        elapsed = (perf_counter() - start) * 1000
        if status != 201:
            raise AssertionError(f"Settlement publication: HTTP {status}")
        return elapsed

    for concurrency, offset in ((1, 0), (5, 120)):
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(measure, cases[offset : offset + 20]))
            times = list(pool.map(measure, cases[offset + 20 : offset + 120]))
        record(report, check, "settlement publication commit", concurrency, times, 1000)
    report["fixture"].update(
        additional_inspected_bookings=240,
        settlement_publications=240,
        finance_benchmark_accounts=24,
    )


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    from apps.accounts.models import Profile, StaffAccess, User

    report["source_before"] = source_manifest()
    owner, operations, finance = [User.objects.get(username=f"fixture{n}") for n in (5, 9, 11)]
    Profile.objects.filter(user=owner).update(phone="+970599000000")
    StaffAccess.objects.filter(user=operations).update(grants=["operations"])
    StaffAccess.objects.filter(user=finance).update(grants=["finance"])
    seed_benchmark_catalog()
    seed_history(manager, owner, finance, operations, report)
    report["method"] = (
        "Final full synthetic fixture; sequential C1/C5, 20 warmups/100 "
        "samples. All timed HTTP includes lock waits, none subtracted. No provider calls. "
        "Avatar pair/link/clear: 40 accounts; settlement: 24 finance accounts/240 distinct "
        "inspected bookings; normal throttles. Timed routes use Gunicorn; pipeline uses Nginx."
    )
    avatar_benchmark(proxy_port, web_port, report, check)
    settlement_benchmark(web_port, operations, finance, report, check)
    report["source_after"] = source_manifest()
    check("benchmark source unchanged", report["source_before"], report["source_after"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    if options.output.exists():
        parser.error("Use a fresh runtime output path.")
    os.environ.update(ISOLATED_TOPUPS="true", ISOLATED_INSPECTION_PHOTOS="true")
    run(options.output.resolve(), scenario_name="slice14", catalog_scenario=scenario)


if __name__ == "__main__":
    main()
