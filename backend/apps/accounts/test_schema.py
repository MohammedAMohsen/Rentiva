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
        self.assertEqual(set(avatar), {
            "file_id", "download_url", "download_reference", "expires_at",
        })
        download = schema["paths"]["/api/v1/files/{file_id}/download/"]["get"]
        self.assertTrue(any(
            item["name"] == "X-File-Reference" and item["in"] == "header" and item["required"]
            for item in download["parameters"]
        ))
