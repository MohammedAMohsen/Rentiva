from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError

from apps.accounts.closure import close_account
from apps.accounts.models import OperatingState, OperatingVersion, User
from apps.accounts.operating import operating_status, publish_operating_version, topup_currency
from apps.files.models import FileObject
from apps.files.services import create_upload
from apps.notifications.dispatch import scan_deliveries
from apps.support.hours import support_hours
from apps.wallet.models import LedgerEntry
from apps.wallet.refund_destinations import require_refunds_open
from apps.wallet.services import approve_topup, match_transfer, submit_topup
from apps.wallet.test_fixtures import account, match_values, upload_proof

from .booking import BookingConflict
from .demo import demo_email, open_demo_operations


class DemoModeOffTests(TestCase):
    """Every feature that waits for a launch decision is closed without demo mode."""

    @classmethod
    def setUpTestData(cls):
        cls.manager = account("closed-manager", "settings.manage")
        with override_settings(DEMO_MODE=True):
            cls.version = open_demo_operations(cls.manager)

    def test_evidence_uploads_are_refused(self):
        for purpose in ("transfer_proof", "inspection_photo", "support_image"):
            with self.subTest(purpose=purpose), self.assertRaises(ValidationError) as refused:
                create_upload(self.manager, SimpleUploadedFile("a.png", b"x"), purpose)
            self.assertIn("not enabled", str(refused.exception.detail["purpose"]))
        self.assertFalse(FileObject.objects.exists())

    def test_topups_and_refunds_are_closed_even_with_approved_operations(self):
        self.assertIsNone(topup_currency(self.version))
        self.assertFalse(operating_status()["topups_enabled"])
        with self.assertRaises(BookingConflict):
            require_refunds_open()

    def test_account_closure_is_closed(self):
        self.manager.set_password("a-long-test-password")
        self.manager.save()
        with self.assertRaises(BookingConflict):
            close_account(self.manager, "a-long-test-password")
        self.manager.refresh_from_db()
        self.assertIsNone(self.manager.closed_at)

    def test_support_hours_and_reminders_are_closed(self):
        self.assertFalse(support_hours()["configured"])
        with patch("apps.notifications.reminders.emit_due_reminders") as reminders:
            scan_deliveries()
        reminders.assert_not_called()

    def test_operations_cannot_be_opened_by_the_demo_helper(self):
        with self.assertRaises(RuntimeError):
            open_demo_operations(self.manager)
        with self.assertRaises(CommandError) as refused:
            call_command("prepare_demo")
        self.assertIn("Set DEMO_MODE=True", str(refused.exception))


@override_settings(DEMO_MODE=True)
class PrepareDemoTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.logins = Path(folder.name) / ".local" / "demo-logins.txt"
        logins = patch("apps.rentals.demo.LOGINS_FILE", self.logins)
        logins.start()
        self.addCleanup(logins.stop)
        media = override_settings(PRIVATE_MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)

    def prepare(self):
        # The test database exists and is migrated; only the data steps run here.
        with patch(
            "apps.rentals.management.commands.prepare_demo.create_database_if_missing",
            return_value=False,
        ), patch("apps.rentals.management.commands.prepare_demo.call_command"):
            output = StringIO()
            call_command("prepare_demo", stdout=output)
        return output.getvalue()

    def test_a_topup_works_right_after_the_command(self):
        self.prepare()
        customer = User.objects.get(email=demo_email("customer"))
        finance = User.objects.get(email=demo_email("finance"))
        with self.captureOnCommitCallbacks(execute=True):
            proof = upload_proof(customer)
        topup, _ = submit_topup(customer, proof.public_id, 100, "008")
        match_transfer(finance, topup.public_id, **match_values("008", 100))
        approve_topup(finance, topup.public_id, topup.reviews.first().public_id)
        customer.wallet.refresh_from_db()
        self.assertEqual(customer.wallet.available_minor, 100)
        self.assertTrue(LedgerEntry.objects.exists())

    def test_running_it_again_changes_nothing(self):
        self.prepare()
        saved = self.logins.read_text()
        version = OperatingState.objects.get().active_version_id
        self.prepare()
        self.assertEqual(self.logins.read_text(), saved)
        self.assertEqual(OperatingState.objects.get().active_version_id, version)
        self.assertEqual(OperatingVersion.objects.count(), 1)

    def test_it_reopens_operations_and_keeps_published_settings(self):
        self.prepare()
        owner = User.objects.get(email=demo_email("owner"))
        previous = OperatingState.objects.get().active_version
        configuration = {**previous.configuration, "pickup_address": "New address"}
        publish_operating_version(owner, configuration)
        self.assertFalse(operating_status()["rentals_enabled"])
        self.prepare()
        self.assertTrue(operating_status()["rentals_enabled"])
        current = OperatingState.objects.get().active_version
        self.assertEqual(current.configuration["pickup_address"], "New address")

    def test_passwords_stay_in_a_private_file(self):
        output = self.prepare()
        lines = self.logins.read_text().splitlines()
        self.assertEqual(len(lines), 3)
        self.assertEqual(self.logins.stat().st_mode & 0o777, 0o600)
        for line in lines:
            database, email, password = line.split()
            self.assertEqual(database, settings.DATABASES["default"]["NAME"])
            self.assertTrue(User.objects.get(email=email).check_password(password))
            self.assertNotIn(password, output)

    def test_an_account_without_a_saved_password_is_not_created(self):
        with (
            patch("apps.rentals.management.commands.prepare_demo.save_logins", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.prepare()
        self.assertFalse(User.objects.filter(email=demo_email("owner")).exists())

    def test_a_lost_logins_file_gets_new_working_passwords(self):
        self.prepare()
        self.logins.unlink()
        self.prepare()
        lines = self.logins.read_text().splitlines()
        self.assertEqual(len(lines), 3)
        for line in lines:
            _, email, password = line.split()
            self.assertTrue(User.objects.get(email=email).check_password(password))
