"""Sign-up, staff invitations and private avatars through Nginx and a real worker."""

import argparse
import concurrent.futures
import hashlib
import secrets
import shutil
import statistics
import subprocess
import time
import uuid
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

from PIL import Image
from scenario_harness import Client, run, wait_until


def verify_account_flow(proxy_port, check):
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    from apps.accounts.models import User
    from apps.accounts.tokens import activation_token

    client = Client(f"http://127.0.0.1:{proxy_port}")
    wait_until(lambda: client.request("GET", "/api/ready/")[0] == 200)
    check("actual HTTP ready", client.request("GET", "/api/ready/")[0], 200)
    check(
        "closed public operating state",
        client.request("GET", "/api/v1/operating-status/")[1],
        {"rentals_enabled": False, "topups_enabled": False, "gateway_enabled": False},
    )
    password = secrets.token_urlsafe(20)
    check(
        "register without avatar",
        client.request(
            "POST",
            "/api/v1/auth/users/",
            {
                "first_name": "Lab",
                "last_name": "Owner",
                "email": "owner@example.test",
                "password": password,
                "re_password": password,
            },
        )[0],
        201,
    )
    owner = User.objects.get(email="owner@example.test")
    check(
        "email activation",
        client.request(
            "POST",
            "/api/v1/auth/users/activation/",
            {
                "uid": urlsafe_base64_encode(force_bytes(owner.pk)),
                "token": activation_token.make_token(owner),
            },
        )[0],
        204,
    )
    client.request("GET", "/api/v1/auth/csrf/")
    response = client.request(
        "POST",
        "/api/v1/auth/jwt/create/",
        {
            "email": owner.email,
            "password": password,
        },
    )
    check("cookie-CSRF login", response[0], 200)
    client.access = response[1]["access"]
    check(
        "initial avatar null",
        client.request("GET", "/api/v1/profile/me/")[1]["avatar"],
        None,
    )
    curl_config = (
        f'url = "{client.base_url}/api/v1/profile/me/"\n'
        f'header = "Authorization: Bearer {client.access}"\n'
        'silent\nshow-error\nwrite-out = "\\n%{http_code}"\n'
    )
    curl = subprocess.run(
        [shutil.which("curl"), "--config", "-"],
        input=curl_config,
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )
    check("authenticated curl profile request", int(curl.stdout.rsplit("\n", 1)[1]), 200)
    return client, owner


def verify_staff_flow(client, owner, manager, check):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffInvitation
    from apps.accounts.staff_services import invitation_reference

    manager_client = Client(client.base_url, str(AccessToken.for_user(manager)))
    check(
        "team list through real HTTP",
        manager_client.request("GET", "/api/v1/staff/team/")[0],
        200,
    )
    check(
        "create staff invitation",
        manager_client.request(
            "POST",
            "/api/v1/staff/team/invitations/",
            {"email": owner.email, "grants": ["team.manage"]},
        )[0],
        201,
    )
    invitation = StaffInvitation.objects.get(email=owner.email)
    wait_until(lambda: StaffInvitation.objects.get(pk=invitation.pk).sent_at is not None)
    check("real worker accepted invitation fake-mail delivery", True, True)
    check(
        "accept matching invitation",
        client.request(
            "POST",
            "/api/v1/staff/team/invitations/accept/",
            {"reference": invitation_reference(invitation)},
        )[0],
        200,
    )
    check(
        "invited grant permits team read before revocation",
        client.request("GET", "/api/v1/staff/team/")[0],
        200,
    )
    check(
        "revoke staff grants",
        manager_client.request(
            "PUT",
            f"/api/v1/staff/team/{owner.pk}/grants/",
            {"grants": []},
        )[0],
        200,
    )
    check(
        "unchanged token cannot manage team",
        client.request("GET", "/api/v1/staff/team/")[0],
        403,
    )


def verify_avatar_flow(client, manager, check):
    from rest_framework_simplejwt.tokens import AccessToken

    buffer = BytesIO()
    Image.new("RGB", (700, 350), color="teal").save(buffer, "PNG")
    boundary = "rentiva-lab-upload"
    multipart = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="purpose"\r\n'
            "\r\navatar\r\n"
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
            'filename="test.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode()
        + buffer.getvalue()
        + f"\r\n--{boundary}--\r\n".encode()
    )
    status, metadata, _ = client.request(
        "POST",
        "/api/v1/files/",
        multipart,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    check("quarantine upload through Nginx", status, 202)
    file_path = f"/api/v1/files/{metadata['id']}/"
    wait_until(lambda: client.request("GET", file_path)[1]["state"] == "ready")
    check("actual Celery worker made image ready", True, True)
    check(
        "link ready owned avatar",
        client.request("PATCH", "/api/v1/profile/me/", {"avatar_file": metadata["id"]})[0],
        200,
    )
    descriptor = client.request("GET", "/api/v1/profile/me/")[1]["avatar"]
    status, content, headers = client.request(
        "GET",
        descriptor["download_url"],
        raw=True,
        headers={"X-File-Reference": descriptor["download_reference"]},
    )
    check("authorized private download", status, 200)
    check("private cache control", headers.get("Cache-Control"), "private, no-store")
    check("normalized image size", list(Image.open(BytesIO(content)).size), [512, 256])
    other = Client(client.base_url, str(AccessToken.for_user(manager)))
    check("other account cannot read metadata", other.request("GET", file_path)[0], 404)
    check(
        "other account cannot reuse download reference",
        other.request(
            "GET",
            descriptor["download_url"],
            raw=True,
            headers={"X-File-Reference": descriptor["download_reference"]},
        )[0],
        404,
    )
    check("public path refusal", client.request("GET", "/private/avatars/test.webp")[0], 404)
    check(
        "clear avatar",
        client.request("PATCH", "/api/v1/profile/me/", {"avatar_file": None})[0],
        200,
    )
    check(
        "old download is revoked",
        client.request(
            "GET",
            descriptor["download_url"],
            raw=True,
            headers={"X-File-Reference": descriptor["download_reference"]},
        )[0],
        404,
    )
    return content


def benchmark_routes(web_port, content, report, *, functional_only=False):
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import StaffAccess, User
    from apps.files.models import FileObject
    from apps.files.storage import private_storage

    # Benchmark the local WSGI path separately from proxy rate limits.
    routes = () if functional_only else ("profile", "status", "file-metadata", "team")
    report["benchmarks_skipped"] = functional_only
    for route in routes:
        for concurrency in (1, 5):
            user = User.objects.get(username=f"fixture{10 + len(report['benchmarks'])}")
            if route == "team":
                StaffAccess.objects.filter(user=user).update(grants=["team.manage"])
            benchmark = Client(f"http://127.0.0.1:{web_port}", str(AccessToken.for_user(user)))
            path = {
                "profile": "/api/v1/profile/me/",
                "status": "/api/v1/operating-status/",
                "team": "/api/v1/staff/team/",
            }.get(route)
            if route == "file-metadata":
                identifier = uuid.uuid4()
                key = f"avatars/{identifier}.webp"
                from django.core.files.base import ContentFile

                private_storage().save(key, ContentFile(content))
                item = FileObject.objects.create(
                    owner=user,
                    public_id=identifier,
                    state="ready",
                    source_key=f"quarantine/{identifier}.upload",
                    storage_key=key,
                    bytes=len(content),
                    checksum=hashlib.sha256(content).hexdigest(),
                    verified_type="image/webp",
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
                path = f"/api/v1/files/{item.public_id}/"

            def measure(_, benchmark=benchmark, path=path, route=route):
                started = time.perf_counter()
                code = benchmark.request("GET", path)[0]
                if code != 200:
                    raise AssertionError(f"Benchmark {route} returned {code}")
                return (time.perf_counter() - started) * 1000

            for number in range(20):
                measure(number)
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                timings = sorted(pool.map(measure, range(100)))
            report["benchmarks"].append(
                {
                    "route": route,
                    "concurrency": concurrency,
                    "samples": 100,
                    "warmup": 20,
                    "p50_ms": round(statistics.median(timings), 2),
                    "p95_ms": round(timings[94], 2),
                    "target_p95_ms": 250,
                }
            )
            if timings[94] > 250:
                raise AssertionError(f"Benchmark {route} missed its reviewed p95 target.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    client, owner = verify_account_flow(proxy_port, check)
    verify_staff_flow(client, owner, manager, check)
    content = verify_avatar_flow(client, manager, check)
    benchmark_routes(web_port, content, report, functional_only=functional_only)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    options = parser.parse_args()
    run(
        options.output.resolve(),
        name="accounts",
        scenario=scenario,
        functional_only=options.functional_only,
    )
