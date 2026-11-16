
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.rentals.booking_fixtures import fund_wallet
from apps.rentals.models import Booking, Cart
from apps.wallet.models import TopUpCorrection, Wallet
from apps.wallet.test_fixtures import account

from .models import Profile, StaffAccess, User

PASSWORD = "StrongClosurePass123"


@override_settings(ISOLATED_ACCOUNT_CLOSURE=True, ISOLATED_REFUNDS=True)
class AccountClosureTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("close-owner")
        self.owner.set_password(PASSWORD)
        self.owner.save(update_fields=["password"])
        self.finance = account("close-finance", "finance")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def close(self):
        return self.client.delete(
            "/api/v1/auth/users/me/", {"current_password": PASSWORD}, format="json"
        )

    def test_success_without_wallet_minimizes_profile_and_revokes_old_credentials(self):
        from django.contrib.auth.tokens import default_token_generator
        from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken

        from .tokens import activation_token

        refresh = RefreshToken.for_user(self.owner)
        access = str(refresh.access_token)
        activation = activation_token.make_token(self.owner)
        reset = default_token_generator.make_token(self.owner)
        Profile.objects.filter(user=self.owner).update(
            phone="+970599000000",
            organization_name="Close company",
            preferred_language="ar",
            theme="dark",
        )
        old_email = self.owner.email
        response = self.close()
        self.assertEqual(response.status_code, 204, response.data)
        self.owner.refresh_from_db()
        self.assertIsNotNone(self.owner.closed_at)
        self.assertFalse(self.owner.is_active)
        self.assertFalse(self.owner.has_usable_password())
        self.assertTrue(BlacklistedToken.objects.filter(token__jti=refresh["jti"]).exists())
        self.assertFalse(activation_token.check_token(self.owner, activation))
        self.assertFalse(default_token_generator.check_token(self.owner, reset))
        profile = Profile.objects.get(user=self.owner)
        self.assertEqual(
            (profile.phone, profile.organization_name, profile.preferred_language, profile.theme),
            ("", "", "", "system"),
        )
        self.assertFalse(Wallet.objects.exists())
        self.client.force_authenticate(None)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        self.assertEqual(self.client.get("/api/v1/wallet/").status_code, 401)
        new = User.objects.create_user(
            username="new-independent", email=old_email, password=PASSWORD
        )
        self.assertNotEqual(new.pk, self.owner.pk)
        self.assertFalse(Wallet.objects.filter(owner=new).exists())

    def test_wrong_password_google_only_and_disabled_default_have_no_effect(self):
        self.assertEqual(
            self.client.delete(
                "/api/v1/auth/users/me/", {"current_password": "wrong"}, format="json"
            ).status_code,
            400,
        )
        with override_settings(ISOLATED_ACCOUNT_CLOSURE=False):
            self.assertEqual(self.close().status_code, 409)
        self.owner.set_unusable_password()
        self.owner.save(update_fields=["password"])
        self.assertEqual(self.close().status_code, 400)
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.closed_at)

    def test_available_hold_refundable_and_correction_block_without_waiver(self):
        wallet = fund_wallet(self.owner, self.finance, 10)
        for fields in (
            {"available_minor": 10},
            {"available_minor": 0, "held_minor": 10},
            {"available_minor": 0, "held_minor": 0, "refundable_rent_minor": 1},
        ):
            Wallet.objects.filter(pk=wallet.pk).update(**fields)
            response = self.close()
            self.assertEqual(response.status_code, 409)
            self.assertIn("wallet_balance", response.data["blockers"])
        Wallet.objects.filter(pk=wallet.pk).update(
            available_minor=0, held_minor=0, refundable_rent_minor=0
        )
        TopUpCorrection.objects.create(
            topup=wallet.topups.get(),
            actor=self.finance,
            reversed_minor=0,
            remainder_minor=10,
            reason="Outstanding correction",
        )
        response = self.close()
        self.assertIn("correction_remainder", response.data["blockers"])
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, "close-owner@example.test")

    def test_open_rental_and_staff_grants_or_manager_flag_block(self):
        booking = Booking.objects.create(customer=self.owner)
        self.assertIn("open_rental", self.close().data["blockers"])
        booking.state = "closed"
        booking.closed_at = timezone.now()
        booking.save()
        StaffAccess.objects.filter(user=self.owner).update(grants=["operations"])
        self.assertIn("staff_responsibilities", self.close().data["blockers"])
        StaffAccess.objects.filter(user=self.owner).update(grants=[])
        self.owner.is_superuser = True
        self.owner.save(update_fields=["is_superuser"])
        self.assertIn("staff_responsibilities", self.close().data["blockers"])

    def test_pending_delivery_does_not_block_and_closed_mail_tasks_send_nothing(self):
        from unittest.mock import patch
        from uuid import uuid4

        from apps.notifications.services import record_result

        from .tasks import (
            send_activation_email,
            send_email_change_notice,
            send_password_changed_email,
            send_reset_password_email,
        )

        record_result("synthetic.test", uuid4(), self.owner.pk)
        self.assertEqual(self.close().status_code, 204)
        with patch("apps.notifications.channels.get_connection") as send:
            for task in (
                send_activation_email,
                send_password_changed_email,
                send_reset_password_email,
            ):
                task(self.owner.pk)
            send_email_change_notice(self.owner.pk, "old@example.test", "new@example.test")
        send.assert_not_called()

    def test_stale_identity_and_google_cannot_reopen_closed_account(self):
        from django.core.exceptions import PermissionDenied

        from .google_auth import get_or_create_user_from_google

        stale = User.objects.get(pk=self.owner.pk)
        self.assertEqual(self.close().status_code, 204)
        stale.first_name = "Restored"
        with self.assertRaises(PermissionDenied):
            stale.save()
        self.owner.refresh_from_db()
        result = get_or_create_user_from_google({"email": self.owner.email, "email_verified": True})
        self.assertEqual(result.pk, self.owner.pk)
        self.assertFalse(result.is_active)

    def test_refund_unknown_blocks_and_finalized_history_is_retained(self):
        from apps.wallet.refund_fixtures import refund_source
        from apps.wallet.refund_processing import (
            match_refund_part,
            report_refund_part,
            start_refund_part,
        )
        from apps.wallet.refunds import preview_refund, request_refund

        source, destination = refund_source(self.owner, self.finance, 20, "closure")
        preview = preview_refund(self.owner, 20)
        refund, _ = request_refund(self.owner, "closure-request", preview["preview_id"])
        part = refund.parts.get()
        start_refund_part(self.finance, "start", part.pk)
        report_refund_part(self.finance, "unknown", part.pk, "unknown")
        self.assertIn("pending_refund", self.close().data["blockers"])
        match_refund_part(
            self.finance,
            "matched",
            part.pk,
            send_reference=part.attempt.send_reference,
            amount_minor=20,
            currency="USD",
            destination_id=destination.pk,
            outcome="complete",
            verification_reference="closure-match",
            reason="Synthetic completion verified",
        )
        self.assertEqual(self.close().status_code, 204)
        source.refresh_from_db()
        refund.refresh_from_db()
        self.assertEqual(source.available_minor, 0)
        self.assertEqual(refund.state, "complete")
        self.assertTrue(source.transfer.topup.evidence_id)

    def test_cart_and_unused_quote_contact_are_minimized(self):
        Cart.objects.create(
            owner=self.owner, start_date=timezone.localdate(), end_date=timezone.localdate()
        )
        self.assertEqual(self.close().status_code, 204)
        self.assertIsNone(Cart.objects.get(owner=self.owner).start_date)
