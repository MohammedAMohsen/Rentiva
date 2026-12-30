"""The one entry point for finding equipment by words, for the website and the assistant.

Words are matched as written first. Only a search that finds nothing is repeated with
tolerance for typos, so a correct query never gets approximate results.
"""

import re

from django.contrib.postgres.search import TrigramStrictWordSimilarity
from django.db.models import (
    Case,
    F,
    FloatField,
    Func,
    OuterRef,
    StringAgg,
    Subquery,
    TextField,
    Value,
    When,
)

from .models import ModelAlias, Tag
from .queries import (
    SAME_LETTERS,
    category_words,
    filter_models,
    fold,
    folded,
    order_models,
    search_models,
    without_affixes,
)

# Letters often swapped in misspelled words and in foreign names: ماتور/ماطور, غارمن/قارمن/جارمن.
SIMILAR_LETTERS = (SAME_LETTERS[0] + "ظطغقصذث", SAME_LETTERS[1] + "ضتججسدت")
# Below this a word shares too few letter groups to be the same word misspelled.
WORD_SIMILARITY = 0.35
# Only a near-certain word counts as understood. Anything less is shown but reported as
# weak: "fridge" is as close to "ridge" (a tent) as a real typing mistake is to its word.
CLEAR_SIMILARITY = 0.7
# The share of the query an item must cover to be shown, alone and next to the best item.
MINIMUM_SCORE = 0.35
SHARE_OF_BEST = 0.75

GOOD, WEAK, NONE = "good", "weak", "none"


def search_catalog(queryset, filters):
    """Return matching models and how well they answer the words, or None without words."""
    if not fold(filters.get("q", "")):
        return search_models(queryset, filters), None
    exact = search_models(queryset, filters)
    if exact.exists():
        return exact, GOOD
    return approximate_search(filter_models(queryset, filters), filters)


def approximate_search(queryset, filters):
    words = query_words(filters["q"])
    scores, complete, in_category = (
        score_models(queryset, words) if words else ({}, set(), set())
    )
    if not scores:
        return queryset.none(), NONE
    if complete:
        # Partial matches would keep the good label if a later filter left only them.
        scores = {pk: scores[pk] for pk in complete}
    best = max(scores.values())
    kept = [pk for pk, score in scores.items() if score >= best * SHARE_OF_BEST]
    found = queryset.filter(pk__in=kept)
    if filters.get("ordering", "relevance") == "relevance":
        found = found.order_by(
            Case(When(pk__in=in_category, then=Value(0)), default=Value(1)),
            Case(*(When(pk=pk, then=Value(-scores[pk])) for pk in kept), output_field=FloatField()),
            "slug",
        )
    else:
        found = order_models(found, filters["ordering"])
    return found, GOOD if complete else WEAK


def query_words(text):
    words = re.findall(r"\w+", fold(text, SIMILAR_LETTERS))
    # "المايك" and "للتخييم" ask for "مايك" and "تخييم".
    return list(dict.fromkeys(
        word[2:] if len(word) > 4 and word.startswith(("ال", "لل")) else word for word in words
    ))


def score_models(queryset, words):
    """Score each model by the share of the query's letters it matches, long words first.

    Return the scores, the models that match every word clearly, and those whose category
    name resembles every word.
    """
    rows = (
        queryset.alias(
            category_words=category_words(SIMILAR_LETTERS),
            search_text=folded(searchable_text(), SIMILAR_LETTERS),
        )
        .order_by()
        .values_list(
            "pk",
            *(word_similarity(word, "search_text") for word in words),
            *(word_similarity(without_affixes(word) or word, "category_words") for word in words),
        )
    )
    letters = sum(map(len, words))
    scores, complete, in_category = {}, set(), set()
    for pk, *similarities in rows:
        found = [value if value >= WORD_SIMILARITY else 0 for value in similarities]
        found, category = found[:len(words)], found[len(words):]
        score = sum(value * len(word) for value, word in zip(found, words, strict=True)) / letters
        if score >= MINIMUM_SCORE:
            scores[pk] = score
            if min(found) >= CLEAR_SIMILARITY:
                complete.add(pk)
            if all(category):
                in_category.add(pk)
    return scores, complete, in_category


def word_similarity(word, text):
    # One wrong digit is a different model, so numbers are never guessed.
    if any(character.isdigit() for character in word):
        return Case(
            When(**{f"{text}__contains": word}, then=Value(1.0)),
            default=Value(0.0),
            output_field=FloatField(),
        )
    return TrigramStrictWordSimilarity(word, F(text))


def searchable_text():
    aliases = ModelAlias.objects.filter(model_id=OuterRef("pk"))
    tags = Tag.objects.filter(equipment=OuterRef("pk"))
    # CONCAT_WS skips the missing parts of a model without aliases or tags.
    return Func(
        Value(" "),
        "name_ar_key", "name_en_key", "sku_key", "brand__label_key", "category__label_key",
        # "camra" is close to "camera", but not to "cameras".
        category_words(),
        joined(aliases, "model_id", "normalized_value"),
        joined(tags, "equipment", "label_key"),
        function="CONCAT_WS",
        output_field=TextField(),
    )


def joined(queryset, group, field):
    return Subquery(
        queryset.order_by().values(group).annotate(
            joined=StringAgg(field, delimiter=Value(" "))
        ).values("joined")
    )
