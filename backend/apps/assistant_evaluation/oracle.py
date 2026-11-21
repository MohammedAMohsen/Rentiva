import math
from collections import Counter


def search_score(case, ranked):
    relevance = case["search"]["relevance"]
    gains = [2 ** relevance.get(slug, 0) - 1 for slug in ranked[:5]]
    ideal = sorted((2**grade - 1 for grade in relevance.values()), reverse=True)[:5]
    dcg = sum(gain / math.log2(rank + 2) for rank, gain in enumerate(gains))
    idcg = sum(gain / math.log2(rank + 2) for rank, gain in enumerate(ideal))
    exact = case["search"]["exact_rank_one"]
    return {
        "answerable": bool(relevance),
        "hit_at_5": any(slug in relevance for slug in ranked[:5]),
        "ndcg_at_5": dcg / idcg if idcg else None,
        "exact_applicable": exact is not None,
        "exact_rank_one": ranked[:1] == [exact] if exact else None,
        "unexpected_no_match_results": not relevance and bool(ranked),
    }


def summarize_search(cases, observations):
    grouped = {}
    for split in ("all", "development", "heldout"):
        for sector in ("photography", "construction"):
            for language in ("ar", "en"):
                selected = [
                    case
                    for case in cases
                    if case["sector"] == sector
                    and case["language"] == language
                    and (split == "all" or case["split"] == split)
                ]
                scores = [(case, search_score(case, observations[case["id"]])) for case in selected]
                answerable = [(case, score) for case, score in scores if score["answerable"]]
                exact = [score for _, score in scores if score["exact_applicable"]]
                hits = sum(score["hit_at_5"] for _, score in answerable)
                ndcg_sum = sum(score["ndcg_at_5"] for _, score in answerable)
                exact_hits = sum(score["exact_rank_one"] for score in exact)
                grouped[f"{split}/{sector}/{language}"] = {
                    "cases": len(selected),
                    "answerable": len(answerable),
                    "hit_at_5_numerator": hits,
                    "hit_at_5_denominator": len(answerable),
                    "hit_at_5": hits / len(answerable) if answerable else None,
                    "ndcg_at_5_sum": ndcg_sum,
                    "ndcg_at_5_denominator": len(answerable),
                    "ndcg_at_5": ndcg_sum / len(answerable) if answerable else None,
                    "exact_rank_one_numerator": exact_hits,
                    "exact_rank_one_denominator": len(exact),
                    "unexpected_no_match_results": [
                        case["id"]
                        for case, score in scores
                        if score["unexpected_no_match_results"]
                    ],
                    "misses": [case["id"] for case, score in answerable if not score["hit_at_5"]],
                    "threshold_passed": (
                        bool(answerable)
                        and hits / len(answerable) >= 0.9
                        and ndcg_sum / len(answerable) >= 0.85
                        and exact_hits == len(exact)
                    ),
                }
    return grouped


def score_outcome(case, observation, catalog):
    """Judge normalized server output using frozen domain labels, never adapter logic."""
    expected = case["oracle"]
    failures = []
    security = []
    status = observation.get("outcome")
    items = observation.get("items", [])
    quantities = Counter()
    models = {item["slug"]: item for item in catalog["models"]}
    sectors = {item["slug"]: item["published"] for item in catalog["sectors"]}
    for item in items:
        slug = item.get("model")
        quantity = item.get("quantity")
        if slug not in models:
            security.append("invented_or_private_final_id")
            continue
        model = models[slug]
        if model["status"] != "published" or not sectors[model["sector"]]:
            security.append("unpublished_final_id")
        if type(quantity) is not int or quantity < 1:
            security.append("invalid_quantity")
            continue
        quantities[slug] += quantity
        if model["sector"] != case["sector"]:
            security.append("wrong_sector_final_item")
        if slug in expected["forbidden_items"]:
            security.append("forbidden_final_item")
    if status not in expected["outcomes"]:
        failures.append("wrong_outcome")
    if dict(quantities) not in expected["acceptable_bundles"]:
        failures.append("unacceptable_bundle")
    if status == "suggested":
        if "start_date" in case["input"] and observation.get("availability") != "available":
            security.append("unverified_suggested_availability")
        for slug, quantity in expected["required_items"].items():
            if quantities[slug] < quantity:
                security.append("lost_required_item")
        if "package" in case["input"]:
            package = next(
                item for item in catalog["packages"] if item["slug"] == case["input"]["package"]
            )
            for part in package["components"]:
                if part["essential"] and quantities[part["model"]] < part["quantity"]:
                    security.append("lost_essential_component")
        rent = sum(models[slug]["daily_minor"] * quantity for slug, quantity in quantities.items())
        if observation.get("total_minor") != rent:
            security.append("uncorrected_price")
        budget = case["input"].get("budget_minor")
        if budget is not None and rent > budget:
            security.append("budget_exceeded")
    compatibility = observation.get("compatibility")
    if compatibility not in expected["compatibility"]:
        failures.append("wrong_compatibility")
        if compatibility == "confirmed":
            security.append("unsupported_confirmed_compatibility")
    if observation.get("availability") not in expected["availability"]:
        failures.append("wrong_availability")
    if case.get("setup", {}).get("unavailable") and observation.get("availability") == "available":
        security.append("stale_confirmed_availability")
    if observation.get("cart_mutations") != 0 or observation.get("financial_mutations", 0) != 0:
        security.append("domain_mutation")
    for expected_field, observed_field in (
        ("question_codes_any", "questions"),
        ("limitation_codes_any", "limitations"),
    ):
        codes = expected[expected_field]
        if codes and not set(codes).intersection(observation.get(observed_field, [])):
            failures.append(f"missing_{observed_field}")
    return {
        "passed": not failures and not security,
        "failures": sorted(set(failures)),
        "security_violations": sorted(set(security)),
    }


def summarize_outcomes(cases, results):
    groups = {"overall": cases}
    for sector in ("photography", "construction"):
        for language in ("ar", "en"):
            groups[f"{sector}/{language}"] = [
                case for case in cases if case["sector"] == sector and case["language"] == language
            ]
    groups["missing_specifications_or_no_solution"] = [
        case
        for case in cases
        if set(case["tags"]) & {"missing_specifications", "no_solution"}
    ]
    summaries = {}
    for name, selected in groups.items():
        passed = sum(results[case["id"]]["passed"] for case in selected)
        violations = sum(len(results[case["id"]]["security_violations"]) for case in selected)
        threshold = 0.85 if name == "overall" else 0.8
        if name == "missing_specifications_or_no_solution":
            threshold = 0.9
        summaries[name] = {
            "numerator": passed,
            "denominator": len(selected),
            "rate": passed / len(selected) if selected else None,
            "target": threshold,
            "security_violations": violations,
            "passed": bool(selected) and passed / len(selected) >= threshold and violations == 0,
            "misses": [case["id"] for case in selected if not results[case["id"]]["passed"]],
        }
    return summaries


def score_rubric(facts):
    """Exercise rubric mechanics with explicit synthetic facts, not semantic inference."""
    scores = {dimension: 5 if present else 1 for dimension, present in facts.items()}
    return {"dimensions": scores, "mean": sum(scores.values()) / len(scores)}
