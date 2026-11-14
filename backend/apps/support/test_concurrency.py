from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections, connection
from django.test import TransactionTestCase

from apps.wallet.test_fixtures import account

from .models import Message, MessageReceipt
from .services import acknowledge_messages, assign_conversation, create_conversation, send_message


class SupportConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = account("support-race-owner")
        self.agent = account("support-race-agent", "support")
        self.manager = account("support-race-manager", "support.assign")
        self.conversation = create_conversation(self.owner)
        assign_conversation(self.manager, self.conversation.pk, self.agent.pk)

    def race(self, action):
        barrier = Barrier(2, timeout=10)

        def perform():
            close_old_connections()
            try:
                barrier.wait()
                return action()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(perform) for _ in range(2)]
            return [future.result(timeout=15) for future in futures]

    def test_concurrent_replay_has_one_reply_and_notice(self):
        from apps.notifications.models import Notification

        results = self.race(lambda: send_message(self.agent, self.conversation.pk, "same", "Reply"))
        self.assertEqual(results[0][0].pk, results[1][0].pk)
        self.assertEqual(Message.objects.count(), 1)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(sum(result[1] for result in results), 1)

    def test_two_windows_keep_first_receipt(self):
        message, _ = send_message(self.owner, self.conversation.pk, "question", "Question")
        self.race(lambda: acknowledge_messages(self.agent, self.conversation.pk, [message.pk]))
        self.assertEqual(MessageReceipt.objects.count(), 1)
