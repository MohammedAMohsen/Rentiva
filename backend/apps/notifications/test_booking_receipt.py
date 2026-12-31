from datetime import datetime
from unittest.mock import patch
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.core import mail
from django.test import TestCase, override_settings
from django.utils import formats, timezone, translation

from apps.accounts.models import Profile
from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import (
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from apps.rentals.changes import commit_change, company_inability, preview_change
from apps.rentals.models import Unit
from apps.rentals.test_booking import cart_quote
from apps.rentals.test_capacity import make_model
from apps.wallet.ledger import InsufficientFunds
from apps.wallet.test_fixtures import account

from .channels import send_message
from .dispatch import dispatch_delivery, scan_deliveries
from .eligibility import eligible
from .kinds import BOOKING_CONFIRMED
from .models import Delivery, Event, Notification
from .services import record_result


@override_settings(
    BOOKING_CONFIRMATION_EMAIL_ENABLED=True,
    BOOKING_CHANGE_EMAIL_ENABLED=True,
    MONEY_EMAIL_ENABLED=False,
    STAFF_EMAIL_ENABLED=False,
    DEMO_MODE=False,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    NOTIFICATION_FAKE_ROOT="",
    EMAIL_FRONTEND_PROTOCOL="https",
    DOMAIN="rentiva.example",
    NOTIFICATION_LOGO_URL="https://rentiva.example/static/brand/rentiva-logo-light.png",
)
class BookingReceiptTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.customer = customer_fixture("receipt-customer")
        cls.finance = account("receipt-finance", "finance")
        set_booking_gate(account("receipt-manager", "settings.manage"), True)
        cls.item = make_model("receipt-camera")
        cls.item.names = {"en": "Camera <Pro>", "ar": "كاميرا احترافية"}
        cls.item.save(update_fields=["names"])
        Unit.objects.create(model=cls.item, asset_no="receipt-unit")

    def confirm(self):
        quote = cart_quote(self.customer, self.item)
        fund_wallet(self.customer, self.finance, 1100)
        revision, created = confirm_booking(
            self.customer, quote.public_id, quote.revision, "receipt"
        )
        self.assertTrue(created)
        return quote, revision, Delivery.objects.get(
            notification__event__kind=BOOKING_CONFIRMED,
            notification__event__resource_ref=revision.booking_id,
        )

    def test_confirmation_wakes_once_and_delivers_the_saved_arabic_receipt(self):
        Profile.objects.filter(user=self.customer).update(preferred_language="ar")
        with (
            patch("apps.notifications.dispatch.publish_delivery") as publish,
            self.captureOnCommitCallbacks(execute=True),
        ):
            quote, revision, delivery = self.confirm()
            confirmed, created = confirm_booking(
                self.customer, quote.public_id, quote.revision, "receipt"
            )
            self.assertEqual(confirmed.pk, revision.pk)
            self.assertFalse(created)
        publish.assert_called_once()
        delivery.refresh_from_db()
        self.assertTrue(delivery.switched_on)
        self.assertEqual(delivery.state, "queued")

        cancelled = preview_change(self.customer, revision.booking_id, 1, "cancel", {})
        commit_change(self.customer, revision.booking_id, cancelled.pk, "receipt-cancel")
        dispatch_delivery(delivery.pk, str(delivery.queue_token))
        dispatch_delivery(delivery.pk, str(delivery.queue_token))
        delivery.refresh_from_db()
        self.assertEqual((delivery.state, delivery.history.count()), ("accepted", 1))
        message, = mail.outbox
        self.assertEqual(message.to, [self.customer.email])
        self.assertIn("تم تأكيد حجزك", message.subject)
        self.assertIn("كاميرا احترافية", message.body)
        self.assertIn("09:00 – 12:00", message.body)
        cutoff = datetime.fromisoformat(revision.agreement["cancellation"]["grace_ends_at"])
        local = cutoff.astimezone(ZoneInfo(revision.agreement["timezone"]))
        for body in (message.body, message.alternatives[0].content):
            self.assertIn("مهلة إلغاء الحجز", body)
            # The same shape as every other time in the message, and no seconds.
            with translation.override("ar"):
                self.assertIn(formats.date_format(local, "j F Y") + f" · {local:%H:%M}", body)
            self.assertNotIn(f"{local:%H:%M:%S}", body)
        self.assertIn("16:00", message.body)
        for value in ("2.00 USD", "9.00 USD", "11.00 USD"):
            self.assertIn(value, message.body)
        url = f"https://rentiva.example/account/bookings/{revision.booking_id}"
        self.assertIn(url, message.body)
        html = message.alternatives[0].content
        self.assertIn(f'href="{url}"', html)
        self.assertIn('lang="ar" dir="rtl"', html)
        self.assertIn("image/png", [part.get_content_type() for part in message.message().walk()])

    def test_saved_changes_deliver_once_even_if_cancellation_is_dispatched_first(self):
        Profile.objects.filter(user=self.customer).update(preferred_language="en")
        _, original, _ = self.confirm()
        booking_id = original.booking_id
        fund_wallet(self.customer, self.finance, 5000)
        first = preview_change(self.customer, booking_id, 1, "amend", {
            "end_date": str(next_rental_day(6)),
        })
        self.assertFalse(
            Delivery.objects.filter(notification__event__kind="booking.changed").exists()
        )
        with (
            patch("apps.notifications.dispatch.publish_delivery"),
            self.captureOnCommitCallbacks(execute=True),
        ):
            amended, created = commit_change(self.customer, booking_id, first.pk, "amend-receipt")
            self.assertTrue(created)
            _, created = commit_change(self.customer, booking_id, first.pk, "amend-receipt")
            self.assertFalse(created)
            last = preview_change(self.customer, booking_id, 2, "cancel", {})
            cancelled, created = commit_change(self.customer, booking_id, last.pk, "cancel-receipt")
            self.assertTrue(created)
            _, created = commit_change(self.customer, booking_id, last.pk, "cancel-receipt")
            self.assertFalse(created)
        deliveries = Delivery.objects.filter(switched_on=True).exclude(
            notification__event__kind=BOOKING_CONFIRMED
        ).order_by("-pk")
        self.assertEqual(deliveries.count(), 2)
        for delivery in deliveries:
            self.assertEqual(delivery.state, "queued")
            dispatch_delivery(delivery.pk, str(delivery.queue_token))
            dispatch_delivery(delivery.pk, str(delivery.queue_token))
        cancel_mail, amend_mail = mail.outbox
        self.assertIn("Your booking was updated", amend_mail.subject)
        self.assertIn("Your booking was cancelled", cancel_mail.subject)
        self.assertIn("Previous rental period", amend_mail.body)
        self.assertIn("Additional rent", amend_mail.body)
        self.assertIn("Net deducted from available balance", amend_mail.body)
        self.assertIn("Cancelled equipment", cancel_mail.body)
        self.assertIn("Deposit released", cancel_mail.body)
        self.assertIn("Net credited to available balance", cancel_mail.body)
        self.assertNotIn("Reserved equipment", cancel_mail.body)
        self.assertNotIn("Security deposit held", cancel_mail.body)
        self.assertNotIn("Pickup and return", cancel_mail.alternatives[0].content)
        for message, result in ((amend_mail, amended), (cancel_mail, cancelled)):
            self.assertEqual(message.to, [self.customer.email])
            self.assertIn("Camera <Pro>", message.body)
            self.assertIn("Camera &lt;Pro&gt;", message.alternatives[0].content)
            self.assertIn(f"Booking version · {result.sequence}", message.body)
            self.assertIn(f"/account/bookings/{booking_id}", message.body)
        self.assertIn(f"{amended.rent_minor / 100:.2f} USD", amend_mail.body)
        self.assertIn(f"{(amended.rent_minor + 900) / 100:.2f} USD", cancel_mail.body)

    def test_cancel_after_pickup_deadline_reports_fee_and_rejects_wrong_event(self):
        Profile.objects.filter(user=self.customer).update(preferred_language="ar")
        _, original, _ = self.confirm()
        with patch("apps.rentals.changes.timezone.now", return_value=original.pickup_at):
            preview = preview_change(self.customer, original.booking_id, 1, "cancel", {})
            commit_change(self.customer, original.booking_id, preview.pk, "late-cancel")
        delivery = Delivery.objects.get(notification__event__kind="booking.cancelled")
        delivery.due_at = timezone.now()
        delivery.save(update_fields=["due_at"])
        dispatch_delivery(delivery.pk)
        message, = mail.outbox
        self.assertIn("تم إلغاء حجزك", message.subject)
        self.assertIn("رسوم الإلغاء المحتسبة · 2.00 USD", message.body)
        self.assertIn("صافي المبلغ المعاد إلى الرصيد المتاح · 9.00 USD", message.body)
        self.assertNotIn("11.00 USD", message.body)
        Event.objects.filter(pk=delivery.notification.event_id).update(kind="booking.changed")
        self.assertFalse(eligible(Delivery.objects.get(pk=delivery.pk)))

    def test_quantity_update_uses_saved_equipment_and_additional_deposit(self):
        Profile.objects.filter(user=self.customer).update(preferred_language="en")
        _, original, _ = self.confirm()
        Unit.objects.create(model=self.item, asset_no="receipt-second")
        fund_wallet(self.customer, self.finance, 1100)
        key = str(original.lines.get().line_key)
        preview = preview_change(
            self.customer, original.booking_id, 1, "amend", {"quantities": {key: 2}},
        )
        commit_change(self.customer, original.booking_id, preview.pk, "quantity-change")
        delivery = Delivery.objects.get(notification__event__kind="booking.changed")
        dispatch_delivery(delivery.pk)
        message, = mail.outbox
        self.assertIn("Previous equipment", message.body)
        self.assertIn(f"{self.item.names['en']} × 1", message.body)
        self.assertIn("Qty 2", message.body)
        self.assertIn("Additional deposit held · 9.00 USD", message.body)
        self.assertIn("Revised deposit · 18.00 USD", message.body)
        self.assertIn("Net deducted from available balance · 11.00 USD", message.body)
        self.assertNotIn("Previous rental period", message.body)

    def test_company_cancellation_goes_to_the_customer_and_omits_internal_notes(self):
        Profile.objects.filter(user=self.customer).update(preferred_language="en")
        _, original, _ = self.confirm()
        staff = account("receipt-operations", "operations")
        line = str(original.lines.get().line_key)
        company_inability(
            staff, original.booking_id, 1,
            {"quantities": {line: 0}, "reason": "Private dispatch note"}, "staff-cancel",
        )
        delivery = Delivery.objects.get(notification__event__kind="booking.company_inability")
        dispatch_delivery(delivery.pk)
        message, = mail.outbox
        self.assertEqual(message.to, [self.customer.email])
        self.assertIn("We could not provide your booking", message.subject)
        self.assertNotIn("at your request", message.body)
        self.assertIn("Net credited to available balance · 11.00 USD", message.body)
        self.assertNotIn("Private dispatch note", message.body)
        self.assertNotIn("Private dispatch note", message.alternatives[0].content)

    @override_settings(BOOKING_CHANGE_EMAIL_ENABLED=False)
    def test_disabled_change_receipt_cannot_be_sent_retroactively(self):
        _, original, _ = self.confirm()
        preview = preview_change(self.customer, original.booking_id, 1, "cancel", {})
        commit_change(self.customer, original.booking_id, preview.pk, "disabled-cancel")
        delivery = Delivery.objects.get(notification__event__kind="booking.cancelled")
        self.assertFalse(delivery.switched_on)
        with override_settings(BOOKING_CHANGE_EMAIL_ENABLED=True):
            dispatch_delivery(delivery.pk)
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend")
    def test_smtp_rejects_unmarked_and_unrelated_records_even_with_change_mail_enabled(self):
        _, original, _ = self.confirm()
        preview = preview_change(self.customer, original.booking_id, 1, "cancel", {})
        commit_change(self.customer, original.booking_id, preview.pk, "channel-cancel")
        delivery = Delivery.objects.get(notification__event__kind="booking.cancelled")
        with patch("apps.notifications.channels.get_connection") as connection:
            delivery.switched_on = False
            self.assertEqual(send_message(delivery, None, None).outcome, "permanent")
            delivery.switched_on = True
            with self.settings(BOOKING_CHANGE_EMAIL_ENABLED=False):
                self.assertEqual(send_message(delivery, None, None).outcome, "permanent")
            delivery.notification.event.kind = "topup.approved"
            self.assertEqual(send_message(delivery, None, None).outcome, "permanent")
            connection.assert_not_called()

    def test_shortfall_commits_no_confirmation_delivery(self):
        quote = cart_quote(self.customer, self.item)
        with self.assertRaises(InsufficientFunds):
            confirm_booking(self.customer, quote.public_id, quote.revision, "shortfall")
        self.assertFalse(Notification.objects.filter(event__kind=BOOKING_CONFIRMED).exists())

    def test_scanner_selects_the_new_receipt_and_rejects_a_foreign_recipient(self):
        Profile.objects.filter(user=self.customer).update(preferred_language="en")
        legacy_event = Event.objects.create(kind=BOOKING_CONFIRMED, resource_ref=uuid4())
        legacy = Notification.objects.create(event=legacy_event, recipient=self.customer)
        Delivery.objects.create(notification=legacy, channel="email", due_at=timezone.now())
        unrelated = record_result("topup.approved", uuid4(), self.customer.pk)
        _, revision, receipt = self.confirm()
        with override_settings(BOOKING_CONFIRMATION_EMAIL_ENABLED=False):
            self.assertEqual(scan_deliveries()["published"], 0)
        with patch("apps.notifications.dispatch.publish_delivery") as publish:
            self.assertEqual(scan_deliveries()["published"], 1)
        queued_id, queued_token = publish.call_args.args
        self.assertEqual(queued_id, receipt.pk)
        dispatch_delivery(queued_id, queued_token)
        message, = mail.outbox
        self.assertIn("Your booking is confirmed", message.subject)
        self.assertIn("Camera <Pro>", message.body)
        self.assertIn("Camera &lt;Pro&gt;", message.alternatives[0].content)
        self.assertIn('lang="en" dir="ltr"', message.alternatives[0].content)
        self.assertEqual(
            list(Delivery.objects.filter(notification__in=[legacy, unrelated]).values_list(
                "state", "switched_on"
            )),
            [("pending", False), ("pending", False)],
        )

        foreign = customer_fixture("receipt-foreign")
        event = Notification.objects.get(event__resource_ref=revision.booking_id).event
        notice = Notification.objects.create(event=event, recipient=foreign)
        wrong = Delivery.objects.create(
            notification=notice, channel=receipt.channel, due_at=receipt.due_at,
            switched_on=True,
        )
        dispatch_delivery(wrong.pk)
        wrong.refresh_from_db()
        self.assertEqual(wrong.state, "suppressed")
        self.assertEqual(len(mail.outbox), 1)
