from concurrent.futures import ThreadPoolExecutor
from queue import Queue
from threading import Barrier
from threading import Event as ThreadEvent
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.wallet.test_fixtures import account

from .channels import ChannelResult
from .dispatch import dispatch_delivery, scan_deliveries
from .models import Delivery, DeliveryAttempt, Event, Notification
from .security import record_security


@override_settings(ISOLATED_NOTIFICATIONS=True)
class DeliveryConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = account("delivery-race-owner")
        event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
        notice = Notification.objects.create(event=event, recipient=self.owner)
        self.delivery = Delivery.objects.create(
            notification=notice, channel="email", due_at=timezone.now()
        )

    def race(self, action):
        barrier = Barrier(2)

        def contender():
            connections.close_all()
            try:
                barrier.wait(timeout=5)
                action()
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(contender) for _ in range(2)]
            for future in futures:
                future.result(timeout=15)

    def test_two_workers_start_one_attempt_and_call_channel_outside_domain_transaction(self):
        accepted = []

        def accept(delivery, attempt, message):
            self.assertFalse(connection.in_atomic_block)
            accepted.append(str(attempt.pk))
            return ChannelResult("accepted", "race:accepted")

        with patch("apps.notifications.dispatch.send_message", side_effect=accept):
            self.race(lambda: dispatch_delivery(self.delivery.pk))
        self.assertEqual(len(accepted), 1)
        self.assertEqual(DeliveryAttempt.objects.filter(delivery=self.delivery).count(), 1)
        self.assertEqual(Delivery.objects.get(pk=self.delivery.pk).state, "accepted")

    def test_two_postgresql_scanners_claim_one_queue_lease(self):
        queued = []
        with patch(
            "apps.notifications.dispatch.publish_delivery",
            side_effect=lambda *args: queued.append(args),
        ):
            self.race(scan_deliveries)
        self.assertEqual(len(queued), 1)
        self.assertEqual(DeliveryAttempt.objects.count(), 0)
        self.assertEqual(Delivery.objects.get(pk=self.delivery.pk).state, "queued")

    def test_closure_winning_identity_lock_suppresses_a_waiting_security_send(self):
        delivery = record_security(self.owner.pk, "reset_password", enqueue=False)
        worker_pid = Queue()
        started = ThreadEvent()

        def waiting_send():
            connections.close_all()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    worker_pid.put(cursor.fetchone()[0])
                started.set()
                dispatch_delivery(delivery.pk)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=self.owner.pk)
                future = pool.submit(waiting_send)
                self.assertTrue(started.wait(timeout=5))
                pid = worker_pid.get(timeout=5)
                deadline = monotonic() + 5
                blocked = False
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pid])
                        blocked = cursor.fetchone()[0] > 0
                    if blocked:
                        break
                    sleep(0.01)
                self.assertTrue(blocked, "The dispatch must wait for the existing identity lock.")
                User.objects.filter(pk=self.owner.pk).update(
                    closed_at=timezone.now(), is_active=False
                )
            future.result(timeout=10)
        delivery.refresh_from_db()
        self.assertEqual((delivery.state, delivery.attempts), ("suppressed", 0))
