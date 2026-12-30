from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from itertools import count
from threading import Event as ThreadEvent
from unittest.mock import patch

from django.apps import apps
from django.core.cache import cache
from django.db import connection, connections, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.test import TransactionTestCase
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APITestCase

from apps.accounts.models import StaffAccess
from apps.catalog.models import CatalogStatus, EquipmentModel
from apps.catalog.services import publish_price, save_package, set_package_status
from apps.notifications.models import Event
from apps.wallet.ledger import MAX_MINOR, LedgerBalanceError, MoneyConflict, reconcile_wallet
from apps.wallet.ledger import _write_entry as write_entry
from apps.wallet.models import LedgerEntry
from apps.wallet.test_fixtures import account

from .booking import confirm_booking
from .booking_fixtures import customer_fixture, fund_wallet, next_rental_day, set_booking_gate
from .calendar import RentalCalendar
from .changes import commit_change, company_inability, mark_no_show, preview_change
from .management.commands.publish_demo_calendar import DEMO_CALENDAR
from .models import Booking, BookingChange, CapacityDemand, OperationIntent, Unit
from .quotes import create_phone_quote
from .test_capacity import make_model


class ReviewedChangesTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("change-owner")
        cls.other = customer_fixture("change-other")
        cls.ops = account("change-operations", "operations")
        cls.finance = account("change-finance", "finance")
        cls.manager = account("change-settings", "settings.manage", "catalog.manage")
        set_booking_gate(cls.manager, True)
        cls.item = make_model()
        for ordinal in (1, 2):
            Unit.objects.create(model=cls.item, asset_no=f"change-camera-{ordinal}")

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.owner)

    def book(self, quantity=1, *, key="original", start=None, end=None):
        start = start or next_rental_day()
        quote = create_phone_quote(
            self.ops,
            self.owner.pk,
            start,
            end or start,
            [{"model": self.item.slug, "quantity": quantity}],
            {"kind": "personal"},
        )
        result, created = confirm_booking(self.owner, quote.public_id, quote.revision, key)
        self.assertTrue(created)
        self.base = f"/api/v1/bookings/{result.booking_id}/"
        self.key = str(result.lines.get().line_key)
        return result

    def preview(self, action="amend", revision=1, **changes):
        return self.client.post(
            self.base + "preview/",
            {"revision": revision, "action": action, **changes},
            format="json",
        )

    def commit(self, preview, key="change"):
        self.assertEqual(preview.status_code, 200, preview.data)
        return self.client.post(
            self.base + "changes/",
            {"preview_id": preview.data["preview_id"]},
            format="json",
            HTTP_IDEMPOTENCY_KEY=key,
        )

    def test_two_sources_are_restored_to_the_original_allocations_while_closed(self):
        wallet = fund_wallet(self.owner, self.finance, 320)
        fund_wallet(self.owner, self.finance, 2500)
        prior = self.book(2)
        preview = self.preview(quantities=[{"line_key": self.key, "quantity": 1}])
        self.assertEqual(preview.status_code, 200, preview.data)
        difference = preview.data["difference"]
        self.assertEqual(
            (difference["rent_refund_minor"], difference["deposit_release_minor"]), ("200", "900")
        )
        self.assertEqual(
            sorted(int(source["rent_refund_minor"]) for source in difference["sources"]), [80, 120]
        )
        set_booking_gate(self.manager, False)
        result = self.commit(preview)
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.commit(preview).data, result.data)
        self.assertEqual(self.commit(preview, "new-key").data["code"], "booking_revision_conflict")
        self.assertEqual(CapacityDemand.objects.get(active=True).quantity, 1)
        self.assertEqual(
            list(wallet.sources.order_by("pk").values_list("available_minor", "held_minor")),
            [(120, 0), (1600, 900)],
        )
        self.assertEqual(prior.lines.get().quantity, 2)
        self.assertEqual(Event.objects.filter(kind="booking.changed").count(), 1)
        reconcile_wallet(wallet.pk)

    def test_two_interleaved_bookings_refund_only_their_own_charges(self):
        wallet = fund_wallet(self.owner, self.finance, 1500)
        fund_wallet(self.owner, self.finance, 5000)
        for number in (3, 4):
            Unit.objects.create(model=self.item, asset_no=f"extra-camera-{number}")

        def check(available, held, refundable):
            wallet.refresh_from_db()
            self.assertEqual(
                (wallet.available_minor, wallet.held_minor, wallet.refundable_rent_minor),
                (available, held, refundable),
            )
            reconcile_wallet(wallet.pk)

        first = self.book()
        first_url = self.base
        check(5400, 900, 200)
        for number in (1, 2):
            result = self.commit(self.preview(
                revision=number, additions=[{"model": self.item.slug, "quantity": 1}]
            ), f"add-{number}")
            self.assertEqual(result.status_code, 201, result.data)
        check(3200, 2700, 600)
        self.book(key="second")
        check(2100, 3600, 800)
        # Free cancellation of one booking must not release the other booking's deposit.
        preview = self.preview("cancel")
        result = self.commit(preview, "cancel-second")
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(self.commit(preview, "cancel-second").data, result.data)
        check(3200, 2700, 600)
        self.base = first_url
        late_time = first.pickup_at - timedelta(hours=22)
        with patch("apps.rentals.changes.timezone.now", return_value=late_time):
            late = self.preview("cancel", revision=3)
            result = self.commit(late, "cancel-first")
            self.assertEqual(result.status_code, 201, result.data)
            self.assertEqual(result.data["difference"]["fee_minor"], "600")
            self.assertEqual(result.data["difference"]["wallet_credit_minor"], "2700")
            self.assertEqual(self.commit(late, "cancel-first").data, result.data)
        check(5900, 0, 0)

    def test_missing_financial_post_rolls_back_cancellation(self):
        wallet = fund_wallet(self.owner, self.finance, 1500)
        original = self.book()
        preview = preview_change(self.owner, original.booking_id, 1, "cancel", {})
        with (
            patch("apps.rentals.changes.post_booking_adjustment"),
            self.assertRaises(LedgerBalanceError),
        ):
            commit_change(self.owner, original.booking_id, preview.pk, "missing-post")
        self.assertEqual(Booking.objects.get().current_revision_id, original.pk)
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (400, 900))
        reconcile_wallet(wallet.pk)

    def test_immediate_cancellation_returns_rent_and_deposit_inside_grace(self):
        wallet = fund_wallet(self.owner, self.finance, 1500)
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        instant = calendar.instant(day, calendar.pickup_start) - timedelta(hours=22)
        with patch("django.utils.timezone.now", return_value=instant):
            original = self.book(start=day)
        self.assertEqual(original.pickup_at - instant, timedelta(hours=22))
        with patch("django.utils.timezone.now", return_value=instant + timedelta(seconds=6)):
            preview = self.preview("cancel")
            self.assertEqual(preview.data["difference"]["fee_minor"], "0")
            self.assertEqual(preview.data["difference"]["wallet_credit_minor"], "1100")
            result = self.commit(preview)
            self.assertEqual(result.status_code, 201, result.data)
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (1500, 0))
        reconcile_wallet(wallet.pk)

    def test_disabled_grace_keeps_the_late_fee_after_six_seconds(self):
        set_booking_gate(self.manager, True, grace_minutes=0)
        wallet = fund_wallet(self.owner, self.finance, 1500)
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        instant = calendar.instant(day, calendar.pickup_start) - timedelta(hours=22)
        with patch("django.utils.timezone.now", return_value=instant):
            original = self.book(start=day)
        self.assertNotIn("grace_ends_at", original.agreement["cancellation"])
        set_booking_gate(self.manager, True, grace_minutes=120)
        with patch("django.utils.timezone.now", return_value=instant + timedelta(seconds=6)):
            preview = self.preview("cancel")
            self.assertEqual(preview.data["difference"]["fee_minor"], "200")
            result = self.commit(preview)
            self.assertEqual(result.status_code, 201, result.data)
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (1300, 0))
        reconcile_wallet(wallet.pk)

    def test_free_preview_cannot_charge_if_grace_ends_before_commit(self):
        wallet = fund_wallet(self.owner, self.finance, 1500)
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        confirmed = calendar.instant(day, calendar.pickup_start) - timedelta(hours=22)
        with patch("django.utils.timezone.now", return_value=confirmed):
            original = self.book(start=day)
        rule = original.agreement["cancellation"]
        self.assertEqual(rule["grace_minutes"], 60)
        deadline = confirmed + timedelta(hours=1)
        self.assertEqual(datetime.fromisoformat(rule["grace_ends_at"]), deadline)
        with patch("django.utils.timezone.now", return_value=deadline - timedelta(seconds=1)):
            preview = self.preview("cancel")
            self.assertEqual(preview.data["difference"]["fee_minor"], "0")
            self.assertEqual(datetime.fromisoformat(preview.json()["expires_at"]), deadline)
        with patch("django.utils.timezone.now", return_value=deadline):
            conflict = self.commit(preview)
            self.assertEqual(conflict.data["code"], "change_preview_changed")
            self.assertEqual(conflict.data["difference"]["fee_minor"], "200")
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (400, 900))
        self.assertEqual(Booking.objects.get().current_revision_id, original.pk)
        reconcile_wallet(wallet.pk)

    def test_amendment_does_not_renew_grace_or_waive_removed_days(self):
        fund_wallet(self.owner, self.finance, 3000)
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        confirmed = calendar.instant(day, calendar.pickup_start) - timedelta(hours=22)
        with patch("django.utils.timezone.now", return_value=confirmed):
            original = self.book(2, start=day)
        with patch("django.utils.timezone.now", return_value=confirmed + timedelta(minutes=40)):
            change = self.preview(quantities=[{"line_key": self.key, "quantity": 1}])
            self.assertEqual(change.data["difference"]["fee_minor"], "200")
            updated = self.commit(change)
            self.assertEqual(updated.status_code, 201, updated.data)
            self.assertEqual(
                updated.data["agreement"]["cancellation"], original.agreement["cancellation"]
            )
            free = self.preview("cancel", revision=2)
            self.assertEqual(free.data["difference"]["fee_minor"], "0")
        with patch("django.utils.timezone.now", return_value=confirmed + timedelta(minutes=61)):
            late = self.preview("cancel", revision=2)
            self.assertEqual(late.data["difference"]["fee_minor"], "200")

    def test_grace_cannot_pass_pickup_start(self):
        fund_wallet(self.owner, self.finance, 1500)
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        pickup = calendar.instant(day, calendar.pickup_start)
        with patch("django.utils.timezone.now", return_value=pickup - timedelta(minutes=15)):
            original = self.book(start=day)
        rule = original.agreement["cancellation"]
        self.assertEqual(datetime.fromisoformat(rule["grace_ends_at"]), pickup)
        with patch("django.utils.timezone.now", return_value=pickup):
            self.assertEqual(self.preview("cancel").data["difference"]["fee_minor"], "200")

    def test_fee_boundary_crossed_requires_review(self):
        wallet = fund_wallet(self.owner, self.finance, 1200)
        prior = self.book()
        boundary = prior.pickup_at - timedelta(hours=24)
        with patch("apps.rentals.changes.timezone.now", return_value=boundary):
            preview = self.preview("cancel")
        self.assertEqual(preview.data["difference"]["fee_minor"], "0")
        with patch(
            "apps.rentals.changes.timezone.now", return_value=boundary + timedelta(microseconds=1)
        ):
            conflict = self.commit(preview)
            self.assertEqual(conflict.data["code"], "change_preview_changed")
            self.assertEqual(conflict.data["difference"]["fee_minor"], "200")
            self.assertEqual(Booking.objects.get().current_revision_id, prior.pk)
            accepted = self.commit(self.preview("cancel", fee_minor="0"))
        self.assertEqual(accepted.status_code, 201, accepted.data)
        self.assertEqual(accepted.data["state"], "cancelled")
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (1000, 0))
        reconcile_wallet(wallet.pk)

    def test_failed_change_preserves_booking_capacity_ledger_and_operation_key(self):
        wallet = fund_wallet(self.owner, self.finance, 1100)
        original = self.book()
        preview = self.preview(quantities=[{"line_key": self.key, "quantity": 2}])
        effects = LedgerEntry.objects.count()
        self.assertEqual(self.commit(preview).data["code"], "insufficient_funds")
        self.assertEqual(Booking.objects.get().current_revision_id, original.pk)
        self.assertEqual(CapacityDemand.objects.get().quantity, 1)
        self.assertEqual(LedgerEntry.objects.count(), effects)
        self.assertFalse(OperationIntent.objects.filter(key="change").exists())
        fund_wallet(self.owner, self.finance, 1100)
        result = self.commit(preview)
        self.assertEqual(result.status_code, 201, result.data)
        reconcile_wallet(wallet.pk)

    def test_a_failure_at_any_write_leaves_the_original_booking_whole(self):
        def tables():
            return {
                model.__name__: sorted(map(repr, model.objects.order_by().values_list()))
                for label in ("rentals", "wallet", "notifications")
                for model in apps.get_app_config(label).get_models()
            }

        fund_wallet(self.owner, self.finance, 700)
        fund_wallet(self.owner, self.finance, 9000)
        original = self.book()
        move = str(next_rental_day(8))
        for kind, requested in (
            ("cancel", {}),
            ("amend", {"start_date": move, "end_date": move, "quantities": {self.key: 2}}),
        ):
            preview = preview_change(self.owner, original.booking_id, 1, kind, requested)
            before = tables()
            for failing in count(1):
                writes = 0

                def interrupt(execute, sql, params, many, context, failing=failing):
                    nonlocal writes
                    if sql.startswith(("INSERT", "UPDATE", "DELETE")):
                        writes += 1
                        if writes == failing:
                            raise RuntimeError("Synthetic interruption")
                    return execute(sql, params, many, context)

                saved = transaction.savepoint()
                try:
                    with connection.execute_wrapper(interrupt):
                        commit_change(self.owner, original.booking_id, preview.pk, f"cut-{kind}")
                except RuntimeError:
                    self.assertEqual(tables(), before, (kind, failing))
                else:
                    break
                finally:
                    transaction.savepoint_rollback(saved)
            self.assertGreater(failing, 10)

    def test_new_return_date_respects_a_holiday_added_after_booking(self):
        fund_wallet(self.owner, self.finance, 9000)
        original = self.book()
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        holiday = calendar.next_workday(day)
        preview = self.preview(end_date=str(holiday))
        with patch.dict(DEMO_CALENDAR, holidays=[str(day), str(holiday)]):
            set_booking_gate(self.manager, True)
        refused = self.preview(end_date=str(holiday))
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertIn("end_date", refused.data)
        self.assertEqual(self.commit(preview).status_code, 400)
        # The saved booking keeps its dates, price and pickup, even on the new holiday.
        original.booking.refresh_from_db()
        self.assertEqual(original.booking.current_revision_id, original.pk)
        extra = self.preview(quantities=[{"line_key": self.key, "quantity": 2}])
        self.assertEqual(extra.status_code, 200, extra.data)
        later = self.preview(end_date=str(calendar.next_workday(holiday)))
        self.assertEqual(later.status_code, 200, later.data)

    def test_shortening_with_a_higher_quantity_frees_the_dropped_days(self):
        fund_wallet(self.owner, self.finance, 19000)
        day = next_rental_day()
        original = self.book(end=next_rental_day(8))
        old = CapacityDemand.objects.get().period
        # One unit is needed elsewhere right after the shorter rental.
        calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
        free_at = calendar.occupancy_end(day, 0)
        Unit.objects.order_by("pk").first().blocks.create(
            period=DateTimeTZRange(free_at, old.upper, "[)"),
            kind="maintenance",
            reason="Synthetic maintenance",
        )
        result = self.commit(self.preview(
            end_date=str(day), quantities=[{"line_key": self.key, "quantity": 2}]
        ))
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["rent_minor"], str(2 * 200))
        demand = CapacityDemand.objects.get(active=True)
        self.assertEqual((demand.quantity, demand.period.lower), (2, old.lower))
        self.assertEqual(demand.period.upper, free_at)
        self.assertGreater(free_at, datetime.fromisoformat(result.data["due_at"]))
        original.refresh_from_db()
        self.assertEqual(original.agreement["end_date"], str(next_rental_day(8)))

    def test_added_days_use_current_price_and_late_cancel_uses_first_saved_day(self):
        wallet = fund_wallet(self.owner, self.finance, 7000)
        original = self.book()
        publish_price(self.manager, self.item.pk, 450, 1800)
        new_end = next_rental_day(7)
        old_end = date.fromisoformat(original.agreement["end_date"])
        result = self.commit(self.preview(end_date=str(new_end)))
        self.assertEqual(result.status_code, 201, result.data)
        rates = result.data["agreement"]["items"][0]["segments"]
        self.assertEqual([row["daily_minor"] for row in rates], ["200", "450"])
        self.assertEqual(result.data["deposit_minor"], "900")
        wallet.refresh_from_db()
        self.assertEqual(wallet.refundable_rent_minor, 200 + 450 * (new_end - old_end).days)
        with patch("apps.rentals.changes.timezone.now", return_value=original.pickup_at):
            cancellation = self.commit(self.preview("cancel", revision=2), "cancel-after-change")
        self.assertEqual(cancellation.status_code, 201, cancellation.data)
        self.assertEqual(cancellation.data["difference"]["fee_minor"], "200")
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (6800, 0))
        self.assertEqual(wallet.refundable_rent_minor, 0)
        reconcile_wallet(wallet.pk)

    def test_date_move_reprices_and_requires_commercial_gate(self):
        wallet = fund_wallet(self.owner, self.finance, 1100)
        original = self.book()
        new_date = str(next_rental_day(8))
        preview = self.preview(start_date=new_date, end_date=new_date)
        self.assertEqual(preview.data["difference"]["rent_refund_minor"], "200")
        set_booking_gate(self.manager, False)
        self.assertEqual(self.commit(preview).data["code"], "commercial_operations_disabled")
        self.assertEqual(Booking.objects.get().current_revision_id, original.pk)
        set_booking_gate(self.manager, True)
        result = self.commit(preview)
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["agreement"]["start_date"], new_date)
        reconcile_wallet(wallet.pk)

    def test_company_inability_checks_current_grant_and_returns_full_amount(self):
        wallet = fund_wallet(self.owner, self.finance, 1100)
        prior = self.book()
        values = {"quantities": {self.key: 0}, "reason": "No replacement"}
        with self.assertRaises(PermissionDenied):
            company_inability(self.finance, prior.booking_id, 1, values, "company")
        set_booking_gate(self.manager, False)
        with patch("apps.rentals.changes.timezone.now", return_value=prior.pickup_at):
            result, created = company_inability(self.ops, prior.booking_id, 1, values, "company")
        self.assertTrue(created)
        self.assertEqual(result.change.difference["fee_minor"], "0")
        self.assertEqual(result.booking.state, Booking.State.CANCELLED)
        self.client.force_authenticate(self.ops)
        endpoint = "/api/v1/operations/company/?action=company_inability"
        response = self.client.get(endpoint)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("sources", response.data["difference"])
        StaffAccess.objects.filter(user=self.ops).update(grants=[])
        self.assertEqual(self.client.get(endpoint).status_code, 404)
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (1100, 0))
        reconcile_wallet(wallet.pk)

    def test_no_show_uses_local_close_and_is_idempotent_without_an_actor(self):
        wallet = fund_wallet(self.owner, self.finance, 1100)
        prior = self.book()
        cutoff = prior.booking.no_show_at
        with patch("apps.rentals.changes.timezone.now", return_value=cutoff - timedelta(seconds=1)):
            self.assertFalse(mark_no_show(prior.booking_id, 1))
        with patch("apps.rentals.changes.timezone.now", return_value=cutoff):
            self.assertTrue(mark_no_show(prior.booking_id, 1))
            self.assertFalse(mark_no_show(prior.booking_id, 1))
        self.assertEqual(Booking.objects.get().state, Booking.State.NO_SHOW)
        self.assertFalse(CapacityDemand.objects.filter(active=True).exists())
        release = LedgerEntry.objects.get(kind=LedgerEntry.Kind.RELEASE)
        self.assertIsNone(release.actor_id)
        event = Event.objects.get(kind="booking.no_show")
        self.assertEqual(event.occurrence_ref, release.operation_ref)
        wallet.refresh_from_db()
        self.assertEqual(wallet.refundable_rent_minor, 0)
        reconcile_wallet(wallet.pk)

    def test_preview_and_commit_are_owner_scoped(self):
        fund_wallet(self.owner, self.finance, 1100)
        self.book()
        preview = self.preview("cancel")
        self.client.force_authenticate(self.other)
        self.assertEqual(self.preview("cancel").status_code, 404)
        self.assertEqual(self.commit(preview).status_code, 404)

    def test_old_choices_copy_into_an_empty_cart_with_the_current_price(self):
        fund_wallet(self.owner, self.finance, 1100)
        self.book()
        publish_price(self.manager, self.item.pk, 450, 1800)
        day = str(next_rental_day(8))
        values = {"cart_revision": 0, "start_date": day, "end_date": day}
        response = self.client.post(self.base + "copy/", values, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["cart"]["preview"]["rent_minor"], "450")
        values["cart_revision"] = response.data["cart"]["revision"]
        response = self.client.post(self.base + "copy/", values, format="json")
        self.assertEqual(response.status_code, 409)

    def test_copy_uses_saved_model_identity_even_if_slug_is_reused(self):
        fund_wallet(self.owner, self.finance, 1100)
        self.book()
        EquipmentModel.objects.filter(pk=self.item.pk).update(slug="original-renamed")
        replacement = make_model("replacement")
        EquipmentModel.objects.filter(pk=replacement.pk).update(slug=self.item.slug)
        response = self.client.post(self.base + "copy/", {"cart_revision": 0}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["cart"]["lines"][0]["model"], "original-renamed")

    def test_same_day_new_commitment_is_refused_after_saved_pickup_window(self):
        fund_wallet(self.owner, self.finance, 2200)
        prior = self.book()
        cutoff = datetime.fromisoformat(prior.agreement["pickup_ends_at"])
        with patch("apps.rentals.changes.timezone.now", return_value=cutoff):
            extra = self.preview(quantities=[{"line_key": self.key, "quantity": 2}])
            self.assertEqual(extra.data["code"], "pickup_window_ended")
            self.assertEqual(self.preview("cancel").status_code, 200)

    def test_same_model_can_keep_short_occupancy_and_add_a_longer_occupancy(self):
        fund_wallet(self.owner, self.finance, 2200)
        self.book()
        short = CapacityDemand.objects.get().period
        EquipmentModel.objects.filter(pk=self.item.pk).update(handling_minutes=600)
        Unit.objects.order_by("pk").first().blocks.create(
            period=DateTimeTZRange(short.upper, short.upper + timedelta(days=14), "[)"),
            kind="maintenance",
            reason="Synthetic maintenance",
        )
        preview = self.preview(additions=[{"model": self.item.slug, "quantity": 1}])
        result = self.commit(preview)
        self.assertEqual(result.status_code, 201, result.data)
        periods = list(CapacityDemand.objects.filter(active=True).values_list("period", flat=True))
        self.assertIn(short, periods)
        self.assertGreater(max(period.upper for period in periods), short.upper)

    def test_cumulative_choices_are_checked_before_expanding_new_commitments(self):
        fund_wallet(self.owner, self.finance, 2200)
        self.book()
        with patch("apps.rentals.change_plan.MAX_CART_LINES", 1):
            response = self.preview(additions=[{"model": self.item.slug, "quantity": 1}])
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("additions", response.data)

    def test_topup_keeps_headroom_for_cancelling_an_open_booking(self):
        wallet = fund_wallet(self.owner, self.finance, 1100)
        self.book()
        wallet.refresh_from_db()
        self.assertEqual(wallet.refundable_rent_minor, 200)
        with self.assertRaises(MoneyConflict):
            fund_wallet(self.owner, self.finance, MAX_MINOR - 900)
        fund_wallet(self.owner, self.finance, MAX_MINOR - 1100)
        result = self.commit(self.preview("cancel"))
        self.assertEqual(result.status_code, 201, result.data)
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (MAX_MINOR, 0))
        self.assertEqual(wallet.refundable_rent_minor, 0)
        reconcile_wallet(wallet.pk)

    def test_preview_identifies_all_shortages_and_excludes_available_items(self):
        fund_wallet(self.owner, self.finance, 5000)
        self.book()
        speaker = make_model("speaker")
        Unit.objects.create(model=speaker, asset_no="change-speaker")
        saw = make_model("saw")
        response = self.preview(additions=[
            {"model": speaker.slug, "quantity": 2},
            {"model": saw.slug, "quantity": 1},
        ])
        self.assertEqual(response.status_code, 409, response.data)
        self.assertCountEqual(response.json()["availability_issues"], [
            {"model": "speaker", "requested_quantity": 2, "verified_quantity": 1,
             "status": "unavailable"},
            {"model": "saw", "requested_quantity": 1, "verified_quantity": 0,
             "status": "unavailable"},
        ])

    def test_missing_addition_has_no_invented_stock_count(self):
        fund_wallet(self.owner, self.finance, 5000)
        self.book()
        response = self.preview(additions=[{"model": "missing", "quantity": 2}])
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["availability_issues"], [
            {"model": "missing", "requested_quantity": 2, "verified_quantity": None,
             "status": "unavailable"},
        ])

    def test_capacity_change_after_preview_leaves_original_active(self):
        fund_wallet(self.owner, self.finance, 5000)
        prior = self.book()
        preview = self.preview(quantities=[{"line_key": self.key, "quantity": 2}])
        Unit.objects.order_by("pk").last().blocks.create(
            period=CapacityDemand.objects.get().period,
            kind="maintenance",
            reason="Synthetic maintenance",
        )
        response = self.commit(preview)
        self.assertEqual(response.data["code"], "capacity_unavailable")
        self.assertEqual(response.json()["availability_issues"], [
            {"model": self.item.slug, "requested_quantity": 2, "verified_quantity": 1,
             "status": "unavailable"},
        ])
        self.assertEqual(Booking.objects.get().current_revision_id, prior.pk)
        self.assertEqual(CapacityDemand.objects.get(active=True).quantity, 1)

    def test_refund_and_revision_roll_back_if_deposit_release_fails(self):
        wallet = fund_wallet(self.owner, self.finance, 1100)
        original = self.book()
        preview = preview_change(self.owner, original.booking_id, 1, "cancel", {})

        def fail_release(wallet, actor, kind, *args, **kwargs):
            if kind == LedgerEntry.Kind.RELEASE:
                raise RuntimeError("Synthetic failure after posting the rent return")
            return write_entry(wallet, actor, kind, *args, **kwargs)

        with (
            patch("apps.wallet.booking_adjustments._write_entry", side_effect=fail_release),
            self.assertRaisesRegex(RuntimeError, "after posting the rent return"),
        ):
            commit_change(self.owner, original.booking_id, preview.pk, "refund-failure")
        self.assertEqual(Booking.objects.get().current_revision_id, original.pk)
        self.assertTrue(CapacityDemand.objects.get().active)
        self.assertFalse(LedgerEntry.objects.filter(kind=LedgerEntry.Kind.RENT_REFUND).exists())
        self.assertFalse(Event.objects.filter(kind="booking.cancelled").exists())
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (0, 900))
        self.assertEqual(wallet.refundable_rent_minor, 200)
        reconcile_wallet(wallet.pk)
        _, created = commit_change(self.owner, original.booking_id, preview.pk, "refund-failure")
        self.assertTrue(created)

    def test_loss_of_the_essential_package_component_returns_the_whole_booking(self):
        package = save_package(
            self.manager,
            {
                "slug": "essential-kit",
                "labels": {"en": "Kit", "ar": "حزمة"},
                "components": [{"model": self.item, "quantity": 1, "essential": True}],
            },
        )
        set_package_status(self.manager, package.pk, CatalogStatus.PUBLISHED)
        day = next_rental_day()
        quote = create_phone_quote(
            self.ops,
            self.owner.pk,
            day,
            day,
            [{"model": self.item.slug, "quantity": 1}, {"package": package.slug, "quantity": 1}],
            {"kind": "personal"},
        )
        wallet = fund_wallet(self.owner, self.finance, 2200)
        original, _ = confirm_booking(self.owner, quote.public_id, quote.revision, "essential")
        copied = self.client.post(
            f"/api/v1/bookings/{original.booking_id}/copy/", {"cart_revision": 0}, format="json"
        )
        self.assertEqual(copied.status_code, 200, copied.data)
        self.assertFalse(copied.data["copied_as_models"])
        self.assertEqual(
            [line["package"] for line in copied.data["cart"]["lines"] if line["package"]],
            [package.slug],
        )
        line = original.lines.get(essential=True)
        result, created = company_inability(
            self.ops,
            original.booking_id,
            1,
            {
                "quantities": {str(line.line_key): 0},
                "reason": "Essential item unavailable",
            },
            "inability",
        )
        self.assertTrue(created)
        self.assertEqual(result.booking.state, "cancelled")
        self.assertFalse(CapacityDemand.objects.filter(active=True).exists())
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (2200, 0))
        reconcile_wallet(wallet.pk)


class BookingTransitionRaceTests(TransactionTestCase):
    def setUp(self):
        self.owner = customer_fixture("race-change-owner")
        ops = account("race-change-operations", "operations")
        finance = account("race-change-finance", "finance")
        manager = account("race-change-manager", "settings.manage")
        set_booking_gate(manager, True)
        item = make_model()
        Unit.objects.create(model=item, asset_no="race-change-unit")
        day = next_rental_day()
        quote = create_phone_quote(
            ops,
            self.owner.pk,
            day,
            day,
            [{"model": item.slug, "quantity": 1}],
            {"kind": "personal"},
        )
        fund_wallet(self.owner, finance, 1100)
        self.prior, _ = confirm_booking(self.owner, quote.public_id, quote.revision, "booking")

    def _worker(self, connected, pid):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                pid.append(cursor.fetchone()[0])
            connected.set()
            return mark_no_show(self.prior.booking_id, 1)
        finally:
            connections.close_all()

    def _race(self, winner):
        from time import monotonic, sleep

        connected = ThreadEvent()
        pid = []
        with (
            patch("apps.rentals.changes.timezone.now", return_value=self.prior.booking.no_show_at),
            ThreadPoolExecutor(max_workers=1) as pool,
        ):
            with transaction.atomic():
                booking = Booking.objects.select_for_update().get(pk=self.prior.booking_id)
                pending = pool.submit(self._worker, connected, pid)
                self.assertTrue(connected.wait(timeout=5))
                deadline = monotonic() + 5
                with connection.cursor() as cursor:
                    while monotonic() < deadline:
                        cursor.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", pid)
                        if cursor.fetchone()[0]:
                            break
                        sleep(0.01)
                    else:
                        self.fail("The no-show worker never waited for the booking lock.")
                winner(booking)
            self.assertFalse(pending.result(timeout=5))

    def test_cancellation_winning_the_lock_produces_one_financial_effect(self):
        def cancel(booking):
            preview = preview_change(self.owner, booking.pk, 1, BookingChange.Kind.CANCEL, {})
            commit_change(self.owner, booking.pk, preview.pk, "cancel-race")

        self._race(cancel)
        self.assertEqual(Booking.objects.get().state, Booking.State.CANCELLED)
        self.assertEqual(LedgerEntry.objects.filter(kind=LedgerEntry.Kind.RELEASE).count(), 1)
        self.assertEqual(Event.objects.filter(kind="booking.no_show").count(), 0)

    def test_simulated_handover_winning_the_lock_prevents_no_show(self):
        def handover(booking):
            booking.state = Booking.State.HANDED_OVER
            booking.save(update_fields=["state"])

        self._race(handover)
        self.assertTrue(CapacityDemand.objects.get().active)
        self.assertFalse(LedgerEntry.objects.filter(kind=LedgerEntry.Kind.RELEASE).exists())
