"""Independent NEED-001 execution, using unchanged project gate/runtime helpers."""

import argparse
import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[4]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND / "scripts"))
import verify_backend as verifier

ACTOR = "independent reviewer /root/need001_independent_review"


def runtime(output, runserver):
    import verify_slice01
    import verify_slice02

    original = subprocess.Popen
    launched = []

    def scenario(proxy_port, web_port, manager, check, report, functional_only):
        original_curl = verify_slice02.curl_postman
        report["independent_public_image_decodes"] = []

        def checked_curl(request, variables, image):
            result = original_curl(request, variables, image)
            code, content = result
            url = verify_slice02.resolve(request["url"], variables)
            if code == 200 and "/api/v1/catalog/images/" in url:
                with Image.open(BytesIO(content)) as decoded:
                    decoded.load()
                    check("Independent public image decodes as WebP", decoded.format, "WEBP")
                    check("Independent public image stays within 512px", max(decoded.size) <= 512, True)
                    report["independent_public_image_decodes"].append({
                        "format": decoded.format, "width": decoded.width, "height": decoded.height,
                    })
            return result

        verify_slice02.curl_postman = checked_curl
        try:
            verify_slice02.catalog_scenario(
                proxy_port, web_port, manager, check, report, functional_only,
            )
        finally:
            verify_slice02.curl_postman = original_curl

    def launch(command, *args, **kwargs):
        if "gunicorn" in command:
            if runserver:
                bind = command[command.index("--bind") + 1]
                command = [sys.executable, "manage.py", "runserver", bind, "--noreload"]
            launched.append(list(command))
        return original(command, *args, **kwargs)

    subprocess.Popen = launch
    path = output / "runtime.json"
    try:
        verify_slice01.run(
            path,
            functional_only=runserver,
            catalog_scenario=scenario,
        )
    finally:
        subprocess.Popen = original
        if path.exists():
            report = json.loads(path.read_text())
            report["actor"] = ACTOR
            report["actual_web_commands"] = launched
            if runserver:
                report["environment"] = (
                    "disposable PostgreSQL/Redis/Nginx/Django runserver/Celery; fake mail"
                )
            verifier.save(path, report)
    result = json.loads(path.read_text())
    if result["gate_status"] != "passed" or not result.get("disposable_database_removed"):
        raise RuntimeError("Runtime or owned database cleanup did not pass.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("gate", "runtime", "runserver"))
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "actor": ACTOR,
        "phase": options.phase,
        "started_at_utc": datetime.now(UTC).isoformat(),
        "passed": False,
        "commands": [],
        "source_before": verifier.source_manifest(),
    }
    try:
        if options.phase == "gate":
            values, connection = verifier.local_connection()
            secrets = [values.get(name, "") for name in ("SECRET_KEY", "DB_PASSWORD", "EMAIL_PASS")]
            verifier.gate(os.environ.copy(), output, secrets, report, connection)
        else:
            runtime(output, options.phase == "runserver")
        report["passed"] = True
    finally:
        report["source_after"] = verifier.source_manifest()
        report["source_stable"] = report["source_before"] == report["source_after"]
        report["passed"] = report["passed"] and report["source_stable"]
        report["finished_at_utc"] = datetime.now(UTC).isoformat()
        report["running"] = None
        verifier.save(output / "results.json", report)
        print(json.dumps({key: report[key] for key in ("actor", "passed", "source_stable")}))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
