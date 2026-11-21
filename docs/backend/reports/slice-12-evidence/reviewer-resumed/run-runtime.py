"""Reproduce slice 12 HTTP evidence and also exercise the development server."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[5]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "scripts"))

import verify_slice12 as runtime  # noqa: E402


def reviewed_scenario(proxy_port, web_port, manager, check, report, functional_only):
    runtime.scenario(proxy_port, web_port, manager, check, report, functional_only)
    from apps.accounts.models import User
    from apps.rentals.booking_fixtures import next_rental_day

    port = runtime.free_port()
    output = Path(__file__).resolve().parent / "runtime-runserver.txt"
    with output.open("w") as stream:
        process = subprocess.Popen(
            [sys.executable, "manage.py", "runserver", f"127.0.0.1:{port}", "--noreload"],
            cwd=BACKEND,
            env=os.environ.copy(),
            stdout=stream,
            stderr=subprocess.STDOUT,
        )
        try:
            client = runtime.client_for(port, User.objects.get(username="fixture499"))
            runtime.wait_until(lambda: client.request("GET", "/api/ready/")[0] == 200)
            status, body, headers = client.request(
                "POST", runtime.SUGGEST, runtime.task(next_rental_day(5))
            )
            check("development runserver suggestion HTTP", status, 200)
            check("development runserver validated selection", body["status"], "suggested")
            check("development runserver private response", headers["Cache-Control"], "no-store")
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    contents = output.read_text()
    check("development runserver log has no traceback", "Traceback (most recent call last)" in contents, False)
    report["independent_reviewer"] = "/root/s12_review_resumed"
    report["development_runserver"] = "Actual runserver --noreload; ready/suggestion/no-store and logs checked"
    check("reviewer source stays stable through development server", runtime.source_manifest(), report["source_manifest_before"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--functional-only", action="store_true")
    args = parser.parse_args()
    os.environ.update(
        ISOLATED_ASSISTANT="true",
        ISOLATED_TOPUPS="true",
        ISOLATED_SUPPORT="true",
        ASSISTANT_ACCOUNTING=json.dumps(runtime.ACCOUNTING),
        ASSISTANT_FAKE_SCENARIO="default",
        ASSISTANT_FAKE_DELAY="0",
    )
    runtime.run(
        args.output.resolve(),
        functional_only=args.functional_only,
        catalog_scenario=reviewed_scenario,
        scenario_name="slice12",
    )
