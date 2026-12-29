"""Run slice 01 against disposable PostgreSQL/Redis/HTTP/worker processes.

Run with backend/.venv/bin/python. Credentials/references remain in memory;
the output contains only statuses, timing and fixture counts.
"""

import argparse
import concurrent.futures
import gc
import hashlib
import http.cookiejar
import json
import os
import platform
import re
import secrets
import shutil
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from PIL import Image
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Client:
    def __init__(self, base_url, access=None):
        self.base_url = base_url
        self.cookies = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))
        self.access = access

    def request(self, method, path, data=None, *, headers=None, raw=False):
        headers = dict(headers or {})
        if self.access:
            headers["Authorization"] = f"Bearer {self.access}"
        for cookie in self.cookies:
            if cookie.name == "csrftoken":
                headers["X-CSRFToken"] = cookie.value
        if data is not None and not isinstance(data, bytes):
            data = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(
            self.base_url + path,
            data=data,
            headers=headers,
            method=method,
        )
        try:
            response = self.opener.open(request, timeout=10)
        except urllib.error.HTTPError as error:
            response = error
        with response:
            content = response.read()
            is_json = response.headers.get("Content-Type", "").startswith("application/json")
            result = content if raw or not content or not is_json else json.loads(content)
            return response.status, result, dict(response.headers)


def wait_until(probe, timeout=20):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if probe():
                return
        except (OSError, urllib.error.URLError):
            pass
        time.sleep(0.1)
    raise RuntimeError("The isolated service did not become ready within its deadline.")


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


def run(output, *, functional_only=False, catalog_scenario=None, scenario_name=None):
    values = {**dotenv_values(BACKEND / ".env"), **os.environ}
    expected_database = "ci" if values.get("GITHUB_ACTIONS") == "true" else "rentiva_dev"
    host = values.get("DB_HOST", "")
    local_socket = host.startswith("/") and Path(host).is_dir()
    if values.get("DB_NAME") != expected_database or (
        host not in ("", "127.0.0.1", "localhost") and not local_socket
    ):
        raise RuntimeError("This verifier requires the documented local development connection.")
    slice_name = scenario_name or ("slice02" if catalog_scenario else "slice01")
    database = f"rentiva_{slice_name}_{uuid.uuid4().hex[:12]}"
    db_options = {
        "user": values["DB_USER"],
        "password": values.get("DB_PASSWORD", ""),
        "host": values.get("DB_HOST", ""),
        "port": values.get("DB_PORT", "5432"),
        "connect_timeout": 2,
    }
    processes = []
    streams = []
    created = False
    report = {
        "gate_status": "not_passed",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "environment": "disposable PostgreSQL/Redis/Nginx/Gunicorn(3 workers)/Celery; fake mail",
        "fixture": {"customers": 500},
        "checks": [],
        "benchmarks": [],
        "python": platform.python_version(),
        "hardware": {"logical_cpus": os.cpu_count(), "machine": platform.machine()},
        "platform": platform.platform(),
        "load_average_start": os.getloadavg(),
    }
    with tempfile.TemporaryDirectory(prefix="rentiva-slice01-") as scratch:
        scratch = Path(scratch)
        redis_port, web_port, proxy_port = free_port(), free_port(), free_port()
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "slice01_lab_settings",
            "DB_NAME": database,
            "DB_USER": db_options["user"],
            "DB_HOST": db_options["host"],
            "DB_PASSWORD": db_options["password"],
            "DB_PORT": str(db_options["port"]),
            "SECRET_KEY": secrets.token_urlsafe(50),
            "DEBUG": "True",
            "ALLOWED_HOSTS": "127.0.0.1,localhost",
            "CELERY_ALWAYS_EAGER": "False",
            "GOOGLE_CLIENT_ID": "",
            "SENTRY_DSN": "",
            "EMAIL_USER": "",
            "EMAIL_PASS": "",
            "LOG_LEVEL": "WARNING",
            "REDIS_URL": f"redis://127.0.0.1:{redis_port}",
            "MEDIA_ROOT": str(scratch / "public"),
            "PRIVATE_MEDIA_ROOT": str(scratch / "private"),
            "PYTHONPATH": str(scratch) + os.pathsep + str(BACKEND),
        }
        (scratch / "slice01_lab_settings.py").write_text(
            "from config.settings import *\n"
            "EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'\n"
            "CELERY_TASK_DEFAULT_QUEUE = 'rentiva_slice01_lab'\n"
            "CELERY_TASK_ALWAYS_EAGER = False\n"
        )

        def start(command, name):
            stream = (scratch / f"{name}.txt").open("w")
            streams.append(stream)
            process = subprocess.Popen(
                command,
                cwd=BACKEND,
                env=env,
                stdout=stream,
                stderr=subprocess.STDOUT,
            )
            processes.append(process)
            return process

        def check(name, actual, expected):
            if actual != expected:
                raise AssertionError(f"{name}: expected {expected}, received {actual}")
            report["checks"].append({"check": name, "result": "passed", "status": actual})

        try:
            with psycopg.connect(dbname="postgres", autocommit=True, **db_options) as admin_db:
                admin_db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
                created = True
            os.environ.update(env)
            sys.path[:0] = [str(scratch), str(BACKEND)]
            import django

            django.setup()
            from django.contrib.auth.hashers import make_password
            from django.core.management import call_command
            from django.db import connection, connections

            from apps.accounts.models import StaffAccess, User
            from apps.accounts.staff_services import bootstrap_manager

            call_command("migrate", verbosity=0, interactive=False)
            with connection.cursor() as cursor:
                cursor.execute("SHOW server_version")
                report["postgresql"] = cursor.fetchone()[0]
            encoded_password = make_password(secrets.token_urlsafe(24))
            for number in range(500):
                user = User.objects.create(
                    username=f"fixture{number}",
                    email=f"fixture{number}@example.test",
                    first_name="Fixture",
                    last_name=str(number),
                    password=encoded_password,
                )
                if number % 2 == 0:
                    StaffAccess.objects.filter(user=user).update(grants=["support"])
            manager = User.objects.get(username="fixture1")
            bootstrap_manager(manager.email)
            start(
                [
                    shutil.which("redis-server"),
                    "--bind",
                    "127.0.0.1",
                    "--port",
                    str(redis_port),
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                    "--dir",
                    str(scratch),
                ],
                "redis",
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
                "worker",
            )
            start(
                [
                    sys.executable,
                    "-m",
                    "gunicorn",
                    "config.wsgi:application",
                    "--bind",
                    f"127.0.0.1:{web_port}",
                    "--workers",
                    "3",
                    "--timeout",
                    "60",
                    "--access-logfile",
                    "-",
                    "--error-logfile",
                    "-",
                ],
                "web",
            )
            upstream = Client(f"http://127.0.0.1:{web_port}")
            wait_until(lambda: upstream.request("GET", "/api/ready/")[0] == 200)
            (scratch / "nginx.conf").write_text(
                f"pid {scratch}/nginx.pid; error_log {scratch}/nginx-error.txt;\n"
                "events {}\nhttp { access_log off;\n"
                f"client_body_temp_path {scratch}/body; proxy_temp_path {scratch}/proxy;\n"
                "limit_req_zone $binary_remote_addr zone=upload:1m rate=10r/m;\n"
                "limit_req_zone $binary_remote_addr zone=topup_write:1m rate=30r/m;\n"
                "limit_req_zone $binary_remote_addr zone=api:1m rate=30r/s;\n"
                "limit_req_status 429;\n"
                f"server {{ listen 127.0.0.1:{proxy_port}; client_max_body_size 12m;\n"
                "location ~ ^/(private|private-media|media)/ { return 404; }\n"
                f"location ~ ^/api/v[0-9]+/files/$ {{ limit_req zone=upload burst=2 nodelay; "
                f"proxy_pass http://127.0.0.1:{web_port}; proxy_set_header Host $http_host; "
                "proxy_set_header X-Forwarded-For $remote_addr; }\n"
                "location ~ ^/api/v[0-9]+/(topups|staff/topups/[0-9a-f-]+/"
                "(match|approve|reject|correct))/$ "
                "{ limit_req zone=topup_write burst=16 nodelay; "
                f"proxy_pass http://127.0.0.1:{web_port}; proxy_set_header Host $http_host; "
                "proxy_set_header X-Forwarded-For $remote_addr; }\n"
                "location / { limit_req zone=api burst=60 nodelay; "
                f"proxy_pass http://127.0.0.1:{web_port}; "
                "proxy_set_header Host $http_host; "
                "proxy_set_header X-Forwarded-For $remote_addr; }\n"
                "}}\n"
            )
            start(
                [
                    shutil.which("nginx"),
                    "-p",
                    str(scratch),
                    "-c",
                    str(scratch / "nginx.conf"),
                    "-g",
                    "daemon off;",
                ],
                "nginx",
            )
            if catalog_scenario:
                wait_until(lambda: Client(f"http://127.0.0.1:{proxy_port}").request(
                    "GET", "/api/ready/",
                )[0] == 200)
                catalog_scenario(proxy_port, web_port, manager, check, report, functional_only)
            else:
                report["fixture"]["domain_data"] = "slice 01 account/staff/files only"
                client, owner = verify_account_flow(proxy_port, check)
                verify_staff_flow(client, owner, manager, check)
                content = verify_avatar_flow(client, manager, check)
                benchmark_routes(web_port, content, report, functional_only=functional_only)
            report["gate_status"] = "passed"
        finally:
            # Collect completed task results before their temporary Redis disappears.
            gc.collect()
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
            output.parent.mkdir(parents=True, exist_ok=True)
            report["service_logs"] = {}
            for name in ("web", "worker", "nginx-error"):
                diagnostic = scratch / f"{name}.txt"
                if diagnostic.exists():
                    contents = diagnostic.read_text()
                    for secret in (env["SECRET_KEY"], env["DB_PASSWORD"]):
                        if secret:
                            contents = contents.replace(secret, "<redacted>")
                    contents = re.sub(r"eyJ[\w-]+\.eyJ[\w-]+\.[\w-]+", "<redacted>", contents)
                    target = output.parent / f"{output.stem}-{name}.txt"
                    target.write_text(contents)
                    report["service_logs"][name] = target.name
            if "django" in sys.modules:
                from django.db import connections

                connections.close_all()
            if created:
                with psycopg.connect(dbname="postgres", autocommit=True, **db_options) as admin_db:
                    admin_db.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                    )
                report["disposable_database_removed"] = True
            report["load_average_end"] = os.getloadavg()
            report["finished_at_utc"] = datetime.now(UTC).isoformat()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {
                "result": report.get("gate_status", "not_passed"),
                "checks": len(report["checks"]),
                "benchmarks": len(report["benchmarks"]),
                "evidence": str(output),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    arguments = parser.parse_args()
    run(arguments.output.resolve(), functional_only=arguments.functional_only)
