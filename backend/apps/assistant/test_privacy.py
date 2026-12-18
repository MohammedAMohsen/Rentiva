from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory, TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from .accounting import AssistantError, begin_turn, finish_turn, reserve_round
from .identity import (
    apply_guest_cookie,
    clear_guest_cookie,
    resolve_guest_principal,
    resolve_principal,
)
from .models import AccountingLock, AssistantSession, AssistantTurn, DailyBudget, QuotaBucket
from .retention import clear_account, clear_guest, end_session, expire_and_purge
from .test_accounting import FIXTURE_ACCOUNTING, account_principal, guest_principal


@override_settings(
    ISOLATED_ASSISTANT=True, ASSISTANT_ACCOUNTING=FIXTURE_ACCOUNTING, ASSISTANT_TRUSTED_PROXIES=()
)
class PrivacyTests(TestCase):
    def setUp(self):
        AccountingLock.objects.get_or_create(pk=1)
        self.principal = account_principal("assistant-private")

    def request(self, **meta):
        request = RequestFactory().get("/api/v1/assistant/suggestions/", **meta)
        request.user = AnonymousUser()
        return request

    def test_signed_guest_cookie_is_isolated_from_cart_and_tampering_rotates_identity(self):
        request = self.request(REMOTE_ADDR="192.0.2.1")
        first = resolve_principal(request)
        cookie_name = settings.ASSISTANT_GUEST_COOKIE_NAME
        request.COOKIES[cookie_name] = first.cookie_value
        request.COOKIES["rentiva_guest_cart"] = "different-cart"
        self.assertEqual(resolve_principal(request).key, first.key)
        request.COOKIES[cookie_name] += "tamper"
        self.assertNotEqual(resolve_principal(request).key, first.key)
        response = Response()
        apply_guest_cookie(response, first)
        cookie = response.cookies[cookie_name]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertEqual(cookie["path"], "/api/v1/")
        self.assertEqual(int(cookie["max-age"]), 169200)

    def test_named_guest_cookie_ignores_and_preserves_other_storefront_cookie(self):
        request = self.request(REMOTE_ADDR="192.0.2.1")
        first = resolve_principal(request)
        request.COOKIES[settings.ASSISTANT_GUEST_COOKIE_NAME] = first.cookie_value
        preview_cookie = "test_other_storefront_assistant"
        with override_settings(ASSISTANT_GUEST_COOKIE_NAME=preview_cookie):
            self.assertIsNone(resolve_guest_principal(request))
            response = Response()
            apply_guest_cookie(response, first)
            self.assertEqual(list(response.cookies), [preview_cookie])
            request.COOKIES[preview_cookie] = response.cookies[preview_cookie].value
            self.assertEqual(resolve_guest_principal(request).key, first.key)
            clear_guest_cookie(response)
            self.assertEqual(list(response.cookies), [preview_cookie])
            self.assertEqual(response.cookies[preview_cookie]["max-age"], 0)

    def test_spoofed_forwarded_headers_are_ignored_and_ip_never_stored(self):
        request = self.request(
            REMOTE_ADDR="192.0.2.1",
            HTTP_X_FORWARDED_FOR="198.51.100.2",
            HTTP_X_REAL_IP="198.51.100.3",
        )
        first = resolve_principal(request)
        second = resolve_principal(self.request(REMOTE_ADDR="192.0.2.1"))
        self.assertEqual(first.ip_key, second.ip_key)
        self.assertNotIn("192.0.2.1", first.ip_key)
        with override_settings(ASSISTANT_TRUSTED_PROXIES=("192.0.2.1",)):
            proxied = resolve_principal(request)
            self.assertNotEqual(first.ip_key, proxied.ip_key)
            request.META["HTTP_X_REAL_IP"] = "198.51.100.3,198.51.100.4"
            with self.assertRaises(PermissionDenied):
                resolve_principal(request)

    def test_ip_digest_changes_each_day_and_guest_resolution_does_not_issue_identity(self):
        request = self.request(REMOTE_ADDR="192.0.2.1")
        self.assertIsNone(resolve_guest_principal(request))
        first = resolve_principal(request)
        request.COOKIES[settings.ASSISTANT_GUEST_COOKIE_NAME] = first.cookie_value
        tomorrow = timezone.now() + timedelta(days=1)
        with patch("apps.assistant.identity.timezone.now", return_value=tomorrow):
            second = resolve_principal(request)
        self.assertEqual(first.key, second.key)
        self.assertNotEqual(first.ip_key, second.ip_key)

    def test_session_uuid_alone_does_not_grant_account_or_guest_ownership(self):
        session, turn = begin_turn(self.principal, context={"task": "synthetic camera"})
        finish_turn(turn.pk, "fallback")
        other = account_principal("assistant-private-other")
        for principal in (other, guest_principal()):
            with self.assertRaises(AssistantError):
                begin_turn(principal, session.pk)
            self.assertFalse(end_session(principal, session.pk))
        session.refresh_from_db()
        self.assertEqual(session.context, {"task": "synthetic camera"})

    def test_guest_and_account_context_are_never_merged(self):
        guest, guest_turn = begin_turn(guest_principal(), context={"task": "guest synthetic"})
        finish_turn(guest_turn.pk, "fallback")
        account, _ = begin_turn(self.principal, context={"task": "account synthetic"})
        self.assertEqual(account.context, {"task": "account synthetic"})
        self.assertNotEqual(guest.pk, account.pk)

    def test_raw_transcript_response_and_private_fields_are_not_accepted_for_retention(self):
        for key in ("transcript", "raw_response", "email", "wallet", "owner_id"):
            with self.assertRaises(ValidationError):
                begin_turn(self.principal, context={key: "synthetic forbidden"})
        self.assertFalse(AssistantSession.objects.exists())
        _, turn = begin_turn(self.principal, context={"task": "synthetic"})
        with self.assertRaises(ValidationError):
            finish_turn(turn.pk, "suggested", [{"model": "camera", "quantity": 1, "raw": "text"}])

    def test_explicit_end_clears_context_and_blocks_late_response_but_keeps_quota(self):
        session, turn = begin_turn(self.principal, context={"task": "synthetic"})
        self.assertTrue(end_session(self.principal, session.pk))
        self.assertFalse(finish_turn(turn.pk, "suggested", [{"model": "camera", "quantity": 1}]))
        session.refresh_from_db()
        self.assertEqual((session.context, session.selection), ({}, []))
        self.assertTrue(QuotaBucket.objects.filter(key=self.principal.key).exists())

    def test_account_logout_and_guest_cleanup_clear_context_immediately(self):
        session, turn = begin_turn(self.principal, context={"task": "account synthetic"})
        from apps.accounts.models import User

        clear_account(User.objects.get(pk=self.principal.owner_id))
        self.assertFalse(finish_turn(turn.pk, "fallback"))
        session.refresh_from_db()
        self.assertEqual(session.context, {})

    def test_guest_logout_tombstone_rejects_late_request_using_old_cookie(self):
        principal = guest_principal()
        begin_turn(principal, context={"task": "synthetic"})
        clear_guest(principal)
        with self.assertRaises(AssistantError) as caught:
            begin_turn(principal, context={"task": "late synthetic request"})
        self.assertEqual(str(caught.exception.detail["code"]), "assistant_session_expired")
        self.assertFalse(
            AssistantSession.objects.filter(context={"task": "late synthetic request"}).exists()
        )
        principal = guest_principal("second-guest")
        session, turn = begin_turn(principal, context={"task": "guest synthetic"})
        clear_guest(principal)
        self.assertFalse(finish_turn(turn.pk, "fallback"))
        session.refresh_from_db()
        self.assertEqual(session.context, {})

    def test_closure_unlinks_telemetry_and_reservations_keep_aggregate_charge(self):
        session, turn = begin_turn(self.principal, context={"task": "synthetic"})
        reservation = reserve_round(turn.pk)
        from apps.accounts.models import User

        clear_account(User.objects.get(pk=self.principal.owner_id), unlink=True)
        turn.refresh_from_db()
        reservation.refresh_from_db()
        self.assertIsNone(turn.owner_id)
        self.assertIsNone(turn.session_id)
        self.assertFalse(AssistantSession.objects.filter(pk=session.pk).exists())
        self.assertFalse(QuotaBucket.objects.filter(key=self.principal.key).exists())
        self.assertEqual(DailyBudget.objects.get().units, 14000)
        self.assertEqual(reservation.state, "reserved")
        self.assertFalse(finish_turn(turn.pk, "fallback"))

    def test_closure_removes_quota_and_owner_link_even_after_session_purge(self):
        session, turn = begin_turn(self.principal, context={"task": "synthetic"})
        session.delete()
        from apps.accounts.models import User

        clear_account(User.objects.get(pk=self.principal.owner_id), unlink=True)
        turn.refresh_from_db()
        self.assertIsNone(turn.owner_id)
        self.assertFalse(QuotaBucket.objects.filter(key=self.principal.key).exists())

    def test_idle_and_absolute_expiry_deny_access_then_purge_context(self):
        for field, age in (
            ("last_active_at", timedelta(minutes=30)),
            ("created_at", timedelta(hours=2)),
        ):
            session, turn = begin_turn(self.principal, context={"task": "synthetic"})
            finish_turn(turn.pk, "fallback")
            AssistantSession.objects.filter(pk=session.pk).update(**{field: timezone.now() - age})
            with self.assertRaises(AssistantError):
                begin_turn(self.principal, session.pk)
            result = expire_and_purge()
            self.assertEqual(result["contexts"], 1)
            session.refresh_from_db()
            self.assertEqual(session.context, {})
            self.assertIsNotNone(session.ended_at)

    def test_purge_removes_guest_keys_within_48_hours_and_telemetry_after_30_days(self):
        principal = guest_principal()
        session, turn = begin_turn(principal, context={"task": "synthetic"})
        reserve_round(turn.pk)
        now = timezone.now()
        AssistantSession.objects.filter(pk=session.pk).update(created_at=now - timedelta(hours=48))
        AssistantTurn.objects.filter(pk=turn.pk).update(created_at=now - timedelta(days=30))
        QuotaBucket.objects.filter(key__in=[principal.key, principal.ip_key]).update(expires_at=now)
        expire_and_purge()
        self.assertFalse(AssistantSession.objects.filter(pk=session.pk).exists())
        self.assertFalse(AssistantTurn.objects.filter(pk=turn.pk).exists())
        self.assertFalse(
            QuotaBucket.objects.filter(key__in=[principal.key, principal.ip_key]).exists()
        )
        self.assertEqual(DailyBudget.objects.get().units, 14000)
