from uuid import uuid4

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase
from django.utils import timezone

from apps.wallet.test_fixtures import account


class DeliveryMigrationTests(TransactionTestCase):
    def test_existing_intent_ids_survive_and_receive_distinct_logical_keys(self):
        owner = account("delivery-migration-owner")
        old = ("notifications", "0002_remove_event_unique_resource_event_and_more")
        executor = MigrationExecutor(connection)
        latest = next(
            node for node in executor.loader.graph.leaf_nodes() if node[0] == "notifications"
        )
        executor.migrate([old])
        try:
            apps = executor.loader.project_state([old]).apps
            Event = apps.get_model("notifications", "Event")
            Notification = apps.get_model("notifications", "Notification")
            Delivery = apps.get_model("notifications", "Delivery")
            identifiers = []
            for kind in ("topup.approved", "booking.confirmed"):
                event = Event.objects.create(kind=kind, resource_ref=uuid4())
                notice = Notification.objects.create(event=event, recipient_id=owner.pk)
                delivery = Delivery.objects.create(
                    notification=notice, channel="email", due_at=timezone.now()
                )
                identifiers.append((delivery.pk, notice.pk, event.pk))
            executor = MigrationExecutor(connection)
            executor.migrate([latest])
            from .models import Delivery as CurrentDelivery

            rows = list(CurrentDelivery.objects.order_by("pk"))
            self.assertEqual(
                [(row.pk, row.notification_id, row.notification.event_id) for row in rows],
                identifiers,
            )
            self.assertEqual(len({row.logical_key for row in rows}), 2)
            self.assertTrue(all(row.state == "pending" and row.attempts == 0 for row in rows))
            self.assertFalse(any(row.switched_on for row in rows))
        finally:
            MigrationExecutor(connection).migrate([latest])
