"""Compare operations query plans before/after ANALYZE in one disposable fixture."""

import argparse
import os
import sys
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "backend/scripts"))
import verify_slice07  # noqa: E402
from verify_slice01 import run  # noqa: E402


def profile(port, ops, finance, revision, report):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from rest_framework.test import APIRequestFactory, force_authenticate

    from apps.accounts.models import User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.operation_views import StaffTodayView

    verify_slice07.seed_benchmark_catalog()
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    owner = User.objects.get(username="fixture100")
    verify_slice07.seed_booking_history(owner, revision.quote, models, next_rental_day(5))
    entries = verify_slice07.seed_large_ledger(owner, finance)
    report["fixture"].update(models=300, units=1500, historical_bookings=5000,
                              ledger_entries=entries)
    report["query_profiles"] = {}
    for phase in ("before_analyze", "after_analyze"):
        if phase == "after_analyze":
            with connection.cursor() as cursor:
                cursor.execute("ANALYZE")
        request = APIRequestFactory().get("/api/v1/staff/today/")
        force_authenticate(request, ops)
        start = perf_counter()
        with CaptureQueriesContext(connection) as captured:
            response = StaffTodayView.as_view()(request)
            response.render()
        if response.status_code != 200:
            raise AssertionError(f"Staff today diagnostic: {response.status_code}")
        result = {"request_ms": round((perf_counter() - start) * 1000, 2),
                  "query_count": len(captured), "queries": []}
        for query in captured.captured_queries:
            if not query["sql"].startswith("SELECT"):
                continue
            with connection.cursor() as cursor:
                cursor.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query["sql"])
                plan = cursor.fetchone()[0]
            result["queries"].append({"sql": query["sql"], "observed_seconds": query["time"],
                                      "explain": plan})
        report["query_profiles"][phase] = result


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    with patch.object(verify_slice07, "benchmark", profile):
        verify_slice07.scenario(proxy_port, web_port, manager, check, report, False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a fresh output path.")
    os.environ.update(ISOLATED_TOPUPS="true", ISOLATED_INSPECTION_PHOTOS="true")
    run(args.output.resolve(), catalog_scenario=scenario, scenario_name="slice07")
