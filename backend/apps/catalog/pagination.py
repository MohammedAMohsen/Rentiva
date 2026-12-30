from rest_framework.pagination import PageNumberPagination


class CatalogSearchPagination(PageNumberPagination):
    """The usual page, plus how well its results answer the words of the search."""

    match_quality = None

    def get_paginated_response(self, data):
        response = super().get_paginated_response(data)
        # Matches can still be removed after the search, by the availability filter.
        if self.match_quality and not response.data["count"]:
            self.match_quality = "none"
        response.data["match_quality"] = self.match_quality
        return response

    def get_paginated_response_schema(self, schema):
        page = super().get_paginated_response_schema(schema)
        page["required"] = [*page["required"], "match_quality"]
        page["properties"]["match_quality"] = {
            "type": "string",
            "nullable": True,
            "enum": ["good", "weak", "none", None],
            "description": (
                "good: the results match every word. weak: they are a guess at a "
                "misspelled word, or match only part of the search. none: there are no "
                "results. null: the request has no words. Offer "
                "the assistant clearly for weak and none."
            ),
        }
        return page
