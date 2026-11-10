from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from threading import Event as ThreadEvent
from unittest.mock import patch

from django.core.cache import cache
from django.db import connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.test import APITestCase

from apps.accounts.models import OperatingState, PolicyVersion, Profile, StaffAccess, User
from apps.accounts.operating import lock_operating_state
from apps.catalog.models import CatalogStatus
from apps.catalog.services import publish_price, save_package, set_package_status
from apps.notifications.models import Delivery, Event, Notification
from apps.wallet.ledger import lock_booking_wallet, reconcile_wallet
from apps.wallet.models import FundAllocation, Hold, LedgerEntry, Wallet
from apps.wallet.test_fixtures import account

from .booking import confirm_booking
from .booking_fixtures import customer_fixture, fund_wallet, next_rental_day, set_booking_gate
from .cart import update_cart
from .models import Allocation, Booking, CapacityDemand, OperationIntent, Quote, RentalSlot, Unit
from .quotes import create_phone_quote, create_quote
from .test_capacity import make_model

API = "/api/v1"


def cart_quote(customer, item, agreement=None):
    day = next_rental_day()
    snapshot, *_ = update_cart(
        customer,
        "",
        0,
        set_dates=True,
        start_date=day,
        end_date=day,
        lines=[{"model": item.slug, "quantity": 1}],
    )
    return create_quote(customer, snapshot["revision"], agreement or {"kind": "personal"})


def phone_quote(staff, customer, item):
    day = next_rental_day()
    return create_phone_quote(
        staff, customer.pk, day, day, [{"model": item.slug, "quantity": 1}], {"kind": "personal"}
    )


class BookingTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("booking-owner")
        cls.other = customer_fixture("booking-other")
        cls.operations = account("booking-operations", "operations")
        cls.finance = account("booking-finance", "finance")
        cls.editor = account("booking-editor", "catalog.manage")
        cls.manager = account("booking-manager", "settings.manage")
        set_booking_gate(cls.manager, True)
        cls.item = make_model()
        Unit.objects.create(model=cls.item, asset_no="booking-camera-1")

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.owner)

    def confirm(self, quote, key="checkout-key", **changes):
        return self.client.post(
            API + "/bookings/",
            {"quote_id": str(quote.public_id), "revision": quote.revision, **changes},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_confirm_funds_oldest_first_and_keeps_the_reviewed_agreement(self):
        wallet = fund_wallet(self.owner, self.finance, 150)
        fund_wallet(self.owner, self.finance, 1200)
        quote = cart_quote(self.owner, self.item, {"kind": "organization"})
        Profile.objects.filter(user=self.owner).update(organization_name="Changed")
        result = self.confirm(quote)
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["agreement"]["organization_name"], "Studio")
        self.assertIsNone(Profile.objects.get(user=self.owner).avatar_file_id)
        self.assertEqual((result.data["rent_minor"], result.data["deposit_minor"]), ("200", "900"))
        booking_id = result.data["booking_id"]
        detail = self.client.get(f"{API}/bookings/{booking_id}/")
        self.assertEqual(detail.data, result.data)
        self.assertEqual(self.client.get(API + "/bookings/").data["count"], 1)
        self.assertEqual(
            list(wallet.sources.order_by("id").values_list("available_minor", "held_minor")),
            [(0, 0), (250, 900)],
        )
        self.assertEqual(
            list(
                FundAllocation.objects.filter(segment__isnull=False)
                .order_by("id")
                .values_list("amount_minor", flat=True)
            ),
            [150, 50, 900],
        )
        self.assertEqual(Hold.objects.get().remaining_minor, 900)
        self.assertEqual(CapacityDemand.objects.get().booking_id, Booking.objects.get().pk)
        self.assertEqual(RentalSlot.objects.count(), 1)
        self.assertFalse(Allocation.objects.exists())
        self.assertEqual(Delivery.objects.get().state, "pending")
        self.assertEqual(
            self.client.get(API + "/notifications/").data["results"][0]["resource_id"], booking_id
        )
        reconcile_wallet(wallet.pk)

    def test_phone_quote_is_owner_only_and_staff_never_confirms_it(self):
        self.client.force_authenticate(self.operations)
        day = str(next_rental_day())
        values = {
            "customer_id": self.owner.pk,
            "start_date": day,
            "end_date": day,
            "lines": [{"model": self.item.slug, "quantity": 1}],
            "agreement": {"kind": "personal"},
        }
        response = self.client.post(API + "/staff/quotes/", values, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertNotIn("agreement", response.data)
        quote = Quote.objects.get(public_id=response.data["quote_id"])
        self.assertEqual(self.confirm(quote).status_code, 404)
        self.assertEqual(self.client.get(f"{API}/quotes/{quote.public_id}/").status_code, 404)
        self.client.force_authenticate(self.finance)
        self.assertEqual(
            self.client.post(API + "/staff/quotes/", values, format="json").status_code, 403
        )
        StaffAccess.objects.filter(user=self.operations).update(grants=[])
        with self.assertRaises(PermissionDenied):
            phone_quote(self.operations, self.owner, self.item)
        self.assertFalse(CapacityDemand.objects.exists())
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(API + "/quotes/").data["results"][0]["channel"], "phone")
        self.assertEqual(self.client.get(f"{API}/quotes/{quote.public_id}/").status_code, 200)
        fund_wallet(self.owner, self.finance, 1100)
        self.assertEqual(self.confirm(quote).status_code, 201)

    def test_retry_lookup_conflict_and_private_reads(self):
        quote = cart_quote(self.owner, self.item)
        fund_wallet(self.owner, self.finance, 1100)
        first = self.confirm(quote)
        self.assertEqual(first.status_code, 201, first.data)
        set_booking_gate(self.manager, False)
        result_url = API + "/operations/checkout-key/?action=booking_confirm"
        retry = self.confirm(quote)
        self.assertEqual((retry.status_code, retry.data), (200, first.data))
        self.assertEqual(self.client.get(result_url).data, first.data)
        self.assertEqual(self.confirm(quote, revision=0).data["code"], "idempotency_conflict")
        self.assertEqual(self.client.get(API + "/operations/checkout-key/").status_code, 400)
        set_booking_gate(self.manager, True)
        self.assertEqual(self.confirm(quote, "new-key").data["code"], "quote_consumed")
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(result_url).status_code, 404)
        self.assertEqual(
            self.client.get(f"{API}/bookings/{first.data['booking_id']}/").status_code, 404
        )
        self.assertEqual(self.client.get(API + "/bookings/").data["count"], 0)
        self.assertEqual(self.client.get(API + "/notifications/").data["count"], 0)
        self.assertEqual(self.client.get(API + "/quotes/").data["count"], 0)
        self.client.force_authenticate(None)
        for path in (
            "/bookings/",
            "/quotes/",
            "/notifications/",
            "/operations/checkout-key/?action=booking_confirm",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(API + path).status_code, 401)
        self.assertEqual(self.confirm(quote).status_code, 401)
        self.assertEqual(
            (Booking.objects.count(), OperationIntent.objects.count(), Event.objects.count()),
            (1, 1, 1),
        )

    def test_account_eligibility_and_balance(self):
        quote = cart_quote(self.owner, self.item)
        result = self.confirm(quote)
        self.assertEqual(
            (result.status_code, result.data["code"], result.data["shortfall_minor"]),
            (409, "insufficient_funds", "1100"),
        )
        Profile.objects.filter(user=self.owner).update(phone="")
        self.assertEqual(self.confirm(quote).data["code"], "phone_required")
        for banned in (False, True):
            User.objects.filter(pk=self.owner.pk).update(is_active=False, is_banned=banned)
            with self.assertRaises(PermissionDenied):
                confirm_booking(self.owner, quote.public_id, quote.revision, "internal")
        self.assertFalse(OperationIntent.objects.exists())
        self.assertFalse(Booking.objects.exists())

    def test_changed_price_policy_or_expired_quote_requires_review(self):
        quote = cart_quote(self.owner, self.item)
        publish_price(self.editor, self.item.pk, 250, 900)
        changed = self.confirm(quote)
        self.assertEqual((changed.status_code, changed.data["code"]), (409, "quote_changed"))
        self.assertEqual(changed.data["preview"]["rent_minor"], "250")
        quote = phone_quote(self.operations, self.owner, self.item)
        policy = PolicyVersion.objects.create(terms={"en": "New terms", "ar": "شروط جديدة"})
        set_booking_gate(self.manager, True, policy=policy)
        self.assertEqual(self.confirm(quote).data["preview"]["policy_id"], policy.pk)
        quote = phone_quote(self.operations, self.owner, self.item)
        Quote.objects.filter(pk=quote.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.confirm(quote).data["code"], "quote_changed")
        self.assertFalse(Booking.objects.exists())

    def test_package_change_requires_new_quote_without_editing_cart(self):
        labels = {"en": "Kit", "ar": "حزمة"}
        package = save_package(
            self.editor,
            {
                "slug": "kit",
                "labels": labels,
                "components": [{"model": self.item, "quantity": 1, "essential": True}],
            },
        )
        set_package_status(self.editor, package.pk, CatalogStatus.PUBLISHED)
        day = next_rental_day()
        snapshot, *_ = update_cart(
            self.owner,
            "",
            0,
            start_date=day,
            end_date=day,
            set_dates=True,
            lines=[{"package": package.slug, "quantity": 1}],
        )
        agreement = {"kind": "personal"}
        quote = create_quote(self.owner, snapshot["revision"], agreement)
        save_package(
            self.editor,
            {
                "slug": package.slug,
                "labels": {**labels, "en": "Updated kit"},
                "components": [{"model": self.item, "quantity": 1, "essential": True}],
            },
            pk=package.pk,
        )
        self.assertEqual(self.confirm(quote).data["code"], "quote_changed")
        current = create_quote(self.owner, snapshot["revision"], agreement)
        self.assertEqual(current.agreement["items"][0]["package_version"], 2)
        fund_wallet(self.owner, self.finance, 1100)
        self.assertEqual(self.confirm(current).status_code, 201)

    def test_completing_phone_does_not_rewrite_an_earlier_review(self):
        Profile.objects.filter(user=self.owner).update(phone="")
        quote = cart_quote(self.owner, self.item)
        Profile.objects.filter(user=self.owner).update(phone="+970599000000")
        self.assertEqual(self.confirm(quote).data["code"], "quote_changed")
        quote.refresh_from_db()
        self.assertEqual(quote.agreement["contact"]["phone"], "")

    def test_closed_or_missing_gate_rejects_both_sources_and_internal_entry(self):
        cart = cart_quote(self.owner, self.item)
        set_booking_gate(self.manager, False)
        phone = phone_quote(self.operations, self.owner, self.item)
        fund_wallet(self.owner, self.finance, 3300)
        for missing in (False, True):
            if missing:
                OperatingState.objects.all().delete()
            for quote in (cart, phone):
                result = self.confirm(quote)
                self.assertEqual(
                    (result.status_code, result.data["code"]),
                    (409, "commercial_operations_disabled"),
                )
                with self.assertRaises(APIException) as denied:
                    confirm_booking(self.owner, quote.public_id, quote.revision, "internal")
                self.assertEqual(denied.exception.default_code, "commercial_operations_disabled")
        self.assertFalse(OperationIntent.objects.exists())
        self.assertFalse(CapacityDemand.objects.exists())
        self.assertFalse(LedgerEntry.objects.exclude(kind="topup").exists())
        self.assertFalse(Notification.objects.exists())

    def test_failure_after_wallet_rolls_back_every_write_and_key_can_retry(self):
        quote = cart_quote(self.owner, self.item)
        wallet = fund_wallet(self.owner, self.finance, 1100)
        with patch(
            "apps.notifications.services.Delivery.objects.create",
            side_effect=RuntimeError("injected"),
        ):
            with self.assertRaises(RuntimeError):
                confirm_booking(self.owner, quote.public_id, quote.revision, "checkout-key")
        for model in (
            Booking,
            CapacityDemand,
            RentalSlot,
            Hold,
            OperationIntent,
            Event,
            Notification,
            Delivery,
        ):
            self.assertFalse(model.objects.exists(), model.__name__)
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (1100, 0))
        reconcile_wallet(wallet.pk)
        self.assertEqual(self.confirm(quote).status_code, 201)

    def test_a3_failing_after_rent_and_before_deposit_restores_sources(self):
        quote = cart_quote(self.owner, self.item)
        wallet = fund_wallet(self.owner, self.finance, 1100)

        def fail_deposit(**kwargs):
            self.assertTrue(wallet.entries.filter(kind=LedgerEntry.Kind.RENT).exists())
            self.assertFalse(Hold.objects.exists())
            raise RuntimeError("injected before deposit")

        with patch("apps.wallet.ledger.Hold.objects.create", side_effect=fail_deposit):
            with self.assertRaisesRegex(RuntimeError, "before deposit"):
                confirm_booking(self.owner, quote.public_id, quote.revision, "checkout-key")
        self.assertFalse(LedgerEntry.objects.filter(kind=LedgerEntry.Kind.RENT).exists())
        self.assertFalse(Booking.objects.exists())
        self.assertFalse(OperationIntent.objects.exists())
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (1100, 0))
        self.assertEqual(wallet.sources.get().available_minor, 1100)
        reconcile_wallet(wallet.pk)

    def test_owner_list_detail_and_inbox_load_in_a_fixed_query_count(self):
        quote = cart_quote(self.owner, self.item)
        fund_wallet(self.owner, self.finance, 1100)
        booked = self.confirm(quote).data["booking_id"]
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get(API + "/bookings/").status_code, 200)
        with self.assertNumQueries(1):
            self.assertEqual(self.client.get(f"{API}/bookings/{booked}/").status_code, 200)
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get(API + "/notifications/").status_code, 200)

    def test_confirmation_rate_is_per_account_and_leaves_result_reads_available(self):
        quote = cart_quote(self.owner, self.item)
        for _ in range(10):
            self.assertEqual(self.confirm(quote).data["code"], "insufficient_funds")
        self.assertEqual(self.confirm(quote).status_code, 429)
        self.assertEqual(
            self.client.get(API + "/operations/checkout-key/?action=booking_confirm").status_code,
            404,
        )
        self.client.force_authenticate(self.other)
        self.assertEqual(self.confirm(quote).status_code, 404)


class ConfirmationRaceTests(TransactionTestCase):
    def setUp(self):
        self.first = customer_fixture("race-first")
        self.second = customer_fixture("race-second")
        self.manager = account("race-manager", "settings.manage")
        self.operations = account("race-operations", "operations")
        set_booking_gate(self.manager, True)
        self.item = make_model()
        Unit.objects.create(model=self.item, asset_no="race-camera-1")

    def race(self, attempts):
        start = Barrier(2, timeout=8)

        def try_confirm(actor, quote, key):
            try:
                start.wait()
                _, created = confirm_booking(actor, quote.public_id, quote.revision, key)
                return "created" if created else "recovered"
            except APIException as error:
                return error.default_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = [pool.submit(try_confirm, *attempt) for attempt in attempts]
            return {future.result(timeout=15) for future in results}

    def test_last_unit_is_committed_once(self):
        for customer in (self.first, self.second):
            fund_wallet(customer, self.manager, 1100)
        a = cart_quote(self.first, self.item)
        b = phone_quote(self.operations, self.second, self.item)
        self.assertEqual(
            self.race([(self.first, a, "a"), (self.second, b, "b")]),
            {"created", "capacity_unavailable"},
        )
        self.assertEqual(
            (Booking.objects.count(), LedgerEntry.objects.filter(kind="rent").count()), (1, 1)
        )

    def test_last_balance_is_committed_once_for_distinct_models(self):
        other_item = make_model("another-camera")
        Unit.objects.create(model=other_item, asset_no="race-camera-2")
        wallet = fund_wallet(self.first, self.manager, 1100)
        a = cart_quote(self.first, self.item)
        b = phone_quote(self.operations, self.first, other_item)
        self.assertEqual(
            self.race([(self.first, a, "a"), (self.first, b, "b")]),
            {"created", "insufficient_funds"},
        )
        self.assertEqual((Booking.objects.count(), CapacityDemand.objects.count()), (1, 1))
        reconcile_wallet(wallet.pk)

    def test_two_keys_cannot_consume_the_same_quote(self):
        fund_wallet(self.first, self.manager, 2200)
        quote = cart_quote(self.first, self.item)
        self.assertEqual(
            self.race([(self.first, quote, "a"), (self.first, quote, "b")]),
            {"created", "quote_consumed"},
        )
        self.assertEqual((Booking.objects.count(), OperationIntent.objects.count()), (1, 1))

    def test_concurrent_identical_request_recovers_the_committed_result(self):
        fund_wallet(self.first, self.manager, 2200)
        quote = cart_quote(self.first, self.item)
        self.assertEqual(
            self.race([(self.first, quote, "a"), (self.first, quote, "a")]),
            {"created", "recovered"},
        )
        self.assertEqual((Booking.objects.count(), Event.objects.count()), (1, 1))

    def test_quote_expiring_while_wallet_is_locked_requires_new_review(self):
        wallet = fund_wallet(self.first, self.manager, 1100)
        quote = cart_quote(self.first, self.item)
        waiting = ThreadEvent()

        def acquire_wallet(actor):
            waiting.set()
            return lock_booking_wallet(actor)

        def attempt():
            try:
                confirm_booking(self.first, quote.public_id, quote.revision, "expiring")
            finally:
                connections.close_all()

        with (
            patch("apps.rentals.booking.lock_booking_wallet", side_effect=acquire_wallet),
            patch("apps.rentals.booking.timezone.now", wraps=timezone.now) as clock,
            ThreadPoolExecutor() as pool,
        ):
            with transaction.atomic():
                Wallet.objects.select_for_update().get(pk=wallet.pk)
                result = pool.submit(attempt)
                self.assertTrue(waiting.wait(8))
                clock.return_value = quote.expires_at + timedelta(seconds=1)
            with self.assertRaises(APIException) as denied:
                result.result(timeout=8)
        self.assertEqual(denied.exception.default_code, "quote_changed")
        self.assertFalse(Booking.objects.exists())
        self.assertFalse(wallet.entries.exclude(kind=LedgerEntry.Kind.TOPUP).exists())

    def test_close_after_precheck_wins_before_protected_read(self):
        fund_wallet(self.first, self.manager, 1100)
        quote = phone_quote(self.operations, self.first, self.item)
        entered, closed = ThreadEvent(), ThreadEvent()

        def wait_for_close():
            entered.set()
            if not closed.wait(8):
                raise TimeoutError("The test did not close the gate.")
            return lock_operating_state()

        def attempt():
            try:
                confirm_booking(self.first, quote.public_id, quote.revision, "closing")
            finally:
                connections.close_all()

        with (
            patch("apps.rentals.booking.lock_operating_state", side_effect=wait_for_close),
            ThreadPoolExecutor() as pool,
        ):
            future = pool.submit(attempt)
            self.assertTrue(entered.wait(8))
            try:
                set_booking_gate(self.manager, False)
            finally:
                closed.set()
            with self.assertRaises(APIException) as denied:
                future.result(timeout=8)
        self.assertEqual(denied.exception.default_code, "commercial_operations_disabled")
        self.assertFalse(Booking.objects.exists())
        self.assertFalse(OperationIntent.objects.exists())
