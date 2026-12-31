import csv
from datetime import UTC, datetime
from io import StringIO
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.catalog.models import CatalogStatus
from apps.notifications.models import Event, Notification
from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from apps.rentals.models import Booking, Unit
from apps.rentals.test_booking import cart_quote
from apps.rentals.test_capacity import make_model
from apps.support.models import Conversation, Message, MessageReceipt
from apps.wallet.models import LedgerEntry
from apps.wallet.test_fixtures import account

from .models import AuditEvent, Profile, StaffAccess
from .operating import publish_operating_version

API = "/api/v1"


def public_page(slug="privacy", published=True):
    return {
        "slug": slug,
        "title": {"ar": "الخصوصية", "en": "Privacy"},
        "body": {"ar": "نص تجريبي", "en": "Synthetic text"},
        "published": published,
    }


class PortalTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("portal-owner")
        cls.other = customer_fixture("portal-other")
        cls.finance = account("portal-finance", "finance")
        cls.manager = account("portal-manager", "settings.manage", "reports.view")
        cls.exporter = account("portal-export", "reports.view", "finance.export")
        cls.operations = account("portal-ops", "operations")
        cls.support = account("portal-support", "support")
        cls.version = set_booking_gate(cls.manager, True)
        cls.model = make_model()
        Unit.objects.create(model=cls.model, asset_no="portal-1")
        cls.wallet = fund_wallet(cls.owner, cls.finance, 5000)
        cls.revision, _ = confirm_booking(
            cls.owner, cart_quote(cls.owner, cls.model).public_id, 1, "portal-book"
        )

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.owner)

    def report(self, **extra):
        day = timezone.now().astimezone(ZoneInfo("Asia/Gaza")).date()
        return {"start_date": str(day), "end_date": str(day), **extra}

    def test_dashboard_filters_every_count_before_aggregation_and_has_no_side_effect(self):
        for owner in (self.owner, self.other):
            event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
            Notification.objects.create(event=event, recipient=owner)
            conversation = Conversation.objects.create(owner=owner, assigned_to=self.support)
            for number, internal in enumerate((False, True)):
                Message.objects.create(
                    conversation=conversation,
                    seq=number + 1,
                    sender=self.support,
                    from_staff=True,
                    internal=internal,
                    client_key=str(number),
                    request_hash="hash",
                    body="private note" if internal else "reply",
                )
        response = self.client.get(API + "/dashboard/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual((response.data["upcoming"], response.data["active"]), (1, 0))
        self.assertEqual(response.data["unseen_support_replies"], 1)
        self.assertEqual(response.data["wallet"]["available_minor"], "3900")
        self.assertEqual(len(response.data["bookings"]), 1)
        self.assertNotIn("private note", str(response.data))
        self.assertNotIn("agreement", response.data["bookings"][0])
        self.assertFalse(MessageReceipt.objects.exists())
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(
            (response.data["timezone"], response.data["currency_exponent"]), ("Asia/Gaza", 2)
        )
        self.client.force_authenticate(self.other)
        other = self.client.get(API + "/dashboard/").data
        self.assertEqual(other["upcoming"], 0)
        self.assertEqual(other["bookings"], [])
        self.assertEqual(other["wallet"]["available_minor"], "0")

    def test_dashboard_query_count_is_bounded_as_booking_and_message_history_grows(self):
        def count():
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(API + "/dashboard/")
                self.assertEqual(response.status_code, 200)
            return len(queries)

        small = count()
        Booking.objects.bulk_create(
            Booking(customer=self.other, number=f"RN-{index:06d}") for index in range(100)
        )
        self.assertEqual(count(), small)
        self.assertLessEqual(small, 12)

    def test_role_matrix_and_live_grant_revocation_for_reports_and_export(self):
        for user in (self.owner, self.operations, self.support, self.finance):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.get(API + "/staff/reports/", self.report()).status_code, 403
            )
            self.assertEqual(
                self.client.get(API + "/staff/reports/export/", self.report()).status_code, 403
            )
        self.client.force_authenticate(self.manager)
        self.assertEqual(self.client.get(API + "/staff/reports/", self.report()).status_code, 200)
        self.assertEqual(
            self.client.get(API + "/staff/reports/export/", self.report()).status_code, 403
        )
        self.client.force_authenticate(self.exporter)
        response = self.client.get(API + "/staff/reports/export/", self.report())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        rows = list(csv.DictReader(StringIO(response.content.decode())))
        self.assertTrue(rows)
        self.assertNotIn("@", response.content.decode())
        self.assertNotIn("account", response.content.decode())
        audit = AuditEvent.objects.get(action="reports.finance_exported")
        self.assertEqual(audit.actor, self.exporter)
        self.assertEqual(audit.changes["row_count"], len(rows))
        StaffAccess.objects.filter(user=self.exporter).update(grants=["reports.view"])
        self.assertEqual(
            self.client.get(API + "/staff/reports/export/", self.report()).status_code, 403
        )
        self.assertEqual(AuditEvent.objects.filter(action="reports.finance_exported").count(), 1)

    def test_report_dates_and_local_midnight_are_precise(self):
        self.client.force_authenticate(self.manager)
        # Midnight in Gaza is22:00UTC in winter. Include the first instant only.
        Booking.objects.filter(pk=self.revision.booking_id).update(
            created_at=datetime(2026, 12, 1, 22, tzinfo=UTC)
        )
        Booking.objects.create(customer=self.other, created_at=timezone.now())
        response = self.client.get(
            API + "/staff/reports/", {"start_date": "2026-12-02", "end_date": "2026-12-02"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(sum(row["count"] for row in response.data["results"]), 1)
        self.assertEqual(response.data["timezone"], "Asia/Gaza")
        for values in (
            {"start_date": "2026-12-02", "end_date": "2026-12-01"},
            {"start_date": "9999-12-31", "end_date": "9999-12-31"},
            {"start_date": "bad", "end_date": "2026-12-01"},
            {"start_date": "2020-01-01", "end_date": "2026-12-01"},
        ):
            self.assertEqual(self.client.get(API + "/staff/reports/", values).status_code, 400)

    def test_financial_report_counts_movements_and_preserves_signed_minor_amounts(self):
        self.client.force_authenticate(self.manager)
        data = self.client.get(API + "/staff/reports/", self.report(kind="finance")).data
        rows = data["results"]
        self.assertTrue(rows)
        self.assertEqual(sum(row["count"] for row in rows), LedgerEntry.objects.count())
        self.assertTrue(any(int(row["amount_minor"]) < 0 for row in rows))
        self.assertTrue(all(row["currency"] == "USD" for row in rows))
        self.assertTrue(all(isinstance(row["amount_minor"], str) for row in rows))
        for row in rows:
            self.assertEqual(
                set(row),
                {
                    "date",
                    "metric",
                    "state",
                    "count",
                    "currency",
                    "currency_exponent",
                    "amount_minor",
                    "held_minor",
                },
            )

    def test_capabilities_return_only_current_explicit_grants(self):
        self.client.force_authenticate(self.manager)
        data = self.client.get(API + "/staff/me/").data
        self.assertIn("/staff/reports/", data["routes"])
        self.assertNotIn("/staff/topups/", data["routes"])
        StaffAccess.objects.filter(user=self.manager).update(grants=[])
        self.assertEqual(self.client.get(API + "/staff/me/").data, {"grants": [], "routes": []})

    def test_public_pages_are_bilingual_published_allowlisted_and_inherit(self):
        self.client.force_authenticate(self.manager)
        response = self.client.post(
            API + "/staff/settings/",
            {
                "configuration": {
                    "public_pages": [public_page(), public_page("draft", False)],
                    "pickup_address": "HQ",
                }
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        publish_operating_version(self.manager, {"pickup_address": "New HQ"})
        self.client.force_authenticate(None)
        response = self.client.get(API + "/content/")
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            self.client.get(API + "/content/privacy/").data["body"]["en"], "Synthetic text"
        )
        self.assertEqual(self.client.get(API + "/content/draft/").status_code, 404)
        self.assertNotIn("commercial_enabled", str(response.data))
        hq = self.client.get(API + "/headquarters/").data
        self.assertEqual(hq["hours"]["timezone"], "Asia/Gaza")
        self.assertEqual(hq["pickup_address"], "New HQ")
        self.assertNotIn("allocation_attempts", str(hq))

    def test_public_page_validation_and_staff_boundaries(self):
        for user in (self.owner, self.operations, self.finance, self.support):
            self.client.force_authenticate(user)
            self.assertEqual(
                self.client.post(
                    API + "/staff/settings/", {"configuration": {"public_pages": []}}, format="json"
                ).status_code,
                403,
            )
        self.client.force_authenticate(self.manager)
        for pages in (
            [public_page(), public_page()],
            [{**public_page(), "private": "secret"}],
            [{**public_page(), "body": {"en": "missing"}}],
            [public_page()] * 51,
        ):
            response = self.client.post(
                API + "/staff/settings/", {"configuration": {"public_pages": pages}}, format="json"
            )
            self.assertEqual(response.status_code, 400, response.data)

    def test_snapshot_is_credential_independent_and_contains_no_prices_or_availability(self):
        anonymous = self.client.get(API + "/catalog/snapshot/", HTTP_AUTHORIZATION="Bearer invalid")
        self.assertEqual(anonymous.status_code, 200, anonymous.data)
        self.assertEqual(anonymous["Cache-Control"], "public, max-age=0, must-revalidate")
        self.assertTrue(anonymous.data["offline_only"])
        row = anonymous.data["results"][0]
        self.assertEqual(set(row), {"id", "slug", "names", "description", "guide"})
        self.assertNotIn("Content-Language", anonymous)
        self.model.status = CatalogStatus.SUSPENDED
        self.model.save(update_fields=["status"])
        self.assertEqual(self.client.get(API + "/catalog/snapshot/").data["count"], 0)
        self.assertEqual(self.client.get(API + f"/guides/{self.model.slug}/").status_code, 404)

    def test_errors_follow_current_account_then_guest_then_default_language(self):
        url = API + "/staff/reports/"
        Profile.objects.filter(user=self.owner).update(preferred_language="ar")
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response["Content-Language"], "ar")
        self.assertTrue(any("\u0600" <= c <= "\u06ff" for c in str(response.data["detail"])))
        Profile.objects.filter(user=self.owner).update(preferred_language="en")
        self.owner.refresh_from_db()
        response = self.client.get(url, HTTP_ACCEPT_LANGUAGE="ar")
        self.assertEqual(response["Content-Language"], "en")
        self.assertEqual(response.data["code"], "permission_denied")
        self.client.force_authenticate(None)
        response = self.client.get(API + "/content/missing/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response["Content-Language"], "en")
        self.assertEqual(str(response.data["detail"]), "Not found.")
        self.assertEqual(self.client.get(API + "/content/missing/")["Content-Language"], "ar")

        self.owner.set_password("SyntheticStrongPass794!")
        self.owner.save(update_fields=["password"])
        self.client.force_authenticate(self.owner)
        for locale in ("ar", "en"):
            Profile.objects.filter(user=self.owner).update(preferred_language=locale)
            self.owner.refresh_from_db()
            response = self.client.post(API + "/auth/users/set-new-password/", {}, format="json")
            self.assertEqual(response.status_code, 400)
            self.assertEqual(response.data["code"], "password_already_set")
            detail = str(response.data["detail"])
            self.assertEqual(any("\u0600" <= char <= "\u06ff" for char in detail), locale == "ar")

    def test_all_private_and_live_routes_exclude_cache_and_session_switch(self):
        for path in (
            "/dashboard/",
            "/staff/me/",
            "/profile/me/",
            "/wallet/",
            "/bookings/",
            "/catalog/",
            "/headquarters/",
            "/content/",
            "/notifications/",
        ):
            response = self.client.get(API + path)
            self.assertEqual(response["Cache-Control"], "no-store", path)
            self.assertIn("Authorization", response["Vary"])
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(API + "/dashboard/").data["bookings"], [])
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(API + "/dashboard/").status_code, 401)

    def test_empty_report_and_no_configuration_are_explicit(self):
        self.client.force_authenticate(self.manager)
        response = self.client.get(
            API + "/staff/reports/", {"start_date": "2000-01-01", "end_date": "2000-01-01"}
        )
        self.assertEqual(response.data["results"], [])
        with patch("apps.accounts.reports.current_operating_version", return_value=None):
            self.assertEqual(
                self.client.get(API + "/staff/reports/", self.report()).status_code, 503
            )

    def test_booking_actions_follow_current_state_and_commercial_gate(self):
        path = API + "/dashboard/"

        def actions():
            return self.client.get(path).data["bookings"][0]["available_actions"]

        self.assertIn("amend", actions())
        set_booking_gate(self.manager, False)
        current_actions = actions()
        self.assertNotIn("amend", current_actions)
        self.assertIn("cancel", current_actions)
        self.assertIn("copy", current_actions)
        Booking.objects.filter(pk=self.revision.booking_id).update(state="handed_over")
        self.assertNotIn("extend", actions())
        set_booking_gate(self.manager, True)
        self.assertIn("extend", actions())

    def test_real_jwt_preference_overrides_guest_header_for_parameterized_errors(self):
        from rest_framework_simplejwt.tokens import AccessToken

        Profile.objects.filter(user=self.owner).update(preferred_language="ar")
        self.client.force_authenticate(None)
        self.client.credentials(
            HTTP_AUTHORIZATION="Bearer " + str(AccessToken.for_user(self.owner))
        )
        response = self.client.patch(
            API + "/profile/me/", {"phone": "x" * 1000}, format="json", HTTP_ACCEPT_LANGUAGE="en"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response["Content-Language"], "ar")
        self.assertTrue(any("\u0600" <= c <= "\u06ff" for c in str(response.data)))
        self.assertNotIn("Ensure this field", str(response.data))
        Profile.objects.filter(user=self.owner).update(preferred_language="en")
        response = self.client.patch(
            API + "/profile/me/", {"phone": "x" * 1000}, format="json", HTTP_ACCEPT_LANGUAGE="ar"
        )
        self.assertEqual(response["Content-Language"], "en")
        self.assertIn("Ensure this field", str(response.data))

    def test_language_translation_preserves_public_and_private_user_text(self):
        text = "Successfully logged out."
        Profile.objects.filter(user=self.owner).update(preferred_language="ar")
        self.model.description = {"ar": text, "en": text}
        self.model.guide = {"ar": text, "en": text}
        self.model.save(update_fields=["description", "guide"])
        response = self.client.get(API + f"/guides/{self.model.slug}/")
        self.assertEqual(response.json()["guide"], {"ar": text, "en": text})
        self.assertEqual(response.json()["description"], {"ar": text, "en": text})
        conversation = Conversation.objects.create(owner=self.owner, assigned_to=self.support)
        message = Message.objects.create(
            conversation=conversation,
            seq=1,
            sender=self.owner,
            client_key="preserve-user-text",
            request_hash="fixture",
            body=text,
        )
        response = self.client.get(API + f"/conversations/{conversation.pk}/messages/{message.pk}/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["body"], text)
        agreement = self.revision.agreement
        agreement["contact"]["name"] = text
        self.revision.save(update_fields=["agreement"])
        response = self.client.get(API + f"/bookings/{self.revision.booking_id}/")
        self.assertEqual(response.json()["agreement"]["contact"]["name"], text)
