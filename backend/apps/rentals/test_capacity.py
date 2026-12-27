from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from queue import Queue
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, connection, connections, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.test import TestCase, TransactionTestCase

from apps.accounts.models import User
from apps.catalog.models import Brand, Category, EquipmentModel, Sector

from .availability import check_availability
from .models import Allocation, Booking, CapacityDemand, RentalSlot, Unit, UnitBlock

START = datetime(2026, 11, 9, 7, tzinfo=UTC)


def period(start, end):
    return DateTimeTZRange(START + timedelta(hours=start), START + timedelta(hours=end), "[)")


def make_model(slug="camera"):
    labels = {"en": "Studio", "ar": "استوديو"}
    sector, _ = Sector.objects.get_or_create(
        slug="studio", defaults={"published": True, "labels": labels}
    )
    category, _ = Category.objects.get_or_create(
        sector=sector, slug="camera", defaults={"labels": labels}
    )
    brand, _ = Brand.objects.get_or_create(slug="studio", defaults={"labels": labels})
    model = EquipmentModel.objects.create(
        category=category,
        brand=brand,
        slug=slug,
        sku=slug.upper(),
        sku_key=slug,
        names={"en": slug, "ar": "كاميرا"},
        status="published",
    )
    model.prices.create(version=1, daily_minor=200, deposit_minor=900)
    return model


def make_demand(model, window, quantity=1):
    customer, _ = User.objects.get_or_create(
        username="capacity-fixture", defaults={"email": "capacity-fixture@example.test"}
    )
    return CapacityDemand.objects.create(
        model=model, booking=Booking.objects.create(customer=customer),
        line_key=uuid4(), quantity=quantity, period=window,
    )


def allocate(demand, unit, *, ordinal=1, active=True):
    slot = RentalSlot.objects.create(
        booking_id=demand.booking_id, line_key=demand.line_key, ordinal=ordinal
    )
    return Allocation.objects.create(
        demand=demand, slot=slot, unit=unit, period=demand.period, active=active
    )


class CapacityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.item = make_model()
        cls.a = Unit.objects.create(model=cls.item, asset_no="A")
        cls.b = Unit.objects.create(model=cls.item, asset_no="B")

    def status(self, window, quantity=1, attempts=10000):
        return check_availability(
            {self.item.pk: (window, quantity)}, attempts=attempts, milliseconds=250
        )[self.item.pk].status

    def test_alternating_blocks_never_make_a_continuous_unit(self):
        UnitBlock.objects.create(unit=self.a, kind="maintenance", period=period(0, 24))
        UnitBlock.objects.create(unit=self.b, kind="maintenance", period=period(24, 48))
        self.assertEqual(self.status(period(0, 48)), "unavailable")
        self.assertEqual(self.status(period(24, 48)), "available")

    def test_a2_fixing_a_prevents_the_connected_demand_b_preserves_it(self):
        first = make_demand(self.item, period(0, 48))
        UnitBlock.objects.create(unit=self.b, kind="maintenance", period=period(49, 80))
        self.assertEqual(self.status(period(25, 72)), "available")
        incorrect = allocate(first, self.a)
        self.assertEqual(self.status(period(25, 72)), "unavailable")
        Allocation.objects.filter(pk=incorrect.pk).update(active=False)
        allocate(first, self.b, ordinal=2)
        self.assertEqual(self.status(period(25, 72)), "available")

    def test_connected_demand_without_direct_overlap_constrains_new_request(self):
        make_demand(self.item, period(10, 30))
        second = make_demand(self.item, period(25, 48))
        allocate(second, self.a)
        UnitBlock.objects.create(unit=self.a, kind="maintenance", period=period(0, 5))
        self.assertEqual(self.status(period(0, 15)), "unavailable")

    def test_overdue_unit_does_not_rejoin_future_capacity_without_a_return(self):
        with connection.cursor() as cursor:
            cursor.execute("SELECT statement_timestamp()")
            now = cursor.fetchone()[0]
        past = DateTimeTZRange(now - timedelta(days=2), now - timedelta(hours=1), "[)")
        future = DateTimeTZRange(now + timedelta(days=1), now + timedelta(days=2), "[)")
        rental = allocate(make_demand(self.item, past), self.a)
        rental.handed_over_at = past.lower
        rental.due_at = now - timedelta(hours=2)
        rental.save(update_fields=["handed_over_at", "due_at"])
        result = check_availability(
            {self.item.pk: (future, 2)}, attempts=10000, milliseconds=250
        )[self.item.pk]
        self.assertEqual((result.status, result.verified_quantity), ("unavailable", 1))

    def test_attempt_limit_and_statement_timeout_fail_closed(self):
        self.assertEqual(
            self.status(period(0, 24), quantity=2, attempts=1), "verification_unavailable"
        )
        with self.assertNumQueries(0):
            self.assertEqual(check_availability({}, attempts=1, milliseconds=1), {})
        result = check_availability(
            {self.item.pk: (period(0, 24), 1)}, attempts=10000, milliseconds=1
        )
        self.assertEqual(result[self.item.pk].status, "verification_unavailable")
        self.assertEqual(self.status(period(0, 24)), "available")

    def test_database_timeout_does_not_abort_the_callers_transaction(self):
        def blocked_read(requested, budget, cursor, exclude_booking):
            cursor.execute("SELECT set_config('statement_timeout', '1', true)")
            cursor.execute("SELECT pg_sleep(0.1)")

        with patch("apps.rentals.availability.inventory_rows", side_effect=blocked_read):
            self.assertEqual(self.status(period(0, 24)), "verification_unavailable")
        self.assertEqual(self.status(period(0, 24)), "available")

    def test_non_overlapping_demands_reuse_units_at_the_boundary(self):
        make_demand(self.item, period(0, 24))
        make_demand(self.item, period(24, 48))
        self.assertEqual(self.status(period(0, 48)), "available")

    def test_existing_commitment_with_blocked_fixed_unit_closes_new_capacity(self):
        booked = make_demand(self.item, period(0, 24))
        allocate(booked, self.a)
        self.assertEqual(self.status(period(12, 36)), "available")
        block = UnitBlock.objects.create(unit=self.a, kind="maintenance", period=period(5, 10))
        self.assertEqual(self.status(period(12, 36)), "unavailable")
        block.delete()
        Unit.objects.filter(pk=self.a.pk).update(physical_state=Unit.State.INSPECTION)
        self.assertEqual(self.status(period(12, 36)), "unavailable")

    def test_verified_alternative_uses_same_batched_query_count(self):
        other = make_model("second")
        Unit.objects.create(model=other, asset_no="C")
        with self.assertNumQueries(6):
            result = check_availability(
                {self.item.pk: (period(0, 48), 3)}, attempts=10000, milliseconds=250
            )
        self.assertEqual(result[self.item.pk].verified_quantity, 2)
        with self.assertNumQueries(6):
            results = check_availability(
                {self.item.pk: (period(0, 48), 3), other.pk: (period(0, 48), 2)},
                attempts=10000,
                milliseconds=250,
            )
        self.assertEqual(results[other.pk].verified_quantity, 1)


class AllocationConstraintTests(TransactionTestCase):
    def test_concurrent_overlap_is_rejected_but_history_and_adjacency_are_allowed(self):
        model = make_model()
        unit = Unit.objects.create(model=model, asset_no="RACE")
        first = make_demand(model, period(0, 24))
        overlap = make_demand(model, period(23, 48))
        adjacent = make_demand(model, period(24, 48))
        pids = Queue()

        def competing_allocation():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '6s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                with transaction.atomic():
                    allocate(overlap, unit)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                allocate(first, unit)
                waiter = pool.submit(competing_allocation)
                pid = pids.get(timeout=4)
                deadline = monotonic() + 4
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_blocking_pids(%s)", [pid])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("The second PostgreSQL connection did not wait on the exclusion.")
            with self.assertRaises(IntegrityError) as error:
                waiter.result(timeout=6)
            self.assertEqual(error.exception.__cause__.sqlstate, "23P01")

        connection.close()
        self.assertEqual(Allocation.objects.filter(active=True).count(), 1)
        allocate(overlap, unit, active=False)
        allocate(adjacent, unit)
        self.assertEqual(Allocation.objects.filter(active=True).count(), 2)
