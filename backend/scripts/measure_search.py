"""Measure the public search with the written queries in demo/search_queries.

Reads the development database through the real API and changes nothing. A query passes
when an expected item is among the first three results. The queries were written by
someone who had not seen the search code: fix the search, never the queries.

    .venv/bin/python scripts/measure_search.py --output /tmp/search.json
"""

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parents[1]
QUERIES = BACKEND / "demo" / "search_queries"
TOP = 3
PASSES = 10
CATALOG = "/api/v1/catalog/"


def ask(client, query):
    started = perf_counter()
    response = client.get(CATALOG, {"q": query})
    elapsed = (perf_counter() - started) * 1000
    if response.status_code != 200:
        raise SystemExit(f"Search answered {response.status_code}: {response.content[:200]!r}")
    return response.json(), elapsed


def measure(client, name, times):
    rows = []
    for case in json.loads((QUERIES / f"{name}.json").read_text(encoding="utf-8")):
        for _ in range(PASSES):
            body, elapsed = ask(client, case["q"])
            times.append(elapsed)
        top = [item["slug"] for item in body["results"][:TOP]]
        # An item the shop does not have is answered well by an empty or a weak result.
        passed = (
            bool(set(top) & set(case["expected"]))
            if case["expected"]
            else body["count"] == 0 or body.get("match_quality") == "weak"
        )
        rows.append({**case, "passed": passed, "count": body["count"], "top": top,
                     "match_quality": body.get("match_quality")})
    return rows


def summary(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["category"]].append(row["passed"])
    return {
        "passed": sum(row["passed"] for row in rows),
        "total": len(rows),
        "by_category": {
            name: f"{sum(values)}/{len(values)}" for name, values in sorted(groups.items())
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    options = parser.parse_args()
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
    sys.path.insert(0, str(BACKEND))
    import django

    django.setup()
    from django.conf import settings
    from django.db import transaction
    from django.test import Client

    settings.ALLOWED_HOSTS = ["testserver"]
    report, times = {}, []
    # Hundreds of searches in a row are this script's job, not abuse.
    with patch("rest_framework.throttling.SimpleRateThrottle.allow_request", return_value=True), \
            transaction.atomic():
        client = Client()
        ask(client, "warm up")
        for name in ("main", "needs", "absent", "holdout"):
            rows = measure(client, name, times)
            report[name] = summary(rows)
            print(name, json.dumps(report[name], ensure_ascii=False))
            # The control set stays sealed: only its totals are shown or saved.
            if name != "holdout":
                report[name]["rows"] = rows
        # The search counts words without a result. That cost is measured, then undone.
        transaction.set_rollback(True)
    times.sort()
    report["milliseconds"] = {
        "requests": len(times),
        "median": round(median(times), 1),
        "p95": round(times[int(len(times) * 0.95)], 1),
        "max": round(times[-1], 1),
    }
    print("milliseconds", json.dumps(report["milliseconds"]))
    if options.output:
        options.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
