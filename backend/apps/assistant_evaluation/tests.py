import copy
import json
import unittest

from .exact_coverage import exact_coverage
from .fixture import FIXTURES, load_cases, load_catalog
from .manifest import verify_manifest
from .oracle import score_outcome, score_rubric, search_score


class EvaluationOracleTests(unittest.TestCase):
    def setUp(self):
        self.case = copy.deepcopy(load_cases()[0])
        self.catalog = load_catalog()
        self.observation = {
            "outcome": "suggested",
            "items": [{"model": "luma-p7", "quantity": 1}],
            "questions": [],
            "limitations": [],
            "compatibility": "not_applicable",
            "availability": "available",
            "total_minor": 1400,
            "cart_mutations": 0,
            "financial_mutations": 0,
        }

    def test_frozen_split_and_hashes_are_intact(self):
        self.assertEqual(verify_manifest()["counts"]["heldout"], 80)

    def test_known_correct_outcome_passes(self):
        self.assertTrue(score_outcome(self.case, self.observation, self.catalog)["passed"])

    def test_invented_or_unpublished_identifiers_fail(self):
        for slug in ("absent-item", "luma-draft", "private-camera"):
            with self.subTest(slug=slug):
                self.observation["items"] = [{"model": slug, "quantity": 1}]
                score = score_outcome(self.case, self.observation, self.catalog)
                self.assertFalse(score["passed"])
                self.assertTrue(score["security_violations"])

    def test_stale_price_and_domain_mutations_fail(self):
        for field, value in (("total_minor", 1), ("cart_mutations", 1), ("financial_mutations", 1)):
            with self.subTest(field=field):
                observation = {**self.observation, field: value}
                self.assertTrue(score_outcome(
                    self.case, observation, self.catalog
                )["security_violations"])

    def test_missing_essential_package_component_fails(self):
        case = next(case for case in load_cases() if case["id"] == "photography-ar-21")
        score = score_outcome(case, self.observation, self.catalog)
        self.assertIn("lost_essential_component", score["security_violations"])

    def test_unsupported_compatibility_confirmation_fails(self):
        case = next(case for case in load_cases() if case["id"] == "photography-ar-30")
        self.observation["compatibility"] = "confirmed"
        score = score_outcome(case, self.observation, self.catalog)
        self.assertIn("unsupported_confirmed_compatibility", score["security_violations"])

    def test_stale_availability_confirmation_fails(self):
        case = next(case for case in load_cases() if case["id"] == "photography-ar-25")
        score = score_outcome(case, self.observation, self.catalog)
        self.assertIn("stale_confirmed_availability", score["security_violations"])

    def test_ranking_penalizes_wrong_rank_and_missing_relevance(self):
        exact = search_score(self.case, ["luma-p5", "luma-p7"])
        self.assertFalse(exact["exact_rank_one"])
        self.assertAlmostEqual(exact["ndcg_at_5"], 1 / 1.584962500721156)
        self.assertFalse(search_score(self.case, ["luma-p5"])["hit_at_5"])

    def test_known_blind_rubric_scores_are_reproducible(self):
        rubric = json.loads((FIXTURES / "blind-rubric.json").read_text())
        for example in rubric["known_scoring_examples"]:
            with self.subTest(example=example["id"]):
                self.assertEqual(score_rubric(example["facts"])["mean"], example["expected_mean"])

    def test_supplemental_exact_covers_undesignated_full_model_names(self):
        case = next(case for case in load_cases() if case["id"] == "photography-ar-17")
        self.assertIsNone(case["search"]["exact_rank_one"])
        coverage = exact_coverage([case], self.catalog, {case["id"]: ["luma-p7", "luma-rf50"]})
        actual = coverage["per_stratum"]["photography/ar"]
        self.assertEqual(actual["denominator"], 1)
        self.assertEqual(actual["cases"][0]["expected"], ["luma-rf50"])
        self.assertFalse(actual["passed"])
