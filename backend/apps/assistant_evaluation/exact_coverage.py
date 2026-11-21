import unicodedata


def identity_key(text):
    characters = []
    for character in unicodedata.normalize("NFKD", text).casefold():
        if not unicodedata.combining(character) and character != "ـ":
            characters.append(str(unicodedata.decimal(character, character)))
    return " ".join("".join(characters).split())


def exact_coverage(cases, catalog, ranked):
    published_sectors = {item["slug"] for item in catalog["sectors"] if item["published"]}
    groups = {}
    for sector in ("photography", "construction"):
        for language in ("ar", "en"):
            applicable = []
            for case in cases:
                if (case["sector"], case["language"]) != (sector, language):
                    continue
                if not case["search"]["answerable"]:
                    continue
                query = identity_key(case["search"]["filters"]["q"])
                matches = [
                    model["slug"]
                    for model in catalog["models"]
                    if model["sector"] == sector
                    and model["sector"] in published_sectors
                    and model["status"] == "published"
                    and query in {
                        identity_key(model["sku"]),
                        *(identity_key(name) for name in model["names"].values()),
                    }
                    and model["slug"] in case["search"]["relevance"]
                ]
                if matches:
                    applicable.append(
                        {
                            "id": case["id"],
                            "expected": matches,
                            "actual_rank_one": ranked[case["id"]][:1],
                            "passed": bool(ranked[case["id"]])
                            and ranked[case["id"]][0] in matches,
                        }
                    )
            groups[f"{sector}/{language}"] = {
                "numerator": sum(item["passed"] for item in applicable),
                "denominator": len(applicable),
                "cases": applicable,
                "passed": bool(applicable) and all(item["passed"] for item in applicable),
            }
    return {
        "scope": "Supplemental complete SKU/full-model-name coverage; frozen labels unchanged",
        "per_stratum": groups,
    }
