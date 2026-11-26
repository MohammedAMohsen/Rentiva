"""Run affected operations/catalog regression modules in unique test databases."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "backend/scripts"))
import benchmark_backend  # noqa: E402
from verify_backend import local_connection, source_manifest  # noqa: E402

output = Path(sys.argv[1]).resolve()
values, connection = local_connection()
output.mkdir(parents=True, exist_ok=False)
report = {"actor": "implementer", "commands": [], "passed": False,
          "source_before": source_manifest()}
benchmark_backend.QUERY_TESTS = (
    "apps.rentals.test_operations", "apps.rentals.tests_review", "apps.catalog.tests",
)
secrets = [values.get(name, "") for name in ("SECRET_KEY", "DB_PASSWORD", "EMAIL_PASS")]
try:
    benchmark_backend.query_checks(output, secrets, report, connection)
    report["passed"] = True
finally:
    report["source_after"] = source_manifest()
    report["source_stable"] = report["source_before"] == report["source_after"]
    report["passed"] = report["passed"] and report["source_stable"]
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
if not report["passed"]:
    raise SystemExit(1)
