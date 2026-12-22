import hashlib
from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from .models import StaffAccess, StaffPasskey, StaffPasskeyPermit, User
from .staff_passkeys import issue_enrollment
from .staff_portal_access import SESSION_CLAIM, PortalRefreshToken, staff_session
from .staff_services import set_staff_grants

ORIGIN = "http://localhost:8042"
PREFIX = "/api/v1/staff/"
VERIFICATION = PREFIX + "verification/"
SETTINGS_PATH = PREFIX + "topup-channel/"
FAKE_CREDENTIAL = {"id": "dGVzdA", "rawId": "dGVzdA", "type": "public-key"}


@override_settings(
    STAFF_PORTAL_PASSKEYS=True,
    STAFF_PORTAL_ORIGIN=ORIGIN,
    STAFF_PORTAL_RP_ID="localhost",
)
class StaffPasskeyTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.operator = User.objects.create_user("issuer", "issuer@example.invalid", "test-password")
        cls.staff = User.objects.create_user("reviewer", "staff@example.invalid", "test-password")
        cls.customer = User.objects.create_user(
            "customer", "customer@example.invalid", "test-password"
        )
        StaffAccess.objects.update_or_create(
            user=cls.operator, defaults={"grants": ["team.manage"]}
        )
        StaffAccess.objects.update_or_create(
            user=cls.staff,
            defaults={"grants": ["finance", "settings.manage"]},
        )

    def setUp(self):
        self.refresh = PortalRefreshToken.for_user(self.staff)
        self.client = self.authenticated(self.refresh)
        self.session = staff_session(self.staff, self.refresh)

    def authenticated(self, token):
        client = APIClient(HTTP_ORIGIN=ORIGIN)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.access_token}")
        client.cookies[settings.REFRESH_COOKIE_NAME] = str(token)
        return client

    def open_session(self, *, verified_since=timedelta(), idle_since=timedelta()):
        now = timezone.now()
        self.session.verified_at = now - verified_since
        self.session.last_activity_at = now - idle_since
        self.session.save(update_fields=["verified_at", "last_activity_at"])

    def test_store_identity_alone_never_opens_staff_routes(self):
        self.assertEqual(self.client.get(VERIFICATION).data["state"], "enrollment_required")
        self.assertEqual(self.client.get(PREFIX + "me/").status_code, 200)
        self.assertEqual(
            self.client.get(PREFIX + "topups/").data["code"], "staff_verification_required"
        )
        self.assertEqual(self.client.get("/api/v1/wallet/").status_code, 200)
        outsider = self.authenticated(PortalRefreshToken.for_user(self.customer))
        self.assertEqual(outsider.get(VERIFICATION).status_code, 403)

    def test_timer_limits_and_lock_leave_the_customer_session_available(self):
        self.open_session(idle_since=timedelta(minutes=10))
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 403)
        self.open_session(verified_since=timedelta(minutes=30))
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 403)
        self.open_session(verified_since=timedelta(minutes=29), idle_since=timedelta(minutes=9))
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 200)
        self.assertEqual(self.client.post(VERIFICATION + "lock/").status_code, 204)
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 403)
        self.assertEqual(self.client.get("/api/v1/wallet/").status_code, 200)

    def test_refresh_preserves_portal_scope_and_logout_revokes_existing_access(self):
        self.open_session()
        rotated = self.client.post("/api/v1/auth/jwt/refresh/", {}, format="json")
        self.assertEqual(rotated.status_code, 200)
        self.assertEqual(
            AccessToken(rotated.data["access"])[SESSION_CLAIM], self.refresh[SESSION_CLAIM]
        )
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 200)
        self.assertEqual(
            self.client.post("/api/v1/auth/users/logout/", {}, format="json").status_code, 205
        )
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 403)
        self.assertEqual(self.client.get(VERIFICATION).data["state"], "login_required")

    def test_grant_change_revokes_the_previous_verified_session(self):
        self.open_session()
        set_staff_grants(self.operator, self.staff.pk, ["finance"])
        self.assertEqual(self.client.get(VERIFICATION).data["state"], "login_required")
        self.assertEqual(self.client.get(PREFIX + "topups/").status_code, 403)

    def test_enrollment_is_owned_and_cannot_use_a_revoked_issuer(self):
        with self.assertRaises(PermissionDenied):
            issue_enrollment(self.customer, self.staff)
        code = issue_enrollment(self.operator, self.staff)
        options = self.client.post(
            VERIFICATION + "options/",
            {
                "ceremony": "enroll",
                "code": code,
            },
            format="json",
        )
        self.assertEqual(options.status_code, 200)
        self.assertEqual(
            options.data["public_key"]["authenticatorSelection"]["userVerification"], "required"
        )
        StaffAccess.objects.filter(user=self.operator).update(grants=[])
        response = self.client.post(
            VERIFICATION + "verify/",
            {
                "challenge_id": options.data["challenge_id"],
                "credential": FAKE_CREDENTIAL,
            },
            format="json",
        )
        self.assertEqual(response.data["code"], "staff_verification_failed")
        self.session.refresh_from_db()
        self.assertEqual(self.session.challenge, {})
        self.assertFalse(StaffPasskey.objects.filter(user=self.staff).exists())

    @patch("apps.accounts.staff_passkeys.verify_registration_response")
    def test_enrollment_consumes_permit_and_recovery_revokes_old_access(self, verify):
        verify.return_value.credential_id = b"test-id"
        verify.return_value.credential_public_key = b"test-public-key"
        verify.return_value.sign_count = 0
        code = issue_enrollment(self.operator, self.staff)
        wrong_origin = self.client.post(
            VERIFICATION + "options/",
            {"ceremony": "enroll", "code": code},
            format="json",
            HTTP_ORIGIN="http://127.0.0.1:8042",
        )
        self.assertEqual(wrong_origin.data["code"], "staff_origin_required")
        options = self.client.post(
            VERIFICATION + "options/",
            {
                "ceremony": "enroll",
                "code": code,
            },
            format="json",
        )
        proof = {"challenge_id": options.data["challenge_id"], "credential": FAKE_CREDENTIAL}
        self.assertEqual(
            self.client.post(VERIFICATION + "verify/", proof, format="json").data["state"],
            "enrolled",
        )
        self.assertEqual(verify.call_args.kwargs["require_user_verification"], True)
        self.assertFalse(StaffPasskeyPermit.objects.filter(user=self.staff).exists())
        self.assertEqual(
            self.client.post(VERIFICATION + "verify/", proof, format="json").status_code, 403
        )
        issue_enrollment(self.operator, self.staff, recovery=True)
        self.assertIsNotNone(StaffPasskey.objects.get(user=self.staff).revoked_at)
        self.assertEqual(self.client.get(VERIFICATION).data["state"], "login_required")

    def test_sensitive_action_is_bound_to_the_exact_request_and_consumed_once(self):
        self.open_session()
        self.assertEqual(
            self.client.put(SETTINGS_PATH, {}, format="json").data["code"],
            "staff_action_verification_required",
        )
        self.session.action = {
            "path": "staff/topup-channel/",
            "method": "PUT",
            "proof_digest": hashlib.sha256(b"test-proof").hexdigest(),
            "expires_at": (timezone.now() + timedelta(minutes=1)).isoformat(),
            "binding": hashlib.sha256(b"\n{}").hexdigest(),
        }
        self.session.save(update_fields=["action"])
        headers = {"HTTP_X_STAFF_ACTION_PROOF": "test-proof"}
        altered = self.client.put(
            SETTINGS_PATH, {"beneficiary": "Different"}, format="json", **headers
        )
        self.assertEqual(altered.data["code"], "staff_action_verification_required")
        # The correct proof reaches the existing form validation. No financial write is made.
        self.assertEqual(
            self.client.put(SETTINGS_PATH, {}, format="json", **headers).status_code, 400
        )
        self.assertEqual(
            self.client.put(SETTINGS_PATH, {}, format="json", **headers).data["code"],
            "staff_action_verification_required",
        )
