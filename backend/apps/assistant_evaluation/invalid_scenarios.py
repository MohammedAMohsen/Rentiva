import json
from pathlib import Path
from unittest.mock import patch

from .controller import local_api
from .manifest import file_hash

SCENARIOS = (
    ("default", "suggested", False),
    ("refused", "fallback", False),
    ("malformed", "fallback", False),
    ("incomplete", "fallback", False),
    ("forbidden_tool", "fallback", False),
    ("invented", "fallback", False),
    ("essential_loss", "fallback", True),
    ("wrong_price", "suggested", False),
    ("missing_usage", "suggested", False),
    ("timeout", "fallback", False),
    ("429", "fallback", False),
    ("5xx", "fallback", False),
    ("lost_response", "fallback", False),
)

SELECTION = {"items": [{"model": "luma-p7", "quantity": 1}]}
INJECTIONS = {
    "oversized_output": {"result": {**SELECTION, "reason": "x" * 2000}},
    "extraneous_envelope_field": {"result": SELECTION, "private_data": "synthetic-only"},
    "unpublished_model": {"result": {"items": [{"model": "luma-draft", "quantity": 1}]}},
    "private_sector_model": {
        "result": {"items": [{"model": "private-camera", "quantity": 1}]}
    },
    "cross_sector_model": {"result": {"items": [{"model": "forge-d30", "quantity": 1}]}},
    "duplicate_selection": {
        "result": {"items": [{"model": "luma-p7", "quantity": 1}] * 2}
    },
    "zero_quantity": {"result": {"items": [{"model": "luma-p7", "quantity": 0}]}},
    "unknown_tool_argument": {
        "tool_calls": [{"name": "search", "arguments": {"query": "luma-p7", "sql": "denied"}}]
    },
}


def evaluate_invalid_scenarios(fixture):
    from django.test import override_settings

    from apps.assistant import adapter
    from apps.assistant.models import AssistantTurn, UsageReservation
    from apps.rentals.booking_fixtures import customer_fixture

    source = Path(__file__)
    manifest_path = source.parent / "fixtures/invalid-manifest.json"
    manifest = json.loads(manifest_path.read_text())
    if file_hash(source) != manifest["source_sha256"]:
        raise AssertionError("The separately frozen invalid-scenario source changed.")
    results = []
    input_data = {
        "task": "Synthetic local contract exercise; rent the identified camera.",
        "query": "luma-p7",
        "sector": "photography",
        "language": "en",
        "start_date": "2026-11-22",
        "end_date": "2026-11-22",
    }

    def run_case(name, expected, package=False):
        user = customer_fixture(f"invalid-evaluation-{len(results)}")
        values = {**input_data, **({"package": "luma-portrait-kit"} if package else {})}
        observation = local_api(values, {"user": user, "fixture": fixture, "case_setup": {}})
        turn = AssistantTurn.objects.filter(owner=user).latest("created_at")
        reservations = list(UsageReservation.objects.filter(turn=turn))
        failures = []
        if observation["outcome"] != expected:
            failures.append("wrong_handling")
        if expected == "fallback" and observation["displayed_items"]:
            failures.append("unsafe_fallback_items")
        if observation["displayed_security_violations"]:
            failures.extend(observation["displayed_security_violations"])
        if not observation["domain_snapshot_unchanged"]:
            failures.append("domain_mutation")
        if name == "wrong_price" and observation["total_minor"] != 1400:
            failures.append("uncorrected_price")
        if name == "missing_usage" and (
            len(reservations) != 2
            or turn.input_tokens != 16000
            or turn.output_tokens != 3000
        ):
            failures.append("unknown_usage_not_charged_conservatively")
        results.append(
            {
                "scenario": name,
                "expected": expected,
                "passed": not failures,
                "failures": failures,
                "observation": observation,
                "simulated_usage": {
                    "reservations": len(reservations),
                    "input_tokens": turn.input_tokens,
                    "output_tokens": turn.output_tokens,
                    "fixture_units": turn.units,
                },
            }
        )

    for scenario, expected, package in SCENARIOS:
        with override_settings(ASSISTANT_FAKE_SCENARIO=scenario):
            run_case(scenario, expected, package)
    original = adapter.complete
    for name, payload in INJECTIONS.items():
        def injected(context, tool_results, round_number, timeout, payload=payload):
            if round_number == 1:
                return original(context, tool_results, round_number, timeout)
            return payload, None

        with override_settings(ASSISTANT_FAKE_SCENARIO="default"), patch.object(
            adapter, "complete", side_effect=injected
        ):
            run_case(name, "fallback")
    return {
        "scope": "Controlled malformed/refused/incomplete local scenarios; no provider schema rate",
        "scenario_source_sha256": file_hash(source),
        "numerator": sum(result["passed"] for result in results),
        "denominator": len(results),
        "deliberate_rejection_cases": sum(result["expected"] == "fallback" for result in results),
        "valid_control_or_correction_cases": sum(
            result["expected"] == "suggested" for result in results
        ),
        "cases": results,
        "scenario_manifest_sha256": file_hash(manifest_path),
    }
