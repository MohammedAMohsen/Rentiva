"""Run the existing Backend gate and functional journeys with sealed local evidence.

This implementer check is not the independent review or deployment acceptance.
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
PYTHON = Path(sys.executable)


def source_manifest():
    tracked = (
        subprocess.check_output(
            ["git", "ls-files", "-z", "--", "backend", "postman", ".github/workflows/ci.yml"],
            cwd=ROOT,
        )
        .decode()
        .split("\0")
    )
    files = {ROOT / name for name in tracked if name}
    for directory in ("apps", "config", "scripts"):
        files.update((BACKEND / directory).rglob("*.py"))
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(files)
    }


def local_connection():
    values = {**dotenv_values(BACKEND / ".env"), **os.environ}
    host = values.get("DB_HOST", "")
    expected = "ci" if values.get("GITHUB_ACTIONS") == "true" else "rentiva_dev"
    if values.get("DB_NAME") != expected or not (
        host in ("", "localhost", "127.0.0.1") or (host.startswith("/") and Path(host).is_dir())
    ):
        raise RuntimeError("Use the documented local development or CI connection only.")
    return values, {
        "dbname": "postgres",
        "user": values["DB_USER"],
        "password": values.get("DB_PASSWORD", ""),
        "host": host,
        "port": values.get("DB_PORT", "5432"),
        "connect_timeout": 3,
    }


# In the order a customer meets them; each also runs on its own.
SCENARIOS = (
    "accounts",
    "catalog",
    "cart_and_quote",
    "topups",
    "booking",
    "booking_changes",
    "handover",
    "settlements",
    "refunds_and_closure",
    "support",
    "notifications",
    "assistant",
    "portals_and_reports",
    "full_journey",
)


def save(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n")


def execute(label, command, environment, output, secrets, report):
    report["running"] = label
    save(output / "results.json", report)
    started = monotonic()
    result = subprocess.run(
        command,
        cwd=BACKEND,
        env=environment,
        capture_output=True,
        text=True,
    )
    text = result.stdout + result.stderr
    for value in secrets:
        if value:
            text = text.replace(value, "<redacted>")
    text = re.sub(r"eyJ[\w-]+\.eyJ[\w-]+\.[\w-]+", "<redacted>", text)
    (output / f"{label}.txt").write_text(text)
    record = {
        "name": label,
        "command": command,
        "exit_code": result.returncode,
        "elapsed_seconds": round(monotonic() - started, 3),
    }
    tests = re.search(r"Ran (\d+) tests? in ([\d.]+)s", text)
    if tests:
        record["tests"] = int(tests[1])
        skips = re.search(r"OK \(skipped=(\d+)\)", text)
        record["skipped"] = int(skips[1]) if skips else 0
    report["commands"].append(record)
    report["running"] = None
    save(output / "results.json", report)
    print(json.dumps(record), flush=True)
    if result.returncode:
        raise RuntimeError(f"{label} failed; see its saved output. Later checks were not run.")


def gate(environment, output, secrets, report, connection):
    test_database = "test_rentiva_s14_gate_" + uuid4().hex[:12]
    report["test_database"] = test_database
    with psycopg.connect(**connection) as admin:
        if admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", [test_database]).fetchone():
            raise RuntimeError("The unique test database already exists; refusing reuse.")
    with TemporaryDirectory(prefix="rentiva14-gate-") as directory:
        scratch = Path(directory)
        (scratch / "backend_gate_settings.py").write_text(
            "from config.settings import *\n"
            f"DATABASES['default']['TEST'] = {{'NAME': {test_database!r}}}\n"
        )
        isolated = {
            **environment,
            # The personal .env opens demo mode, which a production check refuses.
            "DEMO_MODE": "False",
            "PYTHONPATH": str(scratch) + os.pathsep + str(BACKEND),
            "PRIVATE_MEDIA_ROOT": str(scratch / "private"),
        }
        manage = [str(PYTHON), "manage.py"]
        commands = [
            ("compilemessages", [*manage, "compilemessages", "--ignore=.venv"], {}),
            ("ruff", [str(BACKEND / ".venv/bin/ruff"), "check", "."], {}),
            ("migrations", [*manage, "makemigrations", "--check", "--dry-run"], {}),
            (
                "tests-default",
                [*manage, "test", "--noinput", "--settings=backend_gate_settings"],
                {"AXES_ENABLED": "False"},
            ),
            (
                "tests-axes",
                [*manage, "test", "--noinput", "--settings=backend_gate_settings"],
                {"AXES_ENABLED": "True"},
            ),
            (
                "deploy-default",
                [*manage, "check", "--deploy", "--fail-level", "ERROR"],
                {"DEBUG": "False", "ALLOWED_HOSTS": "example.com", "AXES_ENABLED": "False"},
            ),
            (
                "deploy-axes",
                [*manage, "check", "--deploy", "--fail-level", "ERROR"],
                {"DEBUG": "False", "ALLOWED_HOSTS": "example.com", "AXES_ENABLED": "True"},
            ),
            ("pip-check", [str(PYTHON), "-m", "pip", "check"], {}),
            (
                "schema",
                [
                    *manage,
                    "spectacular",
                    "--validate",
                    "--fail-on-warn",
                    "--file",
                    str(output / "openapi.yml"),
                ],
                {},
            ),
            (
                "pip-audit",
                [str(BACKEND / ".venv/bin/pip-audit"), "--strict", "-r", "requirements.txt"],
                {},
            ),
        ]
        try:
            for label, command, extra in commands:
                execute(label, command, {**isolated, **extra}, output, secrets, report)
        finally:
            # Only this invocation's previously absent test DB may be cleaned up.
            with psycopg.connect(**connection, autocommit=True) as admin:
                remains = admin.execute(
                    "SELECT 1 FROM pg_database WHERE datname=%s", [test_database]
                ).fetchone()
                if remains:
                    admin.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(
                            sql.Identifier(test_database)
                        )
                    )
                report["test_database_removed"] = not admin.execute(
                    "SELECT 1 FROM pg_database WHERE datname=%s", [test_database]
                ).fetchone()


def journeys(environment, output, secrets, report):
    for label in SCENARIOS:
        runtime = output / label / "runtime.json"
        runtime.parent.mkdir()
        command = [str(PYTHON), f"scripts/scenario_{label}.py", "--functional-only"]
        if label == "full_journey":
            command += ["--through", "lifecycle"]
        command += ["--output", str(runtime)]
        execute(label, command, environment, output, secrets, report)
        result = json.loads(runtime.read_text())
        if result.get("gate_status") != "passed" or not result.get("disposable_database_removed"):
            raise RuntimeError(f"{label} has incomplete functional/cleanup acceptance.")
        report["commands"][-1].update(
            checks=len(result["checks"]),
            database_removed=True,
            postman_requests=result.get("postman_requests"),
        )
        save(output / "results.json", report)
    execute(
        "oracle",
        [str(PYTHON), "-m", "unittest", "apps.assistant_evaluation.tests"],
        environment,
        output,
        secrets,
        report,
    )
    execute(
        "evaluation",
        [
            str(PYTHON),
            "scripts/evaluate_slice12.py",
            "--local-outcomes",
            "--require-acceptance",
            "--no-timings",
            "--output",
            str(output / "evaluation"),
        ],
        environment,
        output,
        secrets,
        report,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("gate", "journeys", "all"), default="all")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    values, connection = local_connection()
    secrets = [values.get(name, "") for name in ("SECRET_KEY", "DB_PASSWORD", "EMAIL_PASS")]
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "actor": "implementer; not an independent review",
        "phase": options.phase,
        "started_at_utc": datetime.now(UTC).isoformat(),
        "passed": False,
        "commands": [],
        "source_before": source_manifest(),
    }
    try:
        for phase, run in (("gate", gate), ("journeys", journeys)):
            if options.phase not in (phase, "all"):
                continue
            directory = output / phase
            directory.mkdir()
            args = (os.environ.copy(), directory, secrets, report)
            run(*args, connection) if phase == "gate" else run(*args)
        report["passed"] = True
    finally:
        report["source_after"] = source_manifest()
        report["source_stable"] = report["source_before"] == report["source_after"]
        report["passed"] = report["passed"] and report["source_stable"]
        report["finished_at_utc"] = datetime.now(UTC).isoformat()
        report["running"] = None
        save(output / "results.json", report)
        for phase in ("gate", "journeys"):
            if (output / phase).is_dir():
                save(output / phase / "results.json", report)
        print(
            json.dumps({"passed": report["passed"], "source_stable": report["source_stable"]}),
            flush=True,
        )
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
