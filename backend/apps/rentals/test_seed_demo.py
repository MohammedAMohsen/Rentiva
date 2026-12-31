from collections import Counter
from datetime import timedelta
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditEvent, StaffAccess, User
from apps.accounts.operating import current_operating_version, operating_status
from apps.accounts.staff_services import set_staff_grants
from apps.catalog.images import unlink_model_image
from apps.catalog.models import EquipmentModel, ModelImage, Package, SearchMiss
from apps.files.models import FileObject
from apps.support.models import Conversation, Message
from apps.wallet.models import Dispute, LedgerEntry, RefundRequest, TopUpRequest, Wallet
from apps.wallet.services import reject_topup
from apps.wallet.settlements import decide_settlement

from . import demo_catalog, demo_story
from .changes import commit_change, preview_change
from .demo import demo_account
from .demo_catalog import DEMO_DATA, read_demo
from .demo_clock import at
from .demo_daily import SEARCHES
from .demo_story import SCENES
from .models import Booking, EmergencyClosure, Unit, UnitRepair

STATES = {scene.state for scene in SCENES}


def without_database_setup():
    # The test database exists and is migrated; only the data steps run here.
    return (
        patch(
            "apps.rentals.management.commands.prepare_demo.create_database_if_missing",
            return_value=False,
        ),
        patch("apps.rentals.management.commands.prepare_demo.call_command"),
    )


class DemoFilesTests(SimpleTestCase):
    """The committed data is complete before anything reaches a database."""

    def setUp(self):
        self.data = read_demo("catalog.json")

    def test_the_catalog_has_the_agreed_size(self):
        sectors = {row["slug"]: row["sector"] for row in self.data["categories"]}
        counts = Counter(sectors[item["category"]] for item in self.data["items"])
        self.assertGreaterEqual(len(self.data["items"]), 50)
        self.assertEqual(len(counts), 4)
        self.assertGreaterEqual(min(counts.values()), 12)
        self.assertTrue(8 <= len(self.data["packages"]) <= 10)

    def test_every_text_exists_in_both_languages(self):
        pages = read_demo("pages.json")
        texts = [pages["terms"]]
        texts += [page["title"] for page in pages["public_pages"]]
        texts += [page["body"] for page in pages["public_pages"] if page["body"] != "terms"]
        for row in self.data["items"]:
            texts += [row[key] for key in ("names", "description", "included", "guide", "aliases")]
        for row in (*self.data["packages"], *self.data["categories"], *self.data["sectors"]):
            texts += [row["labels"]] + ([row["description"]] if "description" in row else [])
        texts += [row["labels"] for row in self.data["specifications"].values()]
        for text in texts:
            self.assertEqual(set(text), {"ar", "en"}, text)
            self.assertTrue(all(text.values()), text)

    def test_every_picture_exists_and_is_credited(self):
        used = {image["file"] for item in self.data["items"] for image in item["images"]}
        stored = {path.name for path in (DEMO_DATA / "images").iterdir()}
        credits = (DEMO_DATA / "CREDITS.md").read_text(encoding="utf-8")
        self.assertEqual(used, stored)
        self.assertEqual({name for name in used if f"`{name}`" not in credits}, set())

    def test_packages_use_items_the_shop_owns_enough_of(self):
        units = {item["slug"]: item["units"] for item in self.data["items"]}
        for package in self.data["packages"]:
            for slug, quantity in {**package["essential"], **package["optional"]}.items():
                self.assertLessEqual(quantity, units[slug], (package["slug"], slug))


class SeedDemoRefusedTests(TestCase):
    def test_it_refuses_to_run_outside_the_local_demo(self):
        for values, reason in (
            ({"DEMO_MODE": False}, "Set DEMO_MODE=True"),
            ({"DEMO_MODE": True, "DEMO_SMTP": True}, "DEMO_SMTP=False"),
            ({"DEMO_MODE": True, "CELERY_TASK_ALWAYS_EAGER": False}, "CELERY_ALWAYS_EAGER=True"),
        ):
            with self.subTest(values), override_settings(**values):
                with self.assertRaises(CommandError) as refused:
                    call_command("seed_demo")
                self.assertIn(reason, str(refused.exception))
        self.assertFalse(User.objects.exists())

    @override_settings(DEMO_MODE=False)
    def test_the_clock_moves_only_in_the_local_demo(self):
        with self.assertRaises(RuntimeError), at(timezone.now()):
            pass

    @override_settings(DEMO_MODE=True)
    def test_the_clock_returns_after_a_failure(self):
        past = timezone.now() - timedelta(days=30)
        with self.assertRaises(ValueError), at(past):
            self.assertLess(timezone.now() - past, timedelta(minutes=1))
            raise ValueError
        self.assertGreater(timezone.now() - past, timedelta(days=29))


@override_settings(DEMO_MODE=True)
class SeedDemoTests(TransactionTestCase):
    """Uploads finish after a commit, so these tests need real transactions."""

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.logins = Path(folder.name) / ".local" / "demo-logins.txt"
        for change in (
            patch("apps.rentals.demo.LOGINS_FILE", self.logins),
            *without_database_setup(),
        ):
            change.start()
            self.addCleanup(change.stop)
        media = override_settings(PRIVATE_MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)

    def seed(self):
        output = StringIO()
        call_command("seed_demo", stdout=output, stderr=output)
        return output.getvalue()

    def rows(self):
        models = (
            User, EquipmentModel, Unit, ModelImage, Package, Booking, LedgerEntry, TopUpRequest,
            RefundRequest, Dispute, Conversation, Message, FileObject, AuditEvent,
            EmergencyClosure, UnitRepair, SearchMiss,
        )
        return {model.__name__: model.objects.count() for model in models}

    def test_the_whole_demo(self):
        output = self.seed()
        self.check_catalog()
        self.check_people(output)
        self.check_rentals()
        self.check_money()
        self.check_support()
        self.check_daily_records()
        self.check_repeating()
        self.check_later_days()

    def check_catalog(self):
        data = read_demo("catalog.json")
        client = APIClient()
        items = client.get("/api/v1/catalog/").data
        self.assertEqual(items["count"], len(data["items"]))
        packages = client.get("/api/v1/catalog/packages/").data
        self.assertEqual(packages["count"], len(data["packages"]))
        self.assertEqual(Unit.objects.count(), sum(row["units"] for row in data["items"]))
        self.assertFalse(EquipmentModel.objects.filter(images=None).exists())
        slugs = {page["slug"] for page in client.get("/api/v1/content/").data["results"]}
        self.assertEqual(slugs, {"rental-terms", "privacy", "faq", "headquarters"})
        self.assertTrue(operating_status()["rentals_enabled"])
        page = client.get("/api/v1/content/rental-terms/").data
        self.assertEqual(page["body"], current_operating_version().policy.terms)

    def check_people(self, output):
        rows = [line.split() for line in self.logins.read_text().splitlines()]
        self.assertEqual(len(rows), User.objects.count())
        for _, email, password in rows:
            self.assertTrue(User.objects.get(email=email).check_password(password))
            self.assertNotIn(password, output)
        self.assertEqual(StaffAccess.objects.get(user=demo_account("support")).grants, ["support"])

    def check_rentals(self):
        now = timezone.now()
        self.assertEqual({booking.state for booking in Booking.objects.all()}, STATES)
        self.assertEqual(STATES, set(Booking.State.values))
        current = Booking.objects.select_related("current_revision")
        for state in ("handed_over", "partial_return"):
            self.assertGreater(current.get(state=state).current_revision.due_at, now)
        for state in ("confirmed", "preparing"):
            self.assertGreater(current.get(state=state).current_revision.pickup_at, now)
        self.assertEqual(Dispute.objects.filter(resolved_at=None).count(), 1)

    def check_money(self):
        for wallet in Wallet.objects.all():
            sources = wallet.sources.all()
            self.assertEqual(wallet.available_minor, sum(row.available_minor for row in sources))
            self.assertEqual(wallet.held_minor, sum(row.held_minor for row in sources))
            self.check_history(wallet)
        states = set(TopUpRequest.objects.values_list("state", flat=True))
        self.assertEqual(states, {"approved", "rejected", "submitted"})
        states = set(RefundRequest.objects.values_list("state", flat=True))
        self.assertEqual(states, {"complete", "requested"})

    def check_history(self, wallet):
        available = held = 0
        for entry in wallet.entries.order_by("created_at", "pk"):
            available += entry.delta_available
            held += entry.delta_held
            self.assertGreaterEqual(available, 0, (wallet.owner.username, entry.created_at))
            self.assertGreaterEqual(held, 0, (wallet.owner.username, entry.created_at))
        self.assertEqual((available, held), (wallet.available_minor, wallet.held_minor))

    def check_support(self):
        self.assertEqual(Conversation.objects.filter(assigned_to=None).count(), 1)
        self.assertEqual(Message.objects.filter(internal=True).count(), 1)

    def check_daily_records(self):
        closure = EmergencyClosure.objects.get()
        self.assertIsNotNone(closure.cancelled_at)
        self.assertEqual(UnitRepair.objects.get().unit.physical_state, Unit.State.READY)
        self.assertEqual(SearchMiss.objects.count(), len(SEARCHES))

    def check_repeating(self):
        rows, logins = self.rows(), self.logins.read_text()
        self.seed()
        self.assertEqual(self.rows(), rows)
        self.assertEqual(self.logins.read_text(), logins)

    def check_later_days(self):
        # A developer who starts the project every day, then after two weeks away.
        for days in (1, 2, 3, 4, 5, 20):
            with self.subTest(days=days), at(timezone.now() + timedelta(days=days)):
                self.seed()
                self.check_rentals_are_current()
                self.check_money()
                rows = self.rows()
                self.seed()
                self.assertEqual(self.rows(), rows)

    def check_rentals_are_current(self):
        now = timezone.now()
        current = Booking.objects.select_related("current_revision")
        for state in ("handed_over", "partial_return", "confirmed", "preparing", "inspection"):
            booking = current.get(state=state)
            # A booking nobody collected lasts until closing, two hours after its return time.
            waiting = state in ("confirmed", "preparing")
            if state != "inspection":
                ends = booking.no_show_at if waiting else booking.current_revision.due_at
                self.assertGreater(ends, now)

    def test_a_stopped_run_is_finished_by_the_next_one(self):
        finish = demo_catalog.finish_item
        stopped = self.assertRaises(KeyboardInterrupt)
        with patch.object(demo_catalog, "finish_item") as step, stopped:
            step.side_effect = [None, None, KeyboardInterrupt]
            self.seed()
        # Stopped between the two pictures of one item, then inside a conversation.
        stopped = self.assertRaises(KeyboardInterrupt)
        with patch.object(demo_catalog, "finish_item") as step, stopped:
            step.side_effect = lambda editor, row, models: self.stop_after_first_picture(
                finish, editor, row, models
            )
            self.seed()
        stopped = self.assertRaises(KeyboardInterrupt)
        with patch.object(demo_story, "send_message") as step, stopped:
            step.side_effect = [None, KeyboardInterrupt]
            self.seed()
        self.assertFalse(Conversation.objects.exists())
        self.seed()
        self.check_catalog()
        for row in read_demo("catalog.json")["items"]:
            item = EquipmentModel.objects.get(slug=row["slug"])
            self.assertEqual(item.images.count(), len(row["images"]), row["slug"])
            self.assertEqual(item.accessories.count(), len(row["accessories"]), row["slug"])
        self.check_support()

    def stop_after_first_picture(self, finish, editor, row, models):
        if len(row["images"]) > 1:
            with patch.object(demo_catalog, "set_model_status", side_effect=KeyboardInterrupt):
                finish(editor, {**row, "images": row["images"][:1]}, models)
        finish(editor, row, models)

    def test_changes_made_by_hand_between_runs(self):
        self.seed()
        lian, finance, owner = (demo_account(name) for name in ("lian", "finance", "owner"))
        # The shop keeps what the team changed.
        item = EquipmentModel.objects.get(slug="celestron-c8")
        unlink_model_image(demo_account("catalog"), item.pk, 0)
        set_staff_grants(owner, demo_account("delivery").pk, [])
        User.objects.filter(pk=demo_account("delivery").pk).update(is_active=False)
        # The story replaces what the team finished.
        confirmed = Booking.objects.get(state="confirmed")
        change = preview_change(lian, confirmed.pk, 1, "cancel", {})
        commit_change(lian, confirmed.pk, change.pk, "by-hand")
        waiting = TopUpRequest.objects.get(state="submitted")
        reject_topup(finance, waiting.public_id, "Checked by hand.")
        self.seed()
        self.assertFalse(item.images.exists())
        self.assertEqual(StaffAccess.objects.get(user=demo_account("delivery")).grants, [])
        self.assertEqual(Booking.objects.filter(state="confirmed").count(), 1)
        self.assertEqual(TopUpRequest.objects.filter(state="submitted").count(), 1)
        self.check_money()
        # More decisions than the shop has jigsaws: each one is repaired first.
        for days in (10, 20, 30, 40):
            with at(timezone.now() + timedelta(days=days)):
                self.decide_the_claim(finance)
                self.assertNotIn("Skipped", self.seed())
                self.assertEqual(Dispute.objects.filter(resolved_at=None).count(), 1)
                self.check_money()

    def decide_the_claim(self, finance):
        dispute = Dispute.objects.select_related("revision").get(resolved_at=None)
        decide_settlement(
            finance,
            f"decision-{dispute.pk}",
            dispute.revision.case_id,
            expected_revision=dispute.revision.sequence,
            assessed_minor=2_500,
            rationale="The customer fits the base.",
            resolved_disputes=[dispute.pk],
        )
