from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from time import monotonic, sleep

from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase, override_settings
from rest_framework.exceptions import PermissionDenied

from apps.rentals.booking import BookingConflict
from apps.rentals.booking_fixtures import next_rental_day, set_booking_gate
from apps.rentals.models import Quote
from apps.rentals.quotes import create_phone_quote
from apps.rentals.test_capacity import make_model
from apps.wallet.test_fixtures import account

from .closure import close_account
from .models import User


@override_settings(ISOLATED_ACCOUNT_CLOSURE=True)
class ClosureConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = account("close-race-owner")
        self.owner.set_password("ClosureRacePass123")
        self.owner.save(update_fields=["password"])
        self.ops = account("close-race-ops", "operations")
        set_booking_gate(self.ops, False)
        self.model = make_model("close-race-model")

    def blocked_on_owner(self, action, before_commit):
        barrier = Barrier(2, timeout=10)
        pids = []

        def contender():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                return action()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                User.objects.select_for_update(no_key=True).get(pk=self.owner.pk)
                future = pool.submit(contender)
                barrier.wait()
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("The contender did not wait on the account closure lock.")
                before_commit()
            return future.result(timeout=10)

    def test_closure_wins_against_owner_cart_write(self):
        from apps.rentals.cart import lock_cart_owner

        def write():
            try:
                with transaction.atomic():
                    lock_cart_owner(self.owner)
                return "allowed"
            except PermissionDenied:
                return "closed"

        result = self.blocked_on_owner(
            write, lambda: close_account(self.owner, "ClosureRacePass123")
        )
        self.assertEqual(result, "closed")

    def test_closure_wins_against_staff_new_customer_quote(self):
        def write():
            try:
                day = next_rental_day()
                create_phone_quote(
                    self.ops,
                    self.owner.pk,
                    day,
                    day,
                    [{"model": self.model.slug, "quantity": 1}],
                    {"kind": "personal"},
                )
                return "allowed"
            except PermissionDenied:
                return "closed"

        result = self.blocked_on_owner(
            write, lambda: close_account(self.owner, "ClosureRacePass123")
        )
        self.assertEqual(result, "closed")
        self.assertFalse(Quote.objects.filter(customer=self.owner).exists())

    def test_committed_new_obligation_blocks_waiting_closure(self):
        from apps.rentals.models import Booking

        def close():
            try:
                close_account(self.owner, "ClosureRacePass123")
                return "closed"
            except BookingConflict:
                return "blocked"

        result = self.blocked_on_owner(close, lambda: Booking.objects.create(customer=self.owner))
        self.assertEqual(result, "blocked")
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.closed_at)
