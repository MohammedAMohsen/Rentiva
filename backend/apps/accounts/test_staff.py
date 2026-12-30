from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.management import call_command
from django.db import transaction
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .access import MANAGER_GRANTS, has_grant, lock_access
from .models import AuditEvent, OperatingState, OperatingVersion, StaffAccess, User
from .operating import CommercialOperationsDisabled, lock_operating_state
from .staff_services import bootstrap_manager, invitation_reference, invite_staff
from .staff_tasks import resume_staff_invitations, send_staff_invitation


class StaffFoundationTests(TestCase):
    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        self.manager = User.objects.create_user(username="manager", email="manager@example.test")
        self.customer = User.objects.create_user(username="customer", email="customer@example.test")
        StaffAccess.objects.filter(user=self.manager).update(grants=list(MANAGER_GRANTS))
        self.client = APIClient()

    def manager_login(self):
        self.client.force_authenticate(self.manager)

    def create_invitation(self):
        with self.captureOnCommitCallbacks(execute=True):
            return invite_staff(self.manager, self.customer.email, ["operations"])

    def test_anonymous_and_ordinary_staff_cannot_use_team_or_settings(self):
        for path in ("/api/v1/staff/team/", "/api/v1/staff/settings/"):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.customer.is_staff = self.customer.is_superuser = True
        self.customer.save()
        self.client.force_authenticate(self.customer)
        for path in ("/api/v1/staff/team/", "/api/v1/staff/settings/"):
            self.assertEqual(self.client.get(path).status_code, 403)

    def test_manager_has_no_financial_or_support_grant_implicitly(self):
        self.assertFalse(has_grant(self.manager, "finance"))
        self.assertFalse(has_grant(self.manager, "support"))
        self.assertTrue(has_grant(self.manager, "team.manage"))

    def test_grant_is_not_cached_in_an_existing_session(self):
        self.manager_login()
        self.assertEqual(self.client.get("/api/v1/staff/team/").status_code, 200)
        StaffAccess.objects.filter(user=self.manager).update(grants=[])
        self.assertEqual(self.client.get("/api/v1/staff/team/").status_code, 403)
        with self.assertRaises(Exception) as raised:
            lock_access(self.manager, "team.manage")
        self.assertEqual(raised.exception.status_code, 403)

    def test_team_mutation_uses_server_actor_and_is_audited(self):
        self.manager_login()
        StaffAccess.objects.filter(user=self.customer).update(grants=["support"])
        response = self.client.put(
            f"/api/v1/staff/team/{self.customer.pk}/grants/",
            {"grants": ["operations"], "actor": self.customer.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        event = AuditEvent.objects.get(action="staff.grants_changed")
        self.assertEqual(event.actor, self.manager)
        self.assertEqual(event.changes["after"], ["operations"])
        self.assertFalse(has_grant(self.customer, "finance"))

    def test_customer_cannot_grant_self_and_manager_cannot_expand_self(self):
        for user in (self.customer, self.manager):
            self.client.force_authenticate(user)
            response = self.client.put(
                f"/api/v1/staff/team/{user.pk}/grants/",
                {"grants": ["finance"]},
                format="json",
            )
            self.assertEqual(response.status_code, 403)

    def test_invalid_grants_and_configuration_inputs_return_400(self):
        self.manager_login()
        for grants in (["root"], ["finance", "finance"], [{"finance": True}]):
            response = self.client.put(
                f"/api/v1/staff/team/{self.customer.pk}/grants/",
                {"grants": grants},
                format="json",
            )
            self.assertEqual(response.status_code, 400)
        for body in (
            [],
            {"configuration": {"secret": "no"}},
            {"configuration": {"pickup_address": []}},
        ):
            self.assertEqual(
                self.client.post("/api/v1/staff/settings/", body, format="json").status_code, 400
            )

    def test_team_listing_is_paginated_and_has_fixed_query_count(self):
        for number in range(12):
            user = User.objects.create_user(
                username=f"staff{number}", email=f"s{number}@example.test"
            )
            StaffAccess.objects.filter(user=user).update(grants=["support"])
        self.manager_login()
        with self.assertNumQueries(3):
            response = self.client.get("/api/v1/staff/team/")
        self.assertEqual(response.data["count"], 13)
        self.assertEqual(len(response.data["results"]), 10)
        self.assertNotIn("password", response.data["results"][0])

    def test_invitation_requires_matching_active_email_and_is_single_use(self):
        invitation = self.create_invitation()
        reference = invitation_reference(invitation)
        third = User.objects.create_user(username="third", email="third@example.test")
        self.client.force_authenticate(third)
        response = self.client.post(
            "/api/v1/staff/team/invitations/accept/",
            {"reference": reference},
            format="json",
        )
        self.assertEqual(response.status_code, 404)
        self.client.force_authenticate(self.customer)
        response = self.client.post(
            "/api/v1/staff/team/invitations/accept/",
            {"reference": reference},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(has_grant(self.customer, "operations"))
        self.assertFalse(has_grant(self.customer, "finance"))
        self.assertEqual(
            self.client.post(
                "/api/v1/staff/team/invitations/accept/",
                {"reference": reference},
                format="json",
            ).status_code,
            400,
        )

    def test_expired_revoked_tampered_and_wrong_purpose_invites_are_refused(self):
        from django.core import signing

        for mode in ("expired", "revoked", "tampered", "purpose"):
            invitation = self.create_invitation()
            reference = invitation_reference(invitation)
            if mode == "expired":
                invitation.expires_at = timezone.now() - timedelta(seconds=1)
                invitation.save(update_fields=["expires_at"])
            elif mode == "revoked":
                invitation.revoked_at = timezone.now()
                invitation.save(update_fields=["revoked_at"])
            elif mode == "tampered":
                reference += "bad"
            else:
                reference = signing.dumps({"invitation": str(invitation.public_id)}, salt="other")
            self.client.force_authenticate(self.customer)
            response = self.client.post(
                "/api/v1/staff/team/invitations/accept/",
                {"reference": reference},
                format="json",
            )
            self.assertEqual(response.status_code, 400, mode)
        self.assertFalse(has_grant(self.customer, "operations"))

    def test_inviter_revocation_stops_outstanding_invitation(self):
        invitation = self.create_invitation()
        StaffAccess.objects.filter(user=self.manager).update(grants=[])
        self.client.force_authenticate(self.customer)
        self.assertEqual(
            self.client.post(
                "/api/v1/staff/team/invitations/accept/",
                {"reference": invitation_reference(invitation)},
                format="json",
            ).status_code,
            403,
        )

    def test_invitation_token_is_only_in_email_not_api_or_audit(self):
        self.manager_login()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/v1/staff/team/invitations/",
                {"email": self.customer.email.upper(), "grants": ["operations"]},
                format="json",
            )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("reference", response.data)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("دعوة", mail.outbox[0].subject)
        self.assertNotIn("reference", str(list(AuditEvent.objects.values())))

    def test_email_unknown_result_is_not_blindly_retried(self):
        with self.captureOnCommitCallbacks(execute=False):
            invitation = invite_staff(self.manager, self.customer.email, ["support"])
        with patch("django.core.mail.EmailMultiAlternatives.send", side_effect=OSError):
            send_staff_invitation(invitation.pk)
        invitation.refresh_from_db()
        self.assertEqual(invitation.delivery_state, "needs_review")
        with patch("django.core.mail.EmailMultiAlternatives.send") as send:
            send_staff_invitation(invitation.pk)
            resume_staff_invitations()
        send.assert_not_called()

    def test_manager_bootstrap_is_once_and_records_no_password(self):
        StaffAccess.objects.all().update(grants=[])
        output = StringIO()
        call_command("bootstrap_manager", email=self.manager.email, stdout=output)
        self.assertEqual(
            set(StaffAccess.objects.get(user=self.manager).grants), set(MANAGER_GRANTS)
        )
        from rest_framework.exceptions import ValidationError

        with self.assertRaises(ValidationError):
            bootstrap_manager(self.customer.email)
        self.assertEqual(AuditEvent.objects.filter(action="staff.manager_bootstrapped").count(), 1)

    def test_public_status_is_closed_when_configuration_missing_or_incomplete(self):
        OperatingState.objects.all().delete()
        with self.assertNumQueries(1):
            response = self.client.get("/api/v1/operating-status/")
        self.assertEqual(
            response.data,
            {
                "rentals_enabled": False,
                "topups_enabled": False,
                "gateway_enabled": False,
            },
        )
        version = OperatingVersion.objects.create(created_by=self.manager, commercial_enabled=True)
        OperatingState.objects.create(pk=1, active_version=version)
        self.assertFalse(self.client.get("/api/v1/operating-status/").data["rentals_enabled"])
        with transaction.atomic(), self.assertRaises(CommercialOperationsDisabled):
            lock_operating_state()

    def test_cancellation_grace_is_versioned_inherited_and_validated(self):
        self.manager_login()
        url = "/api/v1/staff/settings/"

        def publish(configuration):
            return self.client.post(url, {"configuration": configuration}, format="json")

        for invalid in (-1, 121, True, 1.5, "60", None):
            response = publish({"cancellation": {"grace_minutes": invalid}})
            self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(publish({"cancellation": {"fee": 0}}).status_code, 400)
        first = publish({"cancellation": {"grace_minutes": 120}})
        self.assertEqual(first.status_code, 201, first.data)
        inherited = publish({"pickup_address": "Headquarters"})
        self.assertEqual(inherited.data["configuration"]["cancellation"], {"grace_minutes": 120})
        disabled = publish({"cancellation": {"grace_minutes": 0}})
        self.assertEqual(disabled.data["configuration"]["cancellation"], {"grace_minutes": 0})
        self.assertEqual(
            OperatingVersion.objects.get(pk=first.data["id"]).configuration["cancellation"],
            {"grace_minutes": 120},
        )

    def test_operating_version_publication_keeps_prior_version_and_refuses_opening(self):
        self.manager_login()
        for address in ("Test HQ one", "Test HQ two"):
            response = self.client.post(
                "/api/v1/staff/settings/",
                {"configuration": {"pickup_address": address}},
                format="json",
            )
            self.assertEqual(response.status_code, 201)
        self.assertEqual(OperatingVersion.objects.count(), 2)
        self.assertEqual(
            OperatingVersion.objects.order_by("id").first().configuration["pickup_address"],
            "Test HQ one",
        )
        response = self.client.post(
            "/api/v1/staff/settings/",
            {"configuration": {}, "commercial_enabled": True},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(OperatingVersion.objects.count(), 2)
        public = self.client.get("/api/v1/operating-status/").data
        self.assertEqual(set(public), {"rentals_enabled", "topups_enabled", "gateway_enabled"})

    def test_base_jobs_are_preserved_and_sensitive_api_is_not_profiled(self):
        self.assertIn("clear-stale-pending-emails", settings.CELERY_BEAT_SCHEDULE)
        self.assertIn("flush-expired-tokens", settings.CELERY_BEAT_SCHEDULE)
        self.assertIn("resume-private-files", settings.CELERY_BEAT_SCHEDULE)
        from django.test import RequestFactory

        self.assertFalse(settings.SILKY_INTERCEPT_FUNC(RequestFactory().get("/api/v1/files/")))

    def test_inviter_cannot_self_accept_after_changing_to_the_invited_email(self):
        invitation = invite_staff(self.manager, "changed@example.test", ["finance"])
        self.manager.email = invitation.email
        self.manager.save(update_fields=["email"])
        self.manager_login()
        response = self.client.post(
            "/api/v1/staff/team/invitations/accept/",
            {"reference": invitation_reference(invitation)},
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(has_grant(self.manager, "finance"))

    def test_invitation_email_uses_account_language_and_escapes_reference(self):
        from .staff_emails import invitation_message

        invitation = invite_staff(self.manager, self.customer.email, ["operations"])
        for locale in ("ar", "en"):
            self.customer.profile.preferred_language = locale
            self.customer.profile.save(update_fields=["preferred_language"])
            subject, text, html = invitation_message(invitation, "<unsafe-reference>")
            self.assertIn("<unsafe-reference>", text)
            self.assertNotIn("<unsafe-reference>", html)
            self.assertIn("&lt;unsafe-reference&gt;", html)
            self.assertIn(f'lang="{locale}"', html)
            self.assertIn('dir="rtl"' if locale == "ar" else 'dir="ltr"', html)
            self.assertIn("دعوة" if locale == "ar" else "invitation", subject)
