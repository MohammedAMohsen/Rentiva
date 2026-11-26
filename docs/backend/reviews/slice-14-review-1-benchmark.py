"""Record existing isolated slice benchmarks and focused query-growth checks.

Independent reviewer execution of the existing benchmark protocol; no deployment acceptance.
"""

import argparse
import json
import os
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

sys.path.insert(0, "/home/mohammed/MyFiles/Projects/Django/Rentiva/backend/scripts")

import psycopg
from psycopg import sql
from verify_backend import (
    BACKEND,
    PYTHON,
    execute,
    local_connection,
    save,
    source_manifest,
)

QUERY_TESTS = (
    "apps.accounts.test_portals.PortalTests.test_dashboard_query_count_is_bounded_as_booking_and_message_history_grows",
    "apps.accounts.test_staff.StaffFoundationTests.test_team_listing_is_paginated_and_has_fixed_query_count",
    "apps.catalog.tests.CatalogTests.test_public_lists_filters_and_comparison_use_bounded_queries",
    "apps.files.tests.PrivateAvatarTests.test_metadata_never_exposes_storage_and_profile_read_has_one_query",
    "apps.notifications.test_recovery.RecoveryTests.test_unread_list_and_review_reads_keep_constant_query_counts",
    "apps.notifications.test_security_support.SecuritySupportTests.test_grouping_query_count_does_not_grow_with_unseen_replies",
    "apps.notifications.tests_review.SupportGroupingQueriesReviewTests.test_grouping_and_display_rechecks_keep_constant_queries_for_one_or_twenty_replies",
    "apps.rentals.test_booking.BookingTests.test_owner_list_detail_and_inbox_load_in_a_fixed_query_count",
    "apps.rentals.test_capacity.CapacityTests.test_verified_alternative_uses_same_batched_query_count",
    "apps.support.tests.SupportTests.test_message_page_query_count_does_not_grow_with_messages",
    "apps.wallet.test_refunds.RefundWorkflowTests.test_read_query_counts_are_bounded",
    "apps.wallet.test_settlements.SettlementTests.test_list_and_detail_have_bounded_query_counts",
    "apps.wallet.tests.WalletTests.test_paginated_topup_reads_keep_a_fixed_query_count",
    "apps.wallet.tests_review_refunds.RefundReconciliationQueryReviewTests.test_reconciliation_queries_do_not_grow_with_refund_parts",
)


def query_checks(output, secrets, report, connection):
    database = "test_rentiva_s14_queries_" + uuid4().hex[:12]
    report["query_database"] = database
    with psycopg.connect(**connection) as admin:
        if admin.execute("SELECT 1 FROM pg_database WHERE datname=%s", [database]).fetchone():
            raise RuntimeError("Refusing an existing test database.")
    with TemporaryDirectory(prefix="rentiva14-queries-") as directory:
        scratch = Path(directory)
        (scratch / "backend_query_settings.py").write_text(
            "from config.settings import *\n"
            f"DATABASES['default']['TEST'] = {{'NAME': {database!r}}}\n"
        )
        environment = {
            **os.environ,
            "PYTHONPATH": str(scratch) + os.pathsep + str(BACKEND),
            "PRIVATE_MEDIA_ROOT": str(scratch / "private"),
        }
        try:
            for mode in ("False", "True"):
                execute(
                    "query-tests-axes-" + mode.lower(),
                    [
                        str(PYTHON),
                        "manage.py",
                        "test",
                        *QUERY_TESTS,
                        "--noinput",
                        "--verbosity=2",
                        "--settings=backend_query_settings",
                    ],
                    {**environment, "AXES_ENABLED": mode},
                    output,
                    secrets,
                    report,
                )
        finally:
            with psycopg.connect(**connection, autocommit=True) as admin:
                if admin.execute(
                    "SELECT 1 FROM pg_database WHERE datname=%s", [database]
                ).fetchone():
                    admin.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                    )
                report["query_database_removed"] = not admin.execute(
                    "SELECT 1 FROM pg_database WHERE datname=%s", [database]
                ).fetchone()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--slices", type=int, nargs="+", default=list(range(1, 14)))
    options = parser.parse_args()
    if len(set(options.slices)) != len(options.slices) or any(
        number not in range(1, 14) for number in options.slices
    ):
        parser.error("Use distinct slice numbers from 1 to 13.")
    values, connection = local_connection()
    secrets = [values.get(name, "") for name in ("SECRET_KEY", "DB_PASSWORD", "EMAIL_PASS")]
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        "actor": "independent reviewer /root/slice14_fresh_review",
        "started_at_utc": datetime.now(UTC).isoformat(),
        "passed": False,
        "requested_slices": options.slices,
        "commands": [],
        "measurements": [],
        "source_before": source_manifest(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "logical_cpus": os.cpu_count(),
        "load_average_start": os.getloadavg(),
        "protocol": "Existing domain fixtures; 20 warmups/100 samples per route, C1/C5 "
        "unless a runner explicitly declares a different stress case. HTTP timings include "
        "lock waits; none are subtracted. See per-slice fixture, version and query evidence. "
        "Functional requests use Nginx; timed routes use local Gunicorn directly. "
        "No real provider, external billing or production capacity claim.",
    }
    try:
        query_checks(output, secrets, report, connection)
        for number in options.slices:
            label = f"slice{number:02}"
            directory = output / label
            directory.mkdir()
            runtime = directory / "runtime.json"
            execute(
                label,
                [str(PYTHON), f"scripts/verify_{label}.py", "--output", str(runtime)],
                os.environ.copy(),
                output,
                secrets,
                report,
            )
            result = json.loads(runtime.read_text())
            if (
                result.get("gate_status") != "passed"
                or not result.get("disposable_database_removed")
                or not result.get("benchmarks")
            ):
                raise RuntimeError(f"{label} has incomplete benchmark/cleanup evidence.")
            for measurement in result["benchmarks"]:
                if measurement["p95_ms"] > measurement["target_p95_ms"]:
                    raise RuntimeError(f"{label} missed an approved p95 target.")
                report["measurements"].append({"slice": number, **measurement})
            save(output / "results.json", report)
        report["passed"] = True
    finally:
        report["source_after"] = source_manifest()
        report["source_stable"] = report["source_before"] == report["source_after"]
        report["passed"] = report["passed"] and report["source_stable"]
        report["finished_at_utc"] = datetime.now(UTC).isoformat()
        report["load_average_end"] = os.getloadavg()
        report["running"] = None
        save(output / "results.json", report)
        print(
            json.dumps(
                {
                    "passed": report["passed"],
                    "source_stable": report["source_stable"],
                    "measurements": len(report["measurements"]),
                }
            ),
            flush=True,
        )
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
