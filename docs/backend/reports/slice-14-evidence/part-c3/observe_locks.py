"""Sample local verifier lock waits without saving SQL, users or credentials."""

import argparse
import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep

import psycopg

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "backend/scripts"))
from verify_backend import local_connection  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("results", type=Path)
    parser.add_argument("output", type=Path)
    options = parser.parse_args()
    if options.output.exists():
        parser.error("Use a fresh output file.")
    _, connection = local_connection()
    report = {
        "started_at_utc": datetime.now(UTC).isoformat(),
        "interval_seconds": 0.1,
        "scope": "All active disposable verifier SQL, including setup and functional "
        "contention checks, not only timed HTTP. Approximate sampled backend wait time; "
        "not an exact per-request decomposition. Sub-interval waits may be missed. "
        "HTTP p95 includes waits with no subtraction.",
        "samples": 0,
        "lock_observations": {},
    }
    counts = Counter()
    started = monotonic()
    with psycopg.connect(**connection, autocommit=True) as admin:
        while monotonic() - started < 7200:
            try:
                result = json.loads(options.results.read_text())
            except json.JSONDecodeError:
                # The runner can be between truncate/write of its progress file.
                sleep(0.01)
                continue
            if result.get("finished_at_utc"):
                break
            rows = admin.execute(
                "SELECT wait_event, count(*) FROM pg_stat_activity "
                "WHERE datname ~ '^rentiva_slice[0-9]+_[0-9a-f]{12}$' "
                "AND wait_event_type='Lock' GROUP BY wait_event"
            ).fetchall()
            for event, count in rows:
                counts[(result.get("running") or "between-commands", event)] += count
            report["samples"] += 1
            report["lock_observations"] = {
                f"{label}:{event}": count for (label, event), count in sorted(counts.items())
            }
            options.output.write_text(json.dumps(report, indent=2) + "\n")
            sleep(0.1)
    report["finished_at_utc"] = datetime.now(UTC).isoformat()
    report["elapsed_seconds"] = round(monotonic() - started, 3)
    report["finished_with_runner"] = bool(result.get("finished_at_utc"))
    options.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
