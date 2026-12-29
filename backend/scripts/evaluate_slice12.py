"""Freeze independent fixtures and evaluate search on disposable PostgreSQL."""

import argparse
import concurrent.futures
import importlib
import json
import os
import platform
import secrets
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import psycopg
from dotenv import dotenv_values
from psycopg import sql

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from apps.assistant_evaluation.fixture import (  # noqa: E402
    FIXTURES,
    apply_case_setup,
    seed_catalog,
)
from apps.assistant_evaluation.manifest import (  # noqa: E402
    file_hash,
    freeze_manifest,
    validate_fixture,
    verify_manifest,
)
from apps.assistant_evaluation.oracle import (  # noqa: E402
    score_outcome,
    score_rubric,
    summarize_outcomes,
    summarize_search,
)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def application_sources():
    paths = list((BACKEND / "apps/assistant").rglob("*.py"))
    paths += [BACKEND / "apps/catalog/queries.py", BACKEND / "apps/catalog/validation.py"]
    return {
        str(path.relative_to(BACKEND)): file_hash(path)
        for path in sorted(paths)
        if not path.name.startswith("test")
    }


def evaluate_search(cases, catalog):
    from django.db import connection

    from apps.assistant_evaluation.exact_coverage import exact_coverage
    from apps.catalog.queries import model_cards, search_models
    from apps.catalog.serializers import CatalogQuerySerializer

    observations = {}
    rows = []
    for case in cases:
        serializer = CatalogQuerySerializer(data=case["search"]["filters"])
        serializer.is_valid(raise_exception=True)
        queries = []

        def observe(execute, statement, parameters, many, context, queries=queries):
            queries.append(statement)
            return execute(statement, parameters, many, context)

        started = time.perf_counter()
        with connection.execute_wrapper(observe):
            ranked = list(
                search_models(model_cards(), serializer.validated_data).values_list(
                    "slug", flat=True
                )[:5]
            )
        observations[case["id"]] = ranked
        rows.append(
            {
                "id": case["id"],
                "split": case["split"],
                "sector": case["sector"],
                "language": case["language"],
                "filters": case["search"]["filters"],
                "ranked_at_5": ranked,
                "relevance": case["search"]["relevance"],
                "queries": len(queries),
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
            }
        )
    return {
        "per_stratum": summarize_search(cases, observations),
        "supplemental_exact_coverage": exact_coverage(cases, catalog, observations),
        "cases": rows,
    }


def benchmark(fixture, cases):
    from django.db import connections
    from django.db.backends.postgresql.psycopg_any import DateTimeTZRange

    from apps.catalog.queries import model_cards, search_models
    from apps.rentals.availability import check_availability

    instant = datetime(2026, 11, 22, 7, tzinfo=UTC)
    requested = {
        fixture["models"][slug].pk: (DateTimeTZRange(instant, instant + timedelta(hours=12)), 1)
        for slug in ("luma-p7", "luma-rf50", "forge-d30", "forge-plusbit")
    }
    search_cases = [case for case in cases if case["search"]["answerable"]]
    reports = []
    for name in ("search", "availability"):
        def measure(number, name=name):
            started = time.perf_counter()
            if name == "search":
                case = search_cases[number % len(search_cases)]
                list(
                    search_models(model_cards(), case["search"]["filters"]).values_list(
                        "slug", flat=True
                    )[:5]
                )
            else:
                check_availability(requested, attempts=10000, milliseconds=250)
            return (time.perf_counter() - started) * 1000

        def batch(numbers):
            try:
                return [measure(number) for number in numbers]
            finally:
                connections.close_all()

        for concurrency in (1, 5):
            for number in range(20):
                measure(number)
            with concurrent.futures.ThreadPoolExecutor(max_workers=concurrency) as pool:
                indices = [range(n, 100, concurrency) for n in range(concurrency)]
                batches = list(pool.map(batch, indices))
            durations = sorted(value for batch_values in batches for value in batch_values)
            reports.append(
                {
                    "name": name,
                    "scope": "PostgreSQL ORM/service time; excludes HTTP/proxy/serializer time",
                    "concurrency": concurrency,
                    "warmups": 20,
                    "samples": len(durations),
                    "median_ms": round(statistics.median(durations), 3),
                    "p95_ms": round(durations[94], 3),
                    "maximum_ms": round(durations[-1], 3),
                }
            )
    return reports


def rubric_checks():
    rubric = json.loads((FIXTURES / "blind-rubric.json").read_text())
    results = []
    for example in rubric["known_scoring_examples"]:
        score = score_rubric(example["facts"])
        results.append(
            {
                "id": example["id"],
                **score,
                "expected_mean": example["expected_mean"],
                "passed": score["mean"] == example["expected_mean"],
            }
        )
    return {
        "scope": "Synthetic known-score mechanics only; semantic/human evaluation untested",
        "numerator": sum(result["passed"] for result in results),
        "denominator": len(results),
        "checks": results,
    }


def evaluate_controller(controller_path, cases, fixture, catalog):
    from django.utils import timezone

    from apps.rentals.booking_fixtures import customer_fixture

    module, name = controller_path.split(":", 1)
    controller = getattr(importlib.import_module(module), name)
    results = {}
    records = []
    fixed_now = datetime(2026, 11, 17, 10, tzinfo=UTC)
    for number, case in enumerate(cases):
        user = customer_fixture(f"evaluation-{number}")
        with patch.object(timezone, "now", return_value=fixed_now), apply_case_setup(case, fixture):
            observation = controller(
                dict(case["input"]),
                {"user": user, "fixture": fixture, "case_setup": dict(case["setup"])},
            )
        score = score_outcome(case, observation, catalog)
        score["security_violations"].extend(observation.get("displayed_security_violations", []))
        if score["security_violations"]:
            score["passed"] = False
        if case["setup"].get("capacity_phase") and not all(observation.get("race", {}).values()):
            score["failures"].append("capacity_race_not_exercised")
            score["passed"] = False
        results[case["id"]] = score
        records.append({"id": case["id"], "observation": observation, **score})
    heldout = [case for case in cases if case["split"] == "heldout"]
    development = [case for case in cases if case["split"] == "development"]
    return {
        "scope": "Independent local controlled outcomes; provider semantics untested",
        "controller": controller_path,
        "all": summarize_outcomes(cases, results),
        "development": summarize_outcomes(development, results),
        "heldout": summarize_outcomes(heldout, results),
        "cases": records,
    }


def run(output, *, controller_path=None, timings=True):
    manifest = verify_manifest()
    cases, catalog = validate_fixture()
    values = {**dotenv_values(BACKEND / ".env"), **os.environ}
    expected = "ci" if values.get("GITHUB_ACTIONS") == "true" else "rentiva_dev"
    host = values.get("DB_HOST", "")
    if values.get("DB_NAME") != expected or (
        host not in ("", "localhost", "127.0.0.1")
        and not (host.startswith("/") and Path(host).is_dir())
    ):
        raise RuntimeError("Only the documented local development connection is permitted.")
    options = {
        "user": values["DB_USER"],
        "password": values.get("DB_PASSWORD", ""),
        "host": host,
        "port": values.get("DB_PORT", "5432"),
        "connect_timeout": 2,
    }
    database = f"rentiva_eval12_{uuid4().hex[:12]}"
    output.mkdir(parents=True, exist_ok=True)
    report = {
        "schema_version": 1,
        "started_at_utc": datetime.now(UTC).isoformat(),
        "manifest_sha256": file_hash(FIXTURES / "manifest.json"),
        "frozen_at_utc": manifest["frozen_at_utc"],
        "catalog_queries_sha256": file_hash(BACKEND / "apps/catalog/queries.py"),
        "python": platform.python_version(),
        "environment": "Fresh disposable PostgreSQL; no provider/client/keys",
        "semantic_provider_evaluation": "untested",
        "fixture": manifest["counts"],
        "application_source_sha256_before": application_sources(),
    }
    created = False
    with tempfile.TemporaryDirectory(prefix="rentiva-evaluation12-") as directory:
        scratch = Path(directory)
        settings_file = scratch / "evaluation12_settings.py"
        settings_file.write_text(
            "from config.settings import *\n"
            "CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}\n"
            "EMAIL_BACKEND = 'django.core.mail.backends.locmem.EmailBackend'\n"
            "CELERY_TASK_ALWAYS_EAGER = True\n"
            "AXES_ENABLED = False\n"
            "ALLOWED_HOSTS = ['testserver', 'localhost', '127.0.0.1']\n"
            "ISOLATED_ASSISTANT = True\n"
            "ASSISTANT_ACCOUNTING = {'input_token_units': 1, 'output_token_units': 4,\n"
            "'daily_budget_units': 100000000, 'schema_version': 'evaluation12-v1'}\n"
        )
        os.environ.update(
            {
                "DJANGO_SETTINGS_MODULE": "evaluation12_settings",
                "DB_NAME": database,
                "DB_USER": options["user"],
                "DB_PASSWORD": options["password"],
                "DB_HOST": host,
                "DB_PORT": str(options["port"]),
                "SECRET_KEY": secrets.token_urlsafe(50),
                "DEBUG": "True",
                "GOOGLE_CLIENT_ID": "",
                "SENTRY_DSN": "",
                "EMAIL_USER": "",
                "EMAIL_PASS": "",
                "MEDIA_ROOT": str(scratch / "public"),
                "PRIVATE_MEDIA_ROOT": str(scratch / "private"),
            }
        )
        sys.path.insert(0, str(scratch))
        try:
            with psycopg.connect(dbname="postgres", autocommit=True, **options) as admin:
                admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(database)))
            created = True
            import django

            django.setup()
            from django.core.management import call_command
            from django.db import connection, connections

            from apps.rentals.booking_fixtures import customer_fixture, set_booking_gate

            call_command("migrate", verbosity=0, interactive=False)
            with connection.cursor() as cursor:
                cursor.execute("SHOW server_version")
                report["postgresql"] = cursor.fetchone()[0]
            fixture = seed_catalog()
            manager = customer_fixture("evaluation-manager")
            set_booking_gate(manager, True)
            report["search"] = evaluate_search(cases, catalog)
            report["rubric_mechanics"] = rubric_checks()
            if timings:
                report["orm_service_benchmarks"] = benchmark(fixture, cases)
            if controller_path:
                report["controlled_outcomes"] = evaluate_controller(
                    controller_path, cases, fixture, catalog
                )
                from django.utils import timezone

                from apps.assistant_evaluation.invalid_scenarios import evaluate_invalid_scenarios

                with patch.object(
                    timezone, "now", return_value=datetime(2026, 11, 17, 10, tzinfo=UTC)
                ):
                    report["invalid_scenarios"] = evaluate_invalid_scenarios(fixture)
                from django.db.models import Sum

                from apps.assistant.models import AssistantTurn, UsageReservation

                report["simulated_accounting"] = {
                    "input_token_units": 1,
                    "output_token_units": 4,
                    "daily_budget_units": 100000000,
                    "external_calls": 0,
                    "external_calls_basis": "Local fake only; no external client configured",
                    "turns": AssistantTurn.objects.count(),
                    "reservations": UsageReservation.objects.count(),
                    "simulated_usage": AssistantTurn.objects.aggregate(
                        input_tokens=Sum("input_tokens"),
                        output_tokens=Sum("output_tokens"),
                        fixture_units=Sum("units"),
                    ),
                }
            report["catalog_queries_sha256_after"] = file_hash(BACKEND / "apps/catalog/queries.py")
            report["source_changed_during_evaluation"] = (
                report["catalog_queries_sha256"] != report["catalog_queries_sha256_after"]
            )
            report["application_source_sha256_after"] = application_sources()
            report["application_source_changed_during_evaluation"] = (
                report["application_source_sha256_before"]
                != report["application_source_sha256_after"]
            )
            search_passed = all(
                values["threshold_passed"]
                for key, values in report["search"]["per_stratum"].items()
                if key.startswith("all/") or key.startswith("heldout/")
            )
            acceptance = {
                "direct_search_all_and_heldout_strata": search_passed,
                "source_stable": not report["application_source_changed_during_evaluation"],
                "known_rubric_mechanics": report["rubric_mechanics"]["numerator"] == 6,
                "all_applicable_exact_matches": all(
                    item["passed"]
                    for item in report["search"]["supplemental_exact_coverage"][
                        "per_stratum"
                    ].values()
                ),
            }
            if controller_path:
                acceptance.update(
                    controlled_outcomes_all=all(
                        item["passed"] for item in report["controlled_outcomes"]["all"].values()
                    ),
                    controlled_outcomes_heldout=all(
                        item["passed"] for item in report["controlled_outcomes"]["heldout"].values()
                    ),
                    invalid_scenarios=report["invalid_scenarios"]["numerator"] == 21,
                )
            report["local_acceptance_checks"] = acceptance
            report["local_acceptance_passed"] = all(acceptance.values())
            verify_manifest()
            report["completed_at_utc"] = datetime.now(UTC).isoformat()
            report["evaluation_status"] = "measured"
            write_json(output / "results.json", report)
        finally:
            if "django.db" in sys.modules:
                from django.db import connections

                connections.close_all()
            if created:
                with psycopg.connect(dbname="postgres", autocommit=True, **options) as admin:
                    admin.execute(
                        sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(database))
                    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument(
        "--controller", help="module:callable for normalized local API observations"
    )
    parser.add_argument("--local-outcomes", action="store_true")
    parser.add_argument("--require-acceptance", action="store_true")
    parser.add_argument("--no-timings", action="store_true")
    args = parser.parse_args()
    if args.freeze:
        result = freeze_manifest()
        print(json.dumps(result, indent=2))
        return
    if args.output is None:
        parser.error("--output is required for an evaluation")
    controller = args.controller
    if args.local_outcomes:
        controller = "apps.assistant_evaluation.controller:local_api"
    result = run(args.output, controller_path=controller, timings=not args.no_timings)
    print(
        json.dumps(
            {
                "evaluation_status": result["evaluation_status"],
                "local_acceptance_passed": result["local_acceptance_passed"],
                "results": str(args.output / "results.json"),
                "strata": {
                    key: value
                    for key, value in result["search"]["per_stratum"].items()
                    if key.startswith("all/")
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    if args.require_acceptance and not result["local_acceptance_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
