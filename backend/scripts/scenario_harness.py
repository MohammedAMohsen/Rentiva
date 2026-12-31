"""A disposable copy of the whole stack for the scenario_*.py scripts.

Each run gets its own PostgreSQL database, Redis, Nginx, Gunicorn and Celery
worker, and removes them at the end. The report holds statuses, timings and
fixture counts, never credentials.
"""

import gc
import http.cookiejar
import json
import os
import platform
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]

DATABASE_PREFIX = "rentiva_scenario_"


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


def require_disposable():
    """Refuse to change time or services outside a scenario's own database."""
    from django.db import connection

    if not connection.settings_dict["NAME"].startswith(DATABASE_PREFIX):
        raise RuntimeError("Only a scenario's disposable database may be changed this way.")


def run(output, *, name, scenario, functional_only=False):
    values = {**dotenv_values(BACKEND / ".env"), **os.environ}
    expected_database = "ci" if values.get("GITHUB_ACTIONS") == "true" else "rentiva_dev"
    host = values.get("DB_HOST", "")
    local_socket = host.startswith("/") and Path(host).is_dir()
    if values.get("DB_NAME") != expected_database or (
        host not in ("", "127.0.0.1", "localhost") and not local_socket
    ):
        raise RuntimeError("This verifier requires the documented local development connection.")
    database = f"{DATABASE_PREFIX}{name}_{uuid.uuid4().hex[:12]}"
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
    with tempfile.TemporaryDirectory(prefix="rentiva-scenario-") as scratch:
        scratch = Path(scratch)
        redis_port, web_port, proxy_port = free_port(), free_port(), free_port()
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "scenario_settings",
            "DB_NAME": database,
            "DB_USER": db_options["user"],
            "DB_HOST": db_options["host"],
            "DB_PASSWORD": db_options["password"],
            "DB_PORT": str(db_options["port"]),
            "SECRET_KEY": secrets.token_urlsafe(50),
            "DEBUG": "True",
            # The personal backend/.env must not change what a scenario checks.
            "PYTHON_DOTENV_DISABLED": "1",
            "DEMO_MODE": os.environ.get("DEMO_MODE", "False"),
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
            # The scenarios pass on a machine without the model, such as CI.
            "CUTOUT_MODEL_PATH": "",
            "PYTHONPATH": str(scratch) + os.pathsep + str(BACKEND),
        }
        (scratch / "scenario_settings.py").write_text(
            "from config.settings import *\n"
            "EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'\n"
            "CELERY_TASK_DEFAULT_QUEUE = 'rentiva_scenario'\n"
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
            wait_until(lambda: Client(f"http://127.0.0.1:{proxy_port}").request(
                "GET", "/api/ready/",
            )[0] == 200)
            scenario(proxy_port, web_port, manager, check, report, functional_only)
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
