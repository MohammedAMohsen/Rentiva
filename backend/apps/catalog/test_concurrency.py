from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from queue import Queue
from time import monotonic, sleep

from django.db import connection, connections, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import StaffAccess, User
from apps.rentals.models import Unit
from apps.rentals.services import create_block, update_unit

from .models import Brand, Category, EquipmentModel, Sector
from .services import publish_price, save_category


class CatalogConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.actor = User.objects.create_user(username="editor", email="editor@example.test")
        StaffAccess.objects.filter(user=self.actor).update(grants=["catalog.manage", "operations"])
        sector = Sector.objects.create(
            slug="photography", published=True, labels={"ar": "أ", "en": "A"}
        )
        self.left = Category.objects.create(
            sector=sector, slug="left", labels={"ar": "ل", "en": "L"}
        )
        self.right = Category.objects.create(
            sector=sector, slug="right", labels={"ar": "ر", "en": "R"}
        )
        brand = Brand.objects.create(slug="test", labels={"ar": "ب", "en": "B"})
        self.item = EquipmentModel.objects.create(
            category=self.left,
            brand=brand,
            slug="camera",
            sku="ABC",
            sku_key="abc",
            names={"ar": "كاميرا", "en": "Camera"},
        )

    def wait_for_blocked_writer(self, pool, work):
        pids = Queue()

        def run():
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SET lock_timeout = '6s'")
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                return work()
            finally:
                connections.close_all()

        future = pool.submit(run)
        pid = pids.get(timeout=4)
        deadline = monotonic() + 4
        while monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pid])
                if cursor.fetchone()[0]:
                    return future
            sleep(0.01)
        self.fail("The independent PostgreSQL writer did not reach the held lock.")

    def test_two_parent_edits_cannot_commit_a_cycle(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                save_category(self.actor, {"parent": self.right}, self.left.pk)
                waiter = self.wait_for_blocked_writer(
                    pool,
                    lambda: save_category(self.actor, {"parent": self.left}, self.right.pk),
                )
            with self.assertRaises(ValidationError):
                waiter.result(timeout=6)
        self.left.refresh_from_db()
        self.right.refresh_from_db()
        self.assertEqual(self.left.parent_id, self.right.pk)
        self.assertIsNone(self.right.parent_id)

    def test_two_price_publications_allocate_successive_versions(self):
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                first = publish_price(self.actor, self.item.pk, 100, 250)
                waiter = self.wait_for_blocked_writer(
                    pool,
                    lambda: publish_price(self.actor, self.item.pk, 200, 250),
                )
            second = waiter.result(timeout=6)
        self.assertEqual((first.version, second.version), (1, 2))
        self.assertEqual(list(self.item.prices.values_list("daily_minor", flat=True)), [200, 100])

    def test_maintenance_waits_for_model_and_rechecks_retired_unit(self):
        unit = Unit.objects.create(model=self.item, asset_no="A-1")
        starts = timezone.now()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                update_unit(self.actor, unit.pk, {"physical_state": Unit.State.RETIRED})
                waiter = self.wait_for_blocked_writer(
                    pool,
                    lambda: create_block(
                        self.actor,
                        unit.pk,
                        starts,
                        starts + timedelta(hours=1),
                        "maintenance",
                        "Inspection",
                    ),
                )
            with self.assertRaises(ValidationError):
                waiter.result(timeout=6)
        unit.refresh_from_db()
        self.assertEqual(unit.physical_state, Unit.State.RETIRED)
        self.assertFalse(unit.blocks.exists())
