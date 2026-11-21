import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from .fixture import FIXTURES, load_cases, load_catalog

ROOT = Path(__file__).parent
FROZEN_FILES = [
    FIXTURES / "catalog.json",
    FIXTURES / "cases.json",
    FIXTURES / "criteria.json",
    FIXTURES / "blind-rubric.json",
    ROOT / "oracle.py",
]


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def validate_fixture():
    cases = load_cases()
    counts = Counter((case["sector"], case["language"], case["split"]) for case in cases)
    expected = {
        (sector, language, split): count
        for sector in ("photography", "construction")
        for language in ("ar", "en")
        for split, count in (("development", 10), ("heldout", 20))
    }
    if dict(counts) != expected or len({case["id"] for case in cases}) != 120:
        raise AssertionError("The frozen 40/80 stratified split is invalid.")
    catalog = load_catalog()
    models = {item["slug"]: item for item in catalog["models"]}
    if len(models) != 300:
        raise AssertionError("The fixed catalog must contain 300 distinct models.")
    for case in cases:
        if case["input"]["language"] != case["language"]:
            raise AssertionError("The input language must match its labelled stratum.")
        if set(case["search"]["relevance"]) - models.keys():
            raise AssertionError("A relevance label names an absent synthetic model.")
        for bundle in case["oracle"]["acceptable_bundles"]:
            if set(bundle) - models.keys():
                raise AssertionError("An expected bundle names an absent synthetic model.")
    return cases, catalog


def freeze_manifest():
    path = FIXTURES / "manifest.json"
    if path.exists():
        raise RuntimeError("The evaluation is already frozen; criteria must not be overwritten.")
    cases, catalog = validate_fixture()
    document = {
        "schema_version": 1,
        "frozen_at_utc": datetime.now(UTC).isoformat(),
        "independence": "Expectations authored before baseline and before reading any fake code.",
        "counts": {
            "cases": len(cases),
            "development": sum(case["split"] == "development" for case in cases),
            "heldout": sum(case["split"] == "heldout" for case in cases),
            "models": len(catalog["models"]),
            "units": sum(item["units"] for item in catalog["models"]),
        },
        "sha256": {str(path.relative_to(ROOT)): file_hash(path) for path in FROZEN_FILES},
    }
    path.write_text(json.dumps(document, indent=2) + "\n")
    return document


def verify_manifest():
    path = FIXTURES / "manifest.json"
    document = json.loads(path.read_text())
    for relative, digest in document["sha256"].items():
        if file_hash(ROOT / relative) != digest:
            raise AssertionError(f"Frozen evaluation content changed: {relative}")
    validate_fixture()
    return document
