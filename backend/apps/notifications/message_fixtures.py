"""Shared steps of the message tests: real events first, then the mail they made."""

import json
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from django.utils.html import strip_tags

from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import (
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from apps.rentals.models import Allocation, Unit
from apps.rentals.operations import prepare_booking
from apps.rentals.pickup import handover_booking, issue_pickup_code
from apps.rentals.quotes import create_phone_quote
from apps.rentals.returns import inspect_return
from apps.rentals.test_capacity import make_model
from apps.wallet.test_fixtures import account

from .content import render_message
from .dispatch import begin_send, dispatch_delivery
from .models import Delivery

# scripts/preview_mail.py sets this to collect every message for its page.
SAMPLES = os.getenv("MAIL_SAMPLES_DIR", "")


def save_sample(label, language, message):
    if SAMPLES:
        name = f"{label}.{language}"
        html = message.alternatives[0].content
        Path(SAMPLES, f"{name}.html").write_text(html, encoding="utf-8")
        details = {"subject": message.subject, "to": message.to, "text": message.body}
        Path(SAMPLES, f"{name}.json").write_text(json.dumps(details), encoding="utf-8")


@override_settings(DEMO_MODE=True, NOTIFICATION_FAKE_ROOT="")
class MessageCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("mail-owner")
        cls.owner.first_name, cls.owner.last_name = "Rental", "Customer"
        cls.owner.save(update_fields=["first_name", "last_name"])
        cls.finance = account("mail-finance", "finance")
        cls.ops = account("mail-operations", "operations")
        cls.manager = account("mail-manager", "settings.manage", "team.manage")
        cls.version = set_booking_gate(cls.manager, True)
        cls.model = make_model("mail-camera")
        cls.model.names = {"en": "Cinema camera", "ar": "كاميرا سينمائية"}
        cls.model.save(update_fields=["names"])
        cls.units = [
            Unit.objects.create(model=cls.model, asset_no=f"mail-{number}") for number in range(2)
        ]

    def setUp(self):
        cache.clear()

    def delivery(self, kind, recipient=None):
        return Delivery.objects.get(
            notification__event__kind=kind,
            notification__recipient=recipient or self.owner,
        )

    def read(self, delivery, label=""):
        """The delivery in both languages, exactly as it would be mailed."""
        kind = delivery.notification.event.kind
        messages = {}
        for language, direction in (("ar", "rtl"), ("en", "ltr")):
            delivery.language = language
            message, _ = render_message(delivery)
            html = message.alternatives[0].content
            self.assertIn(f'lang="{language}" dir="{direction}"', html)
            self.assertNotIn("/api/", message.body + html)
            self.assertNotIn("%(", message.body + html)
            # Dates are words, never 2027-01-04, and times have no seconds.
            for text in (message.body, strip_tags(html)):
                self.assertNotRegex(text, r"\b\d{4}-\d{2}-\d{2}\b|\b\d{2}:\d{2}:\d{2}\b")
            save_sample(label or kind, language, message)
            messages[language] = message
        self.assertNotEqual(messages["ar"].subject, messages["en"].subject)
        delivery.language = ""
        return messages

    def send(self, delivery):
        """Mail one delivery now and return the message the outbox received."""
        moment = max(timezone.now(), delivery.due_at)
        before = len(mail.outbox)
        with (
            patch("apps.notifications.dispatch.timezone.now", return_value=moment),
            patch("apps.notifications.eligibility.timezone.now", return_value=moment),
        ):
            dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "accepted", delivery.outcome)
        self.assertEqual(len(mail.outbox), before + 1)
        return mail.outbox[-1]

    def group(self, delivery):
        """Join a group as the first attempt does, and keep it readable in both languages."""
        moment = max(timezone.now(), delivery.due_at)
        with (
            patch("apps.notifications.dispatch.timezone.now", return_value=moment),
            patch("apps.notifications.eligibility.timezone.now", return_value=moment),
        ):
            work = begin_send(delivery.pk)
        self.assertIsNotNone(work)
        return work[0]

    def assert_says(self, messages, *, both=(), ar=(), en=()):
        """The text and the HTML must both say it: many clients show only one."""
        for language, own in (("ar", ar), ("en", en)):
            message = messages[language]
            for body in (message.body, message.alternatives[0].content):
                for text in (*both, *own):
                    self.assertIn(text, body)

    def book(self, *, quantity=1, funds=5000, offset=4):
        if funds:
            fund_wallet(self.owner, self.finance, funds)
        day = next_rental_day(offset)
        quote = create_phone_quote(
            self.ops,
            self.owner.pk,
            day,
            day,
            [{"model": self.model.slug, "quantity": quantity}],
            {"kind": "personal"},
        )
        revision, _ = confirm_booking(self.owner, quote.public_id, quote.revision, uuid4().hex)
        return revision

    def hand_over(self, revision):
        slots = [
            segment.slot_id
            for segment in revision.lines.get().pricesegment_set.order_by("slot_id")
        ]
        choices = {
            slot: {"unit_id": unit.pk, "accessories": ["Case", "Charger"], "condition": "Good"}
            for slot, unit in zip(slots, self.units, strict=False)
        }
        with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
            booking = prepare_booking(self.ops, revision.booking_id, 1, choices)
            code = issue_pickup_code(self.owner, booking.pk, 1, booking.prepared_at, True)
            handover_booking(
                self.ops,
                booking.pk,
                1,
                code["code"],
                revision.agreement["contact"]["name"],
                False,
            )
        return list(Allocation.objects.filter(demand__booking=booking).order_by("pk"))

    def inspect(self, revision, allocation, **changes):
        values = {
            "result": "clear",
            "accessories": ["Case", "Charger"],
            "condition": "Good",
            "customer_note": "",
            "team_note": "Private shelf note",
            **changes,
        }
        return inspect_return(self.ops, revision.booking_id, allocation.pk, values)


def minutes(value):
    return timedelta(minutes=value)
