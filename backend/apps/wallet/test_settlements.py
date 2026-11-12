from datetime import datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.test import APITestCase

from apps.accounts.models import StaffAccess
from apps.notifications.models import Event
from apps.rentals.booking import BookingConflict
from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from apps.rentals.calendar import RentalCalendar
from apps.rentals.models import EmergencyClosure, ReturnRecord, Unit
from apps.rentals.test_capacity import make_model

from .ledger import MAX_MINOR, MoneyConflict, reconcile_wallet
from .models import (
    Dispute,
    DisputeReview,
    LedgerEntry,
    SettlementCase,
    SettlementDecision,
    SettlementRevision,
)
from .settlement_calculation import dispute_deadline, late_assessment
from .settlement_fixtures import inspected_booking
from .settlements import decide_settlement, dispute_settlement, publish_settlement
from .tasks import flag_settlement_review
from .test_fixtures import account


class SettlementTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("settlement-owner")
        cls.owner.first_name, cls.owner.last_name = "Rental", "Customer"
        cls.owner.save()
        cls.other = customer_fixture("settlement-other")
        cls.finance = account("settlement-finance", "finance")
        cls.ops = account("settlement-ops", "operations")
        cls.support = account("settlement-support", "support")
        cls.manager = account("settlement-manager", "settings.manage")
        cls.version = set_booking_gate(cls.manager, True)
        cls.model = make_model("settlement-camera")
        cls.model.prices.all().update(daily_minor=20, deposit_minor=100)
        cls.unit = Unit.objects.create(model=cls.model, asset_no="settlement-unit")
        cls.wallet = fund_wallet(cls.owner, cls.finance, 50)
        fund_wallet(cls.owner, cls.finance, 70)
        cls.booking, cls.allocation, cls.inspection = inspected_booking(
            cls.owner, cls.ops, cls.model, cls.unit
        )

    def setUp(self):
        cache.clear()

    def publish(self, amount=30, expected=0, **changes):
        values = dict(
            booking_id=self.booking.booking_id,
            allocation_id=self.allocation.pk,
            expected_revision=expected,
            reason="Reviewed repair estimate",
            lines=[
                {
                    "kind": "damaged",
                    "amount_minor": amount,
                    "rationale": "Repair cost, ordinary wear excluded",
                }
            ],
        )
        values.update(changes)
        return publish_settlement(self.finance, uuid4().hex, **values)

    def dispute(self, revision, amount=None):
        line = revision.lines.get()
        return dispute_settlement(
            self.owner,
            uuid4().hex,
            revision.case_id,
            expected_revision=revision.sequence,
            reason="Disagree with the repair cost",
            lines=[{"line_id": line.pk, "amount_minor": amount or line.amount_minor}],
        )

    def decide(self, revision, amount, *, key=None, disputes=None):
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=revision.deadline_exclusive_at
        ):
            return decide_settlement(
                self.finance,
                key or uuid4().hex,
                revision.case_id,
                expected_revision=revision.sequence,
                assessed_minor=amount,
                rationale="Human review of costs and all objections",
                resolved_disputes=disputes
                if disputes is not None
                else list(
                    Dispute.objects.filter(
                        revision__case=revision.case, resolved_at__isnull=True
                    ).values_list("pk", flat=True)
                ),
            )

    def test_a14_versions_sources_and_repeated_current_decision(self):
        first = self.publish()
        d1 = self.dispute(first)
        second = self.publish(70, 1)
        self.assertEqual((second.held_minor, second.independent_minor), (30, 40))
        self.assertEqual(second.previous_revision_id, first.pk)
        d2 = self.dispute(second)
        self.assertEqual(d1.revision_id, first.pk)
        self.assertTrue(DisputeReview.objects.filter(dispute=d1, reviewed_revision=second).exists())
        with self.assertRaises(BookingConflict) as error:
            self.decide(first, 30)
        self.assertEqual(error.exception.get_codes()["detail"], "settlement_revision_conflict")
        key = uuid4().hex
        decision = self.decide(second, 50, key=key, disputes=[d1.pk, d2.pk])
        self.assertEqual(self.decide(second, 50, key=key, disputes=[d1.pk, d2.pk]).pk, decision.pk)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (70, 0))
        second.case.independent.refresh_from_db()
        self.assertEqual(second.case.independent.amount_minor, 20)
        self.assertEqual(LedgerEntry.objects.filter(kind="settlement").count(), 1)
        self.assertEqual(Dispute.objects.filter(resolved_at__isnull=False).count(), 2)
        self.assertEqual(SettlementRevision.objects.count(), 2)
        self.assertEqual(Event.objects.filter(kind="settlement.published").count(), 2)
        reconcile_wallet(self.wallet.pk)

    def test_partial_dispute_releases_only_the_uncontested_portion(self):
        revision = self.publish(80)
        self.dispute(revision, 30)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (70, 30))
        self.decide(revision, 20)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (80, 0))
        reconcile_wallet(self.wallet.pk)

    def test_reduced_claim_refunds_prior_collection_to_its_sources(self):
        first = self.publish(80)
        self.decide(first, 60)
        second = self.publish(20, 1)
        self.decide(second, 20)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (80, 0))
        refund = LedgerEntry.objects.get(kind="settlement_refund")
        self.assertEqual(refund.delta_available, 40)
        self.assertTrue(
            all(
                row.original_allocation.entry.kind == "settlement"
                for row in refund.allocations.select_related("original_allocation__entry")
            )
        )
        reconcile_wallet(self.wallet.pk)

    def test_publication_is_atomic_when_notification_fails(self):
        with patch("apps.wallet.settlements.record_result", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.publish()
        self.assertFalse(SettlementCase.objects.exists())
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_minor, 100)
        reconcile_wallet(self.wallet.pk)

    def test_topup_preserves_headroom_for_a_later_settlement_refund(self):
        first = self.publish()
        self.decide(first, 30)
        with self.assertRaises(MoneyConflict):
            fund_wallet(self.owner, self.finance, MAX_MINOR - 70)
        fund_wallet(self.owner, self.finance, MAX_MINOR - 100)
        second = self.publish(0, 1, lines=[])
        self.decide(second, 0)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.available_minor, MAX_MINOR)
        reconcile_wallet(self.wallet.pk)

    def test_deadline_timer_never_decides_or_charges(self):
        revision = self.publish()
        with self.assertRaises(BookingConflict):
            decide_settlement(
                self.finance,
                "too-early",
                revision.case_id,
                expected_revision=1,
                assessed_minor=30,
                rationale="Review",
                resolved_disputes=[],
            )
        with patch("apps.wallet.tasks.timezone.now", return_value=revision.deadline_exclusive_at):
            flag_settlement_review(str(revision.case_id))
            flag_settlement_review(str(revision.case_id))
        revision.refresh_from_db()
        self.assertTrue(revision.review_due)
        self.assertFalse(SettlementDecision.objects.exists())
        self.assertFalse(LedgerEntry.objects.filter(kind="settlement").exists())

    def test_deadline_accepts_after_hours_but_rejects_exact_exclusive_boundary(self):
        revision = self.publish()
        with patch(
            "apps.wallet.settlements.timezone.now",
            return_value=revision.deadline_exclusive_at - timedelta(microseconds=1),
        ):
            self.dispute(revision)
        Dispute.objects.all().update(resolved_at=None)
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=revision.deadline_exclusive_at
        ):
            with self.assertRaises(BookingConflict) as error:
                self.dispute(revision)
        self.assertEqual(error.exception.get_codes()["detail"], "dispute_window_closed")

    def test_calendar_saves_third_workday_end_with_holiday(self):
        calendar = RentalCalendar.from_configuration(self.version.configuration)
        monday = datetime(2026, 11, 16, 23, tzinfo=calendar.zone)
        day, deadline, zone = dispute_deadline(self.version, monday)
        self.assertEqual(day.isoformat(), "2026-11-22")
        self.assertEqual(deadline.astimezone(calendar.zone).hour, 0)
        self.assertEqual(deadline.astimezone(calendar.zone).date().isoformat(), "2026-11-23")
        self.assertEqual(zone, "Asia/Gaza")

    def test_late_boundaries_and_union_of_emergency_closures(self):
        returned = ReturnRecord.objects.get(allocation=self.allocation)
        due = returned.due_at
        for duration, expected in [
            (timedelta(hours=1), 0),
            (timedelta(hours=1, microseconds=1), 20),
            (timedelta(hours=25), 20),
            (timedelta(hours=25, microseconds=1), 40),
        ]:
            returned.returned_at = due + duration
            amount, _ = late_assessment(self.allocation, returned)
            self.assertEqual(amount, expected)
        for start, end in [(30, 150), (60, 180)]:
            EmergencyClosure.objects.create(
                actor=self.ops,
                reason="Emergency",
                period=DateTimeTZRange(
                    due + timedelta(minutes=start), due + timedelta(minutes=end)
                ),
            )
        returned.returned_at = due + timedelta(hours=3, minutes=30)
        self.assertEqual(late_assessment(self.allocation, returned)[0], 0)
        returned.returned_at += timedelta(microseconds=1)
        self.assertEqual(late_assessment(self.allocation, returned)[0], 20)

    def test_isolation_roles_and_revocation(self):
        revision = self.publish()
        path = f"/api/v1/settlements/{revision.case_id}/"
        self.assertEqual(self.client.get(path).status_code, 401)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/api/v1/settlements/").data["count"], 0)
        for actor in (self.owner, self.other, self.ops, self.support, self.manager):
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get("/api/v1/staff/settlements/").status_code, 403)
        self.client.force_authenticate(self.owner)
        detail = self.client.get(path)
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertNotIn("Private shelf note", str(detail.data))
        self.client.force_authenticate(self.finance)
        self.assertEqual(self.client.get("/api/v1/staff/settlements/").status_code, 200)
        StaffAccess.objects.filter(user=self.finance).update(grants=[])
        self.assertEqual(self.client.get("/api/v1/staff/settlements/").status_code, 403)
        with self.assertRaises(PermissionDenied):
            self.publish(70, 1)

    def test_open_ancestral_disputes_need_explicit_human_resolution(self):
        first = self.publish()
        self.dispute(first)
        second = self.publish(70, 1)
        with self.assertRaises(ValidationError):
            self.decide(second, 50, disputes=[])
        self.assertFalse(SettlementDecision.objects.exists())

    def test_a14_released_funds_spent_on_another_booking_stay_spent(self):
        from apps.rentals.booking import confirm_booking
        from apps.rentals.booking_fixtures import next_rental_day
        from apps.rentals.quotes import create_phone_quote

        first = self.publish()
        self.dispute(first)
        model = make_model("spent-release")
        model.prices.all().update(daily_minor=70, deposit_minor=0)
        Unit.objects.create(model=model, asset_no="spent-release")
        day = next_rental_day()
        quote = create_phone_quote(
            self.ops,
            self.owner.pk,
            day,
            day,
            [{"model": model.slug, "quantity": 1}],
            {"kind": "personal"},
        )
        confirm_booking(self.owner, quote.public_id, quote.revision, "spend-release")
        second = self.publish(70, 1)
        self.assertEqual((second.held_minor, second.independent_minor), (30, 40))
        self.decide(second, 50)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (0, 0))
        reconcile_wallet(self.wallet.pk)

    def test_api_publish_revise_history_dispute_and_decide(self):
        self.client.force_authenticate(self.finance)
        values = dict(
            booking_id=str(self.booking.booking_id),
            allocation_id=self.allocation.pk,
            expected_revision=0,
            reason="Repair estimate",
            lines=[{"kind": "damaged", "amount_minor": "30", "rationale": "Repair cost"}],
        )
        first = self.client.post(
            "/api/v1/staff/settlements/", values, format="json", HTTP_IDEMPOTENCY_KEY="api-publish"
        )
        self.assertEqual(first.status_code, 201, first.data)
        case_id = first.data["case_id"]
        self.assertEqual(first.data["current_held_minor"], "30")
        values["expected_revision"] = 1
        values["lines"][0]["amount_minor"] = "70"
        second = self.client.post(
            f"/api/v1/staff/settlements/{case_id}/revise/",
            values,
            format="json",
            HTTP_IDEMPOTENCY_KEY="api-revise",
        )
        self.assertEqual(second.status_code, 201, second.data)
        self.client.force_authenticate(self.owner)
        history = self.client.get(f"/api/v1/settlements/{case_id}/revisions/")
        self.assertEqual(history.data["count"], 2)
        old = self.client.get(f"/api/v1/settlements/{case_id}/revisions/{first.data['id']}/")
        self.assertEqual(old.status_code, 200, old.data)
        self.assertEqual(old.data["current_revision"], second.data["id"])
        disputed = self.client.post(
            f"/api/v1/settlements/{case_id}/disputes/",
            {
                "expected_revision": 2,
                "reason": "Repair disputed",
                "lines": [{"line_id": second.data["lines"][0]["id"], "amount_minor": "70"}],
            },
            format="json",
            HTTP_IDEMPOTENCY_KEY="api-dispute",
        )
        self.assertEqual(disputed.status_code, 201, disputed.data)
        self.client.force_authenticate(self.finance)
        revision = SettlementRevision.objects.get(pk=second.data["id"])
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=revision.deadline_exclusive_at
        ):
            decided = self.client.post(
                f"/api/v1/staff/settlements/{case_id}/decide/",
                {
                    "expected_revision": 2,
                    "assessed_minor": "50",
                    "rationale": "Human decision",
                    "resolved_disputes": [disputed.data["id"]],
                },
                format="json",
                HTTP_IDEMPOTENCY_KEY="api-decide",
            )
        self.assertEqual(decided.status_code, 200, decided.data)
        self.client.force_authenticate(self.owner)
        detail = self.client.get(f"/api/v1/settlements/{case_id}/")
        self.assertEqual(detail.data["current_held_minor"], "0")
        self.assertEqual(detail.data["collected_minor"], "30")
        self.assertEqual(detail.data["independent"]["amount_minor"], "20")

    def test_api_invalid_values_and_current_permission_on_replay(self):
        self.client.force_authenticate(self.finance)
        base = dict(
            booking_id=str(self.booking.booking_id),
            allocation_id=self.allocation.pk,
            expected_revision=0,
            reason="Estimate",
            lines=[],
        )
        for changed in (
            {"allocation_id": 2**80},
            {"expected_revision": 2**80},
            {"lines": [{"kind": "late", "amount_minor": "1", "rationale": "Fake"}]},
        ):
            response = self.client.post(
                "/api/v1/staff/settlements/",
                dict(base, **changed),
                format="json",
                HTTP_IDEMPOTENCY_KEY=uuid4().hex,
            )
            self.assertEqual(response.status_code, 400, response.data)

    def test_list_and_detail_have_bounded_query_counts(self):
        revision = self.publish()
        self.client.force_authenticate(self.owner)
        with self.assertNumQueries(2):
            response = self.client.get("/api/v1/settlements/")
            self.assertEqual(response.status_code, 200)
        with self.assertNumQueries(4):
            response = self.client.get(f"/api/v1/settlements/{revision.case_id}/")
            self.assertEqual(response.status_code, 200, response.data)
