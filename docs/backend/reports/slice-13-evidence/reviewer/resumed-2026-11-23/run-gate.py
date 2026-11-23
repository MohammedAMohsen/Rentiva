"""Run the independent reviewer gate with unique disposable test database names."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4


ROOT = Path(__file__).resolve().parents[6]
BACKEND = ROOT / "backend"
OUTPUT = Path(__file__).resolve().parent
PYTHON = BACKEND / ".venv/bin/python"


def source_manifest():
    files = [
        *BACKEND.joinpath("apps").rglob("*.py"),
        *BACKEND.joinpath("config").rglob("*.py"),
        *BACKEND.joinpath("scripts").glob("*.py"),
        BACKEND / "requirements.txt",
        *BACKEND.joinpath("locale").rglob("*.po"),
        *BACKEND.joinpath("locale").rglob("*.mo"),
        ROOT / ".github/workflows/ci.yml",
        *ROOT.joinpath("postman").glob("*.json"),
    ]
    return {
        str(path.relative_to(ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(files)
    }


def main():
    report = {"reviewer": "/root/slice13_review", "source_before": source_manifest(), "commands": []}
    with tempfile.TemporaryDirectory(prefix="rentiva-s13-reviewer-gate-") as directory:
        scratch = Path(directory)
        settings = scratch / "reviewer_resumed_settings.py"
        test_name = f"test_rentiva_s13_reviewer_resumed_{uuid4().hex[:10]}"
        report["test_database"] = test_name
        settings.write_text(
            "from config.settings import *\n"
            f"DATABASES['default']['TEST'] = {{'NAME': {test_name!r}}}\n"
        )
        environment = {
            **os.environ,
            "PYTHONPATH": str(scratch),
            "PRIVATE_MEDIA_ROOT": str(scratch / "private"),
        }
        commands = [
            ("compilemessages", [str(PYTHON), "manage.py", "compilemessages", "--ignore=.venv"], {}),
            ("ruff", [str(BACKEND / ".venv/bin/ruff"), "check", "."], {}),
            ("migrations", [str(PYTHON), "manage.py", "makemigrations", "--check", "--dry-run"], {}),
            ("tests-default", [str(PYTHON), "manage.py", "test", "--noinput", "--settings=reviewer_resumed_settings"], {"AXES_ENABLED": "False"}),
            ("tests-axes", [str(PYTHON), "manage.py", "test", "--noinput", "--settings=reviewer_resumed_settings"], {"AXES_ENABLED": "True"}),
            ("deploy-default", [str(PYTHON), "manage.py", "check", "--deploy", "--fail-level", "ERROR"], {"DEBUG": "False", "ALLOWED_HOSTS": "example.com", "AXES_ENABLED": "False"}),
            ("deploy-axes", [str(PYTHON), "manage.py", "check", "--deploy", "--fail-level", "ERROR"], {"DEBUG": "False", "ALLOWED_HOSTS": "example.com", "AXES_ENABLED": "True"}),
            ("pip-check", [str(PYTHON), "-m", "pip", "check"], {}),
            ("schema", [str(PYTHON), "manage.py", "spectacular", "--validate", "--fail-on-warn", "--file", str(OUTPUT / "openapi.yml")], {}),
            ("pip-audit", [str(BACKEND / ".venv/bin/pip-audit"), "--strict", "-r", "requirements.txt"], {}),
        ]
        for label, command, extra in commands:
            started = time.monotonic()
            with (OUTPUT / f"gate-{label}.txt").open("w") as stream:
                result = subprocess.run(command, cwd=BACKEND, env={**environment, **extra}, stdout=stream, stderr=subprocess.STDOUT)
            record = {"name": label, "command": command, "environment_overrides": extra, "exit_code": result.returncode, "elapsed_seconds": round(time.monotonic() - started, 3)}
            report["commands"].append(record)
            print(json.dumps(record), flush=True)
            (OUTPUT / "gate-results.json").write_text(json.dumps(report, indent=2) + "\n")
        report["source_after"] = source_manifest()
        report["source_stable"] = report["source_before"] == report["source_after"]
        report["passed"] = report["source_stable"] and all(record["exit_code"] == 0 for record in report["commands"])
        (OUTPUT / "gate-results.json").write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps({"passed": report["passed"], "source_stable": report["source_stable"]}), flush=True)


if __name__ == "__main__":
    main()
