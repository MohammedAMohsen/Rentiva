from django.utils import translation
from rest_framework_simplejwt.authentication import JWTAuthentication

from .emails import language_for
from .staff_portal_access import require_staff_portal, requires_portal_verification


class AccountJWTAuthentication(JWTAuthentication):
    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None:
            # DRF validates fields only after authentication. Resolve preference
            # here so translated parameterized field messages use this account.
            translation.activate(language_for(result[0]))
            if requires_portal_verification(request):
                require_staff_portal(request, *result, check_action=True)
        return result
