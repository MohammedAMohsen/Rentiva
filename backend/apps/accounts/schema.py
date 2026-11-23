from drf_spectacular.extensions import OpenApiAuthenticationExtension


class AccountTokenScheme(OpenApiAuthenticationExtension):
    target_class = "apps.accounts.authentication.AccountJWTAuthentication"
    name = ["bearerAuth", "jwtAuth"]
    priority = 1

    def get_security_requirement(self, auto_schema):
        # These are alternative prefixes for the same access token, not two
        # headers required together. Runtime authentication stays unchanged.
        return [{"bearerAuth": []}, {"jwtAuth": []}]

    def get_security_definition(self, auto_schema):
        return [
            {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
            {
                "type": "apiKey", "in": "header", "name": "Authorization",
                "description": "JWT <access-token>; alternative to Bearer <access-token>.",
            },
        ]
