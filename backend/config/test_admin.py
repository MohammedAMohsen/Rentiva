from django.apps import apps
from django.contrib import admin
from django.contrib.auth.models import Permission
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone, translation
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

from apps.accounts.models import (
    Profile,
    StaffAccess,
    StaffPasskey,
    StaffPasskeyPermit,
    StaffPortalSession,
    User,
)
from apps.catalog.models import EquipmentModel
from apps.files.models import FileObject
from apps.notifications.models import Delivery
from apps.rentals.models import Booking, Unit
from apps.support.models import Conversation
from apps.wallet.models import SettlementCase, Wallet
from config.languages import AdminLanguageMiddleware

DOMAIN_APPS = (
    "accounts", "assistant", "catalog", "files", "notifications", "rentals", "support", "wallet",
)


def admin_url(model, view="changelist", obj=None):
    return reverse(
        f"admin:{model._meta.app_label}_{model._meta.model_name}_{view}",
        args=[obj.pk] if obj is not None else [],
    )


class AdminLanguageTests(SimpleTestCase):
    @override_settings(ADMIN_URL="control/")
    def test_only_the_custom_admin_prefix_uses_english(self):
        factory = RequestFactory()
        middleware = AdminLanguageMiddleware(
            lambda request: HttpResponse(translation.get_language())
        )
        with translation.override("ar"):
            response = middleware(factory.get("/control/accounts/user/"))
            self.assertEqual(response.content, b"en")
            self.assertEqual(response["Content-Language"], "en")
            self.assertEqual(middleware(factory.get("/control-room/")).content, b"ar")
            self.assertEqual(middleware(factory.get("/api/v1/profile/me/")).content, b"ar")
            self.assertEqual(translation.get_language(), "ar")


class AdminInspectionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser(
            email="owner@example.invalid", username="auditowner", password=None,
        )
        cls.customer = User.objects.create_user(
            email="customer@example.invalid", username="auditcustomer", password=None,
        )
        cls.clerk = User.objects.create_user(
            email="clerk@example.invalid", username="auditclerk", password=None, is_staff=True,
        )
        cls.clerk.user_permissions.add(Permission.objects.get(codename="view_equipmentmodel"))
        StaffAccess.objects.filter(user=cls.clerk).update(grants=["catalog.manage"])

    def test_owner_can_open_every_domain_model_without_operating_grants(self):
        self.client.force_login(self.owner)
        with translation.override("ar"):
            index = self.client.get(reverse("admin:index"), headers={"Accept-Language": "ar"})
        self.assertContains(index, '<html lang="en" dir="ltr">')
        self.assertEqual(index["Content-Language"], "en")
        self.assertFalse(self.owner.staffaccess.grants)
        for app_label in DOMAIN_APPS:
            for model in apps.get_app_config(app_label).get_models():
                with self.subTest(model=model._meta.label):
                    self.assertTrue(admin.site.is_registered(model))
                    self.assertEqual(self.client.get(admin_url(model)).status_code, 200)

    def test_clerk_keeps_catalog_access_and_cannot_open_owner_records(self):
        self.client.force_login(self.clerk)
        visible_models = {model["object_name"] for app in self.client.get(reverse("admin:index"))
                          .context["app_list"] for model in app["models"]}
        self.assertIn("EquipmentModel", visible_models)
        self.assertNotIn("Wallet", visible_models)
        self.assertEqual(self.client.get(admin_url(EquipmentModel)).status_code, 200)
        for model in (Booking, Conversation, Delivery, FileObject, SettlementCase, User, Wallet):
            with self.subTest(model=model._meta.label):
                self.assertEqual(self.client.get(admin_url(model)).status_code, 403)

    def test_existing_operations_finance_and_notification_grants_keep_their_reads(self):
        self.client.force_login(self.clerk)
        for grant, existing, newly_registered in (
            ("operations", Unit, Booking),
            ("finance", SettlementCase, Wallet),
            ("notifications.review", Delivery, Conversation),
        ):
            with self.subTest(grant=grant):
                StaffAccess.objects.filter(user=self.clerk).update(grants=[grant])
                self.assertEqual(self.client.get(admin_url(existing)).status_code, 200)
                self.assertEqual(self.client.get(admin_url(newly_registered)).status_code, 403)

    def test_read_only_records_allow_details_and_refuse_writes(self):
        self.client.force_login(self.owner)
        wallet = Wallet.objects.create(owner=self.customer, currency="USD", exponent=2)
        booking = Booking.objects.create(customer=self.customer)
        for obj, data in ((wallet, {"available_minor": 500}), (booking, {"state": "cancelled"})):
            with self.subTest(model=obj._meta.label):
                change = admin_url(type(obj), "change", obj)
                delete = admin_url(type(obj), "delete", obj)
                self.assertContains(self.client.get(change), "Read-only here")
                self.assertEqual(self.client.post(change, data).status_code, 403)
                self.assertEqual(self.client.post(delete, {"post": "yes"}).status_code, 403)
                self.assertEqual(self.client.get(admin_url(type(obj), "add")).status_code, 403)
        wallet.refresh_from_db()
        booking.refresh_from_db()
        self.assertEqual(wallet.available_minor, 0)
        self.assertEqual(booking.state, Booking.State.CONFIRMED)

    def test_owner_sees_file_and_session_metadata_without_storage_keys_or_token_values(self):
        self.client.force_login(self.owner)
        file = FileObject.objects.create(
            owner=self.customer, storage_key="private/storage-fixture",
            source_key="private/source-fixture", checksum="sample-hidden-checksum",
            expires_at=timezone.now(),
        )
        token = OutstandingToken.objects.create(
            user=self.customer, jti="sample-session-id", token="sample-hidden-token-value",
            expires_at=timezone.now(),
        )
        file_page = self.client.get(admin_url(FileObject, "change", file))
        self.assertContains(file_page, str(file.public_id))
        for hidden in (file.storage_key, file.source_key, file.checksum):
            self.assertNotContains(file_page, hidden)
        token_page = self.client.get(admin_url(OutstandingToken, "change", token))
        self.assertContains(token_page, token.jti)
        self.assertNotContains(token_page, token.token)

    def test_owner_sees_staff_passkey_metadata_without_credential_or_verification_values(self):
        self.client.force_login(self.owner)
        key = StaffPasskey.objects.create(
            user=self.clerk,
            credential_id=b"private-credential-id",
            public_key=b"stored-public-key",
        )
        permit = StaffPasskeyPermit.objects.create(
            user=self.clerk, issued_by=self.owner, digest="private-enrollment-digest",
            expires_at=timezone.now(),
        )
        session = StaffPortalSession.objects.create(
            user=self.clerk, expires_at=timezone.now(),
            challenge={"challenge": "private-challenge"}, action={"proof": "private-action-proof"},
        )
        records = (
            (key, ("private-credential-id", "stored-public-key")),
            (permit, ("private-enrollment-digest",)),
            (session, ("private-challenge", "private-action-proof")),
        )
        for record, excluded in records:
            with self.subTest(model=type(record).__name__):
                url = admin_url(type(record), "change", record)
                response = self.client.get(url)
                self.assertContains(response, "Read-only here")
                for value in excluded:
                    self.assertNotContains(response, value)
                self.assertEqual(self.client.post(url, {}).status_code, 403)

    def test_closed_account_preserves_details_without_edit_or_delete(self):
        self.client.force_login(self.owner)
        User.objects.filter(pk=self.customer.pk).update(closed_at=timezone.now(), is_active=False)
        profile = Profile.objects.get(user=self.customer)
        for obj in (self.customer, profile):
            with self.subTest(model=obj._meta.label):
                change = admin_url(type(obj), "change", obj)
                delete = admin_url(type(obj), "delete", obj)
                self.assertEqual(self.client.get(change).status_code, 200)
                self.assertEqual(self.client.post(change, {}).status_code, 403)
                self.assertEqual(self.client.post(delete, {}).status_code, 403)
