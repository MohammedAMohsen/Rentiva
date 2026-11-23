from django.test import SimpleTestCase
from drf_spectacular.generators import SchemaGenerator


class AccountSchemaTests(SimpleTestCase):
    def test_private_avatar_and_alternative_token_prefixes_are_explicit(self):
        schema = SchemaGenerator().get_schema(request=None, public=True)
        schemes = schema["components"]["securitySchemes"]
        self.assertEqual(schemes["bearerAuth"]["scheme"], "bearer")
        self.assertEqual(schemes["jwtAuth"]["name"], "Authorization")
        profile = schema["paths"]["/api/v1/profile/me/"]["get"]
        self.assertIn({"bearerAuth": []}, profile["security"])
        self.assertIn({"jwtAuth": []}, profile["security"])
        avatar = schema["components"]["schemas"]["Avatar"]["properties"]
        self.assertEqual(
            set(avatar),
            {
                "file_id",
                "download_url",
                "download_reference",
                "expires_at",
            },
        )
        download = schema["paths"]["/api/v1/files/{file_id}/download/"]["get"]
        self.assertTrue(
            any(
                item["name"] == "X-File-Reference" and item["in"] == "header" and item["required"]
                for item in download["parameters"]
            )
        )

    def test_portal_page_contracts_include_required_time_and_offline_metadata(self):
        schema = SchemaGenerator().get_schema(request=None, public=True)
        for path, fields in (
            ("/api/v1/staff/reports/", {"generated_at", "timezone", "start_date", "end_date"}),
            (
                "/api/v1/catalog/snapshot/",
                {"fetched_at", "offline_only", "requires_online_recheck"},
            ),
        ):
            response = schema["paths"][path]["get"]["responses"]["200"]
            reference = response["content"]["application/json"]["schema"]["$ref"]
            page = schema["components"]["schemas"][reference.rsplit("/", 1)[1]]
            required = {"count", "next", "previous", "results", *fields}
            self.assertEqual(set(page["properties"]), required)
            self.assertTrue(required <= set(page["required"]))
            self.assertEqual(page["properties"]["results"]["type"], "array")
            parameters = schema["paths"][path]["get"]["parameters"]
            page_parameter = next(item for item in parameters if item["name"] == "page")
            self.assertEqual(page_parameter["schema"]["type"], "integer")
            self.assertFalse(page_parameter.get("required", False))

        export = schema["paths"]["/api/v1/staff/reports/export/"]["get"]
        dates = {
            item["name"]: item
            for item in export["parameters"]
            if item["name"] in {"start_date", "end_date"}
        }
        self.assertEqual(set(dates), {"start_date", "end_date"})
        for parameter in dates.values():
            self.assertTrue(parameter["required"])
            self.assertEqual(parameter["schema"], {"type": "string", "format": "date"})
