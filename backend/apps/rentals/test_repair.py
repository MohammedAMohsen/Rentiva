from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.accounts.models import AuditEvent
from apps.wallet.ledger import reconcile_wallet
from apps.wallet.settlement_fixtures import inspected_booking
from apps.wallet.settlements import publish_settlement
from apps.wallet.test_fixtures import account

from .booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from .models import Allocation, Inspection, OperationalIssue, Unit, UnitRepair
from .returns import inspect_return
from .services import update_unit
from .test_capacity import make_model


@override_settings(DEMO_MODE=True)
class RepairTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("repair-owner")
        cls.owner.first_name, cls.owner.last_name = "Rental", "Customer"
        cls.owner.save()
        cls.finance = account("repair-finance", "finance")
        cls.ops = account("repair-ops", "operations")
        set_booking_gate(account("repair-manager", "settings.manage"), True)
        cls.model = make_model("repair-camera")
        cls.unit = Unit.objects.create(model=cls.model, asset_no="repair-unit")
        cls.wallet = fund_wallet(cls.owner, cls.finance, 10000)
        cls.booking, cls.allocation, cls.inspection = inspected_booking(
            cls.owner, cls.ops, cls.model, cls.unit
        )

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.ops)
        self.unit.refresh_from_db()
        self.url = f"/api/v1/staff/units/{self.unit.pk}/repairs/"

    def repair(self, note="New case fitted"):
        return self.client.post(self.url, {"note": note}, format="json")

    def correct(self, result, previous=None):
        previous = previous or self.inspection
        return inspect_return(
            self.ops, self.booking.booking_id, self.allocation.pk,
            {
                "result": result, "accessories": ["Case"], "condition": "Reviewed",
                "supersedes": previous.pk, "correction_reason": "Wrong word chosen",
            },
        )

    def state(self):
        self.unit.refresh_from_db()
        return self.unit.physical_state

    def test_the_unit_returns_and_the_customer_record_and_money_do_not_change(self):
        claim = publish_settlement(
            self.finance, uuid4().hex, booking_id=self.booking.booking_id,
            allocation_id=self.allocation.pk, expected_revision=0, reason="Cracked case",
            lines=[{"kind": "damaged", "amount_minor": 30, "rationale": "New case"}],
        )
        self.wallet.refresh_from_db()
        money = (self.wallet.available_minor, self.wallet.held_minor)
        entries = self.wallet.entries.count()
        version = self.unit.condition_version
        answer = self.repair()
        self.assertEqual(answer.status_code, 201, answer.data)
        self.assertEqual(answer.data["physical_state"], "ready")
        self.assertEqual(self.state(), Unit.State.READY)
        self.assertNotEqual(self.unit.condition_version, version)
        self.assertEqual(self.unit.latest_return_inspection_id, self.inspection.pk)
        self.inspection.refresh_from_db()
        self.assertEqual(self.inspection.result, Inspection.Result.DAMAGED)
        self.assertEqual(Inspection.objects.filter(kind="return").count(), 1)
        self.assertTrue(
            OperationalIssue.objects.filter(kind="damaged", closed_at__isnull=True).exists()
        )
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), money)
        self.assertEqual(self.wallet.entries.count(), entries)
        self.assertGreater(self.wallet.held_minor, 0)
        claim.case.refresh_from_db()
        self.assertEqual(claim.case.current_revision_id, claim.pk)
        reconcile_wallet(self.wallet.pk)
        row = self.client.get(self.url).data["results"][0]
        self.assertEqual(str(row["inspection_id"]), str(self.inspection.pk))
        self.assertEqual(row["note"], "New case fitted")
        self.assertTrue(AuditEvent.objects.filter(action="inventory.unit_repaired").exists())

    def test_correcting_the_old_record_after_a_repair_leaves_the_unit_alone(self):
        self.repair()
        second = self.correct("missing")
        self.assertEqual(self.state(), Unit.State.READY)
        # Broken again in the store: a correction to clear is not a second repair.
        update_unit(self.ops, self.unit.pk, {"physical_state": "maintenance"})
        self.correct("clear", second)
        self.assertEqual(self.state(), Unit.State.MAINTENANCE)

    def test_damage_found_after_an_unrelated_repair_takes_the_unit_out(self):
        clear = self.correct("clear")
        update_unit(self.ops, self.unit.pk, {"physical_state": "maintenance"})
        self.assertEqual(self.repair("Cleaned").status_code, 201)
        self.correct("damaged", clear)
        self.assertEqual(self.state(), Unit.State.MAINTENANCE)

    def test_a_correction_without_a_repair_still_decides_the_state(self):
        second = self.correct("missing")
        self.assertEqual(self.state(), Unit.State.MAINTENANCE)
        self.correct("clear", second)
        self.assertEqual(self.state(), Unit.State.READY)

    def test_the_plain_state_change_asks_for_the_repair(self):
        answer = self.client.patch(
            f"/api/v1/staff/units/{self.unit.pk}/", {"physical_state": "ready"}, format="json"
        )
        self.assertEqual(answer.status_code, 400)
        self.assertIn("repair", str(answer.data["physical_state"]))

    def test_refused_states(self):
        def refused(code):
            answer = self.repair()
            self.assertEqual((answer.status_code, answer.data.get("code")), (409, code))

        Unit.objects.filter(pk=self.unit.pk).update(physical_state="inspection")
        refused("inspection_required")
        Unit.objects.filter(pk=self.unit.pk).update(physical_state="ready")
        refused("unit_not_in_maintenance")
        Unit.objects.filter(pk=self.unit.pk).update(
            physical_state="retired", retired_at=timezone.now()
        )
        refused("unit_not_in_maintenance")
        Unit.objects.filter(pk=self.unit.pk).update(physical_state="maintenance", retired_at=None)
        # Sent to maintenance while it waits for its inspection.
        Unit.objects.filter(pk=self.unit.pk).update(latest_return_inspection=None)
        Inspection.objects.filter(kind="return").delete()
        refused("inspection_required")
        Allocation.objects.filter(pk=self.allocation.pk).update(active=True)
        refused("unit_out")
        self.assertFalse(UnitRepair.objects.exists())

    def test_permissions_and_a_written_note(self):
        for note in ("", "  "):
            self.assertEqual(self.repair(note).status_code, 400)
        for actor in (self.owner, self.finance):
            self.client.force_authenticate(actor)
            self.assertEqual(self.repair().status_code, 403)
            self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.state(), Unit.State.MAINTENANCE)

    def test_a_unit_sent_to_maintenance_by_hand_needs_no_inspection(self):
        spare = Unit.objects.create(
            model=self.model, asset_no="spare", physical_state=Unit.State.MAINTENANCE
        )
        answer = self.client.post(f"/api/v1/staff/units/{spare.pk}/repairs/", {"note": "Cleaned"})
        self.assertEqual(answer.status_code, 201, answer.data)
        self.assertIsNone(UnitRepair.objects.get().inspection_id)

    def test_the_repaired_unit_can_be_rented_again(self):
        self.repair()
        later = self.allocation.due_at + timedelta(days=7)
        with patch("django.utils.timezone.now", return_value=later):
            fund_wallet(self.owner, self.finance, 10000)
            revision, allocation, _ = inspected_booking(
                self.owner, self.ops, self.model, self.unit
            )
        self.assertEqual(allocation.unit_id, self.unit.pk)
        self.assertNotEqual(revision.booking_id, self.booking.booking_id)
