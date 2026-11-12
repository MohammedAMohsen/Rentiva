from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.http import Http404
from django.test import TestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.files.models import FileObject
from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import (
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from apps.rentals.inspection_photos import cleanup_inspection_photo
from apps.rentals.models import Allocation, Inspection, InspectionPhoto, Unit
from apps.rentals.operations import prepare_booking
from apps.rentals.pickup import handover_booking, issue_pickup_code
from apps.rentals.quotes import create_phone_quote
from apps.rentals.returns import inspect_return, receive_unit
from apps.rentals.test_capacity import make_model

from .ledger import reconcile_wallet
from .models import FundAllocation, SettlementCase, SettlementDecision, SettlementRevision
from .settlement_fixtures import inspected_booking
from .settlements import decide_settlement, dispute_settlement, publish_settlement
from .tasks import scan_settlement_deadlines
from .test_fixtures import account


class SettlementIndependentReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("review08-owner")
        cls.owner.first_name, cls.owner.last_name = "Review", "Customer"
        cls.owner.save()
        cls.finance = account("review08-finance", "finance")
        cls.ops = account("review08-ops", "operations")
        cls.manager = account("review08-manager", "settings.manage")
        cls.version = set_booking_gate(cls.manager, True)
        cls.model = make_model("review08-camera")
        cls.model.prices.all().update(daily_minor=20, deposit_minor=100)
        cls.unit = Unit.objects.create(model=cls.model, asset_no="review08-unit")
        fund_wallet(cls.owner, cls.finance, 120)
        cls.booking, cls.allocation, cls.inspection = inspected_booking(
            cls.owner, cls.ops, cls.model, cls.unit
        )

    def publish(self, amount=140):
        return publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=self.booking.booking_id,
            allocation_id=self.allocation.pk,
            expected_revision=0,
            reason="Reviewed cost",
            lines=[{"kind": "damaged", "amount_minor": amount, "rationale": "Repair estimate"}],
        )

    def test_open_independent_claim_preserves_inspection_evidence(self):
        revision = self.publish()
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=revision.deadline_exclusive_at
        ):
            decide_settlement(
                self.finance,
                uuid4().hex,
                revision.case_id,
                expected_revision=1,
                assessed_minor=140,
                rationale="Human review",
                resolved_disputes=[],
            )
        revision.case.independent.refresh_from_db()
        self.assertEqual(revision.case.independent.amount_minor, 40)
        self.assertEqual(revision.case.independent.state, "due")
        corrected_at = revision.deadline_exclusive_at + timedelta(days=1)
        with patch("apps.rentals.returns.timezone.now", return_value=corrected_at):
            inspect_return(
                self.ops,
                self.booking.booking_id,
                self.allocation.pk,
                {
                    "result": "clear",
                    "accessories": ["Case"],
                    "condition": "Repaired",
                    "supersedes": self.inspection.pk,
                    "correction_reason": "Repair complete",
                },
            )
        item = FileObject.objects.create(
            owner=self.ops,
            purpose="inspection_photo",
            state="ready",
            storage_key=f"review/{uuid4().hex}.png",
            source_key=f"review/{uuid4().hex}.raw",
            expires_at=timezone.now() - timedelta(days=1),
        )
        photo = InspectionPhoto.objects.create(
            booking_id=self.booking.booking_id,
            inspection=self.inspection,
            file=item,
        )
        revision.lines.get().evidence.add(photo)
        with patch(
            "apps.rentals.inspection_photos.timezone.now",
            return_value=corrected_at + timedelta(days=31),
        ):
            self.assertFalse(cleanup_inspection_photo(item.pk))
        item.refresh_from_db()
        self.assertEqual(item.state, "ready")

    def test_decided_cases_do_not_starve_deadline_scanner(self):
        now = timezone.now()
        for index in range(101):
            allocation = Allocation.objects.create(
                demand=self.allocation.demand,
                slot=self.allocation.slot,
                unit=self.unit,
                period=self.allocation.period,
                active=False,
            )
            case = SettlementCase.objects.create(
                booking_id=self.booking.booking_id,
                allocation=allocation,
            )
            revision = SettlementRevision.objects.create(
                case=case,
                sequence=1,
                inspection=self.inspection,
                calendar=self.version,
                actor=self.finance,
                reason="Review",
                published_at=now - timedelta(days=10),
                deadline_exclusive_at=now - timedelta(days=2) + timedelta(seconds=index),
                deadline_local_date=now.date() - timedelta(days=3),
                timezone="Asia/Gaza",
                total_minor=0,
                held_minor=0,
                independent_minor=0,
            )
            case.current_revision = revision
            case.save(update_fields=["current_revision"])
            if index < 100:
                SettlementDecision.objects.create(
                    revision=revision,
                    actor=self.finance,
                    assessed_minor=0,
                    rationale="Reviewed",
                    decided_at=now - timedelta(days=1),
                )
        scan_settlement_deadlines()
        revision.refresh_from_db()
        self.assertTrue(revision.review_due)

    def test_finance_can_review_ancestral_dispute_and_history_with_role_isolation(self):
        first = self.publish(30)
        dispute = dispute_settlement(
            self.owner,
            uuid4().hex,
            first.case_id,
            expected_revision=1,
            lines=[{"line_id": first.lines.get().pk, "amount_minor": 30}],
            reason="The original crack was present before handover",
        )
        second = publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=self.booking.booking_id,
            allocation_id=self.allocation.pk,
            expected_revision=1,
            reason="Updated repair estimate",
            lines=[{"kind": "damaged", "amount_minor": 70, "rationale": "Revised repair"}],
        )
        client = APIClient()
        client.force_authenticate(self.finance)
        base = f"/api/v1/staff/settlements/{first.case_id}/"
        history = client.get(f"{base}revisions/")
        self.assertEqual(history.status_code, 200, history.data)
        self.assertEqual(history.data["count"], 2)
        original = client.get(f"{base}revisions/{first.pk}/")
        self.assertEqual(original.status_code, 200, original.data)
        self.assertEqual(original.data["disputes"][0]["reason"], dispute.reason)
        current = client.get(base)
        self.assertEqual(current.status_code, 200, current.data)
        self.assertEqual(current.data["id"], str(second.pk))
        self.assertIn(dispute.reason, str(current.data["dispute_reviews"]))
        self.assertNotIn("Private shelf note", str(original.data))
        for actor in (self.owner, self.ops, self.manager):
            client.force_authenticate(actor)
            self.assertEqual(client.get(f"{base}revisions/").status_code, 403)
            self.assertEqual(client.get(f"{base}revisions/{first.pk}/").status_code, 403)

    def test_partial_return_settlement_cannot_spend_another_units_deposit(self):
        wallet = fund_wallet(self.owner, self.finance, 240)
        units = [
            Unit.objects.create(model=self.model, asset_no=f"review08-partial-{index}")
            for index in range(2)
        ]
        day = next_rental_day()
        quote = create_phone_quote(
            self.ops,
            self.owner.pk,
            day,
            day,
            [{"model": self.model.slug, "quantity": 2}],
            {"kind": "personal"},
        )
        booked, _ = confirm_booking(self.owner, quote.public_id, quote.revision, uuid4().hex)
        slots = list(booked.lines.get().pricesegment_set.order_by("slot_id"))
        with patch("apps.rentals.pickup.timezone.now", return_value=booked.pickup_at):
            prepared = prepare_booking(
                self.ops,
                booked.booking_id,
                1,
                {
                    row.slot_id: {"unit_id": unit.pk, "accessories": ["Case"], "condition": "Good"}
                    for row, unit in zip(slots, units, strict=True)
                },
            )
            pickup = issue_pickup_code(self.owner, booked.booking_id, 1, prepared.prepared_at, True)
            handover_booking(
                self.ops,
                booked.booking_id,
                1,
                pickup["code"],
                booked.agreement["contact"]["name"],
                False,
            )
        returned = Allocation.objects.get(demand__booking_id=booked.booking_id, unit=units[0])
        with patch(
            "apps.rentals.returns.timezone.now", return_value=booked.due_at + timedelta(minutes=61)
        ):
            receive_unit(self.ops, booked.booking_id, returned.pk)
            inspect_return(
                self.ops,
                booked.booking_id,
                returned.pk,
                {"result": "clear", "condition": "Good", "accessories": ["Case"]},
            )
        revision = publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=booked.booking_id,
            allocation_id=returned.pk,
            expected_revision=0,
            reason="Late return",
            lines=[],
        )
        self.assertEqual((revision.total_minor, revision.held_minor), (20, 20))
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (80, 220))
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=revision.deadline_exclusive_at
        ):
            decide_settlement(
                self.finance,
                uuid4().hex,
                revision.case_id,
                expected_revision=1,
                assessed_minor=20,
                rationale="Verified delay",
                resolved_disputes=[],
            )
        wallet.refresh_from_db()
        self.assertEqual((wallet.available_minor, wallet.held_minor), (80, 200))
        self.assertFalse(
            FundAllocation.objects.filter(
                original_allocation__segment__slot_id=slots[1].slot_id,
            ).exists()
        )
        reconcile_wallet(wallet.pk)

    def test_repair_clearance_does_not_prevent_revised_repair_cost(self):
        first = self.publish(30)
        inspected = inspect_return(
            self.ops,
            self.booking.booking_id,
            self.allocation.pk,
            {
                "result": "clear",
                "accessories": ["Case"],
                "condition": "Repaired",
                "supersedes": self.inspection.pk,
                "correction_reason": "Repair complete",
            },
        )
        self.assertEqual(inspected.result, "clear")
        self.unit.refresh_from_db()
        self.assertEqual(self.unit.physical_state, "ready")
        second = publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=self.booking.booking_id,
            allocation_id=self.allocation.pk,
            expected_revision=1,
            inspection_id=self.inspection.pk,
            reason="Actual repair invoice after physical repair",
            lines=[{"kind": "damaged", "amount_minor": 70, "rationale": "Actual repair cost"}],
        )
        self.assertEqual(second.total_minor, 70)
        self.assertEqual(second.previous_revision_id, first.pk)
        self.assertEqual(second.lines.get().facts["inspection_id"], str(self.inspection.pk))

    def test_damage_claim_without_any_damage_record_is_refused(self):
        Inspection.objects.filter(pk=self.inspection.pk).update(result="clear", condition="Good")
        with self.assertRaises(ValidationError):
            self.publish(30)
        self.assertFalse(SettlementCase.objects.exists())

    def test_claim_cannot_select_another_allocations_inspection(self):
        foreign_allocation = Allocation.objects.create(
            demand=self.allocation.demand,
            slot=self.allocation.slot,
            unit=self.unit,
            period=self.allocation.period,
            active=False,
        )
        foreign = Inspection.objects.create(
            allocation=foreign_allocation,
            actor=self.ops,
            kind="return",
            result="damaged",
            recorded_at=timezone.now(),
            accessories=["Case"],
            condition="Foreign damage",
        )
        with self.assertRaises(Http404):
            publish_settlement(
                self.finance,
                uuid4().hex,
                booking_id=self.booking.booking_id,
                allocation_id=self.allocation.pk,
                expected_revision=0,
                inspection_id=foreign.pk,
                reason="Repair estimate",
                lines=[{"kind": "damaged", "amount_minor": 30, "rationale": "Repair cost"}],
            )
        self.assertFalse(SettlementCase.objects.exists())
