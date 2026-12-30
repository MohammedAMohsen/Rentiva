import json
import re
from hashlib import sha256

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.access import lock_access, refuse_own_account
from apps.accounts.operating import lock_operating_state
from apps.files.models import FileObject
from apps.files.storage import private_storage
from apps.notifications.services import record_result
from apps.rentals.booking import BOOKING_KEY_PATTERN, BookingConflict
from apps.rentals.models import Allocation, Booking, Inspection, InspectionPhoto, ReturnRecord
from apps.rentals.operations import latest_inspections

from .ledger import MAX_MINOR, Wallet
from .models import (
    Dispute,
    DisputeReview,
    IndependentSettlement,
    SettlementCase,
    SettlementDecision,
    SettlementLine,
    SettlementOperation,
    SettlementRevision,
)
from .settlement_calculation import dispute_deadline, late_assessment
from .settlement_money import (
    deposit_total,
    move_deposit,
    net_collected,
    refund_collected,
    remaining_deposit,
)


def _attempt(actor, action, key, values, *, owner_id=None):
    if not isinstance(key, str) or not re.fullmatch(BOOKING_KEY_PATTERN, key):
        raise ValidationError(
            {"Idempotency-Key": "Use 1–128 letters, digits, underscores or hyphens."}
        )
    digest = sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()
    operation, _ = SettlementOperation.objects.get_or_create(
        actor=actor, action=action, key=key, defaults={"digest": digest}
    )
    operation = SettlementOperation.objects.select_for_update().get(pk=operation.pk)
    if operation.digest != digest:
        raise BookingConflict("idempotency_conflict", "This key belongs to different inputs.")
    lock_access(
        actor, "finance" if action in ("publish", "decide") else None,
        owners=[owner_id] if owner_id else [],
    )
    return operation


def _current(case, expected):
    current = case.current_revision
    if (current.sequence if current else 0) != expected:
        raise BookingConflict("settlement_revision_conflict", "Review the current settlement.")
    return current


def _complete(operation, result):
    operation.result_ref = result.pk
    operation.save(update_fields=["result_ref"])
    return result


@transaction.atomic
def settlement_result(actor, key, action):
    if action not in ("publish", "dispute", "decide"):
        raise ValidationError({"action": "Choose publish, dispute or decide."})
    lock_access(actor, "finance" if action in ("publish", "decide") else None)
    operation = get_object_or_404(
        SettlementOperation, actor=actor, action=action, key=key, result_ref__isnull=False
    )
    if action == "publish":
        revision = get_object_or_404(SettlementRevision, pk=operation.result_ref)
    elif action == "dispute":
        dispute = get_object_or_404(
            Dispute, pk=operation.result_ref, revision__case__booking__customer=actor
        )
        revision = dispute.revision
    else:
        revision = get_object_or_404(SettlementDecision, pk=operation.result_ref).revision
    return {
        "action": action,
        "result_ref": operation.result_ref,
        "case_id": revision.case_id,
        "revision_id": revision.pk,
    }


def _independent(case, revision, amount, state):
    existing = IndependentSettlement.objects.filter(case=case).first()
    if existing:
        existing.current_assessment_revision = revision
        existing.amount_minor = amount
        existing.state = state if amount else "closed"
        existing.save(update_fields=["current_assessment_revision", "amount_minor", "state"])
    elif amount:
        IndependentSettlement.objects.create(
            case=case,
            originating_revision=revision,
            current_assessment_revision=revision,
            amount_minor=amount,
            state=state,
        )


def _manual_lines(allocation, inspection, values):
    lines = []
    kinds = set()
    for row in values:
        kind, amount = row["kind"], row["amount_minor"]
        if kind not in (SettlementLine.Kind.DAMAGED, SettlementLine.Kind.MISSING) or kind in kinds:
            raise ValidationError({"lines": "Use one damage or missing-item line per kind."})
        kinds.add(kind)
        if type(amount) is not int or not 0 < amount <= MAX_MINOR or not row["rationale"].strip():
            raise ValidationError(
                {"lines": "Provide a positive amount and its cost justification."}
            )
        if inspection.result == Inspection.Result.CLEAR:
            raise ValidationError({"lines": "A clear inspection cannot support damage or loss."})
        identifiers = row.get("evidence", [])
        photos = list(
            InspectionPhoto.objects.select_related("file").filter(
                inspection__allocation=allocation,
                file__public_id__in=identifiers,
                file__state=FileObject.State.READY,
                file__purpose=FileObject.Purpose.INSPECTION_PHOTO,
            )
        )
        if len(photos) != len(set(identifiers)) or len(identifiers) != len(set(identifiers)):
            raise ValidationError({"evidence": "Choose ready photos from this allocation."})
        if any(not private_storage().exists(photo.file.storage_key) for photo in photos):
            raise ValidationError({"evidence": "The evidence is unavailable."})
        lines.append(
            (
                kind,
                amount,
                row["rationale"],
                {
                    "inspection_id": str(inspection.pk),
                    "condition": inspection.condition,
                    "accessories": inspection.accessories,
                    "recorded_at": inspection.recorded_at.isoformat(),
                },
                photos,
            )
        )
    return lines


def _returned_unit(booking, allocation_id, inspection_id):
    """Load the returned unit with the inspection that supports this claim."""
    allocation = get_object_or_404(
        Allocation.objects.select_related("slot", "demand__booking__current_revision"),
        pk=allocation_id,
        demand__booking=booking,
        handed_over_at__isnull=False,
    )
    returned = get_object_or_404(ReturnRecord, allocation=allocation)
    inspection = latest_inspections([allocation.pk], Inspection.Kind.RETURN).get(allocation.pk)
    if inspection is None:
        raise ValidationError({"inspection": "Inspect the returned unit before publication."})
    if inspection_id is not None:
        # Repair can restore readiness while its original damage still needs financial review.
        inspection = get_object_or_404(
            Inspection, pk=inspection_id, allocation=allocation, kind=Inspection.Kind.RETURN
        )
    return allocation, returned, inspection


def _claim_rows(allocation, returned, inspection, lines):
    rows = _manual_lines(allocation, inspection, lines)
    late, facts = late_assessment(allocation, returned)
    if late:
        rows.append((SettlementLine.Kind.LATE, late, "Saved daily rate after grace.", facts, []))
    total = sum(row[1] for row in rows)
    if total > MAX_MINOR:
        raise ValidationError({"lines": "The total exceeds the supported amount."})
    return rows, total


def _save_lines(revision, rows):
    for kind, amount, rationale, facts, photos in rows:
        line = SettlementLine.objects.create(
            revision=revision,
            kind=kind,
            amount_minor=amount,
            rationale=rationale,
            facts=facts,
        )
        line.evidence.set(photos)


@transaction.atomic
def publish_settlement(
    actor, key, *, booking_id, allocation_id, expected_revision, reason, lines, inspection_id=None
):
    values = dict(
        booking_id=booking_id,
        allocation_id=allocation_id,
        expected_revision=expected_revision,
        reason=reason,
        lines=lines,
        inspection_id=inspection_id,
    )
    owner_id = Booking.objects.filter(pk=booking_id).values_list("customer_id", flat=True).first()
    operation = _attempt(actor, "publish", key, values, owner_id=owner_id)
    refuse_own_account(actor, owner_id)
    if operation.result_ref:
        return SettlementRevision.objects.get(pk=operation.result_ref)
    calendar_version = lock_operating_state(require_open=False)
    if calendar_version is None:
        raise ValidationError({"calendar": "Headquarters calendar is unavailable."})
    booking = get_object_or_404(
        Booking.objects.select_for_update(of=("self",)).select_related("current_revision"),
        pk=booking_id,
    )
    allocation, returned, inspection = _returned_unit(booking, allocation_id, inspection_id)
    if not reason.strip():
        raise ValidationError({"reason": "Explain this assessment."})
    case, _ = SettlementCase.objects.get_or_create(booking=booking, allocation=allocation)
    previous = _current(case, expected_revision)
    now = timezone.now()
    local_day, deadline, zone = dispute_deadline(calendar_version, now)
    rows, total = _claim_rows(allocation, returned, inspection, lines)
    wallet = Wallet.objects.select_for_update().filter(owner_id=booking.customer_id).first()
    available_hold = deposit_total(remaining_deposit(case, wallet))
    collected = net_collected(case)
    kept = min(available_hold, max(0, total - collected))
    independent = max(0, total - collected - kept)
    revision = SettlementRevision.objects.create(
        case=case,
        sequence=expected_revision + 1,
        previous_revision=previous,
        inspection=inspection,
        calendar=calendar_version,
        actor=actor,
        reason=reason,
        published_at=now,
        deadline_exclusive_at=deadline,
        deadline_local_date=local_day,
        timezone=zone,
        total_minor=total,
        held_minor=kept,
        independent_minor=independent,
    )
    _save_lines(revision, rows)
    move_deposit(case, wallet, actor, revision, available_hold - kept)
    _independent(case, revision, independent, "under_review")
    for dispute in Dispute.objects.filter(revision__case=case, resolved_at__isnull=True):
        DisputeReview.objects.get_or_create(dispute=dispute, reviewed_revision=revision)
    case.current_revision = revision
    case.save(update_fields=["current_revision"])
    record_result("settlement.published", case.pk, booking.customer_id, occurrence_ref=revision.pk)
    return _complete(operation, revision)


def _lock_case(actor, case_id, *, owner=False):
    scope = SettlementCase.objects.filter(pk=case_id)
    if owner:
        scope = scope.filter(booking__customer=actor)
    case = get_object_or_404(scope.select_related("allocation", "booking"))
    Booking.objects.select_for_update().get(pk=case.booking_id)
    case.refresh_from_db()
    return case


@transaction.atomic
def dispute_settlement(actor, key, case_id, *, expected_revision, lines, reason):
    operation = _attempt(
        actor,
        "dispute",
        key,
        dict(
            case_id=case_id,
            expected_revision=expected_revision,
            lines=lines,
            reason=reason,
        ),
    )
    case = _lock_case(actor, case_id, owner=True)
    if operation.result_ref:
        return Dispute.objects.get(pk=operation.result_ref)
    revision = _current(case, expected_revision)
    now = timezone.now()
    if revision is None or now >= revision.deadline_exclusive_at:
        raise BookingConflict("dispute_window_closed", "The dispute window has closed.")
    if SettlementDecision.objects.filter(revision=revision).exists():
        raise BookingConflict("settlement_decided", "A decision already exists.")
    if Dispute.objects.filter(revision=revision).exists():
        raise BookingConflict("dispute_exists", "This revision already has a recorded dispute.")
    allowed = {str(row.pk): row.amount_minor for row in revision.lines.all()}
    seen, total = set(), 0
    for row in lines:
        line_id, amount = str(row["line_id"]), row["amount_minor"]
        if line_id in seen or type(amount) is not int or not 0 < amount <= allowed.get(line_id, 0):
            raise ValidationError({"lines": "Choose current lines and their disputed amounts."})
        seen.add(line_id)
        total += amount
    if not total or not reason.strip():
        raise ValidationError({"reason": "Specify disputed lines and explain the dispute."})
    dispute = Dispute.objects.create(
        revision=revision,
        amount_minor=total,
        lines=[
            {"line_id": str(row["line_id"]), "amount_minor": str(row["amount_minor"])}
            for row in lines
        ],
        reason=reason,
        created_at=now,
    )
    DisputeReview.objects.create(dispute=dispute, reviewed_revision=revision)
    wallet = Wallet.objects.select_for_update().filter(owner_id=actor.pk).first()
    held = deposit_total(remaining_deposit(case, wallet))
    move_deposit(case, wallet, actor, revision, max(0, held - total), reference=dispute.pk)
    if hasattr(case, "independent") and case.independent.amount_minor:
        _independent(case, revision, case.independent.amount_minor, "disputed")
    record_result("settlement.disputed", case.pk, actor.pk, occurrence_ref=dispute.pk)
    return _complete(operation, dispute)


@transaction.atomic
def decide_settlement(
    actor, key, case_id, *, expected_revision, assessed_minor, rationale, resolved_disputes
):
    values = dict(
        case_id=case_id,
        expected_revision=expected_revision,
        assessed_minor=assessed_minor,
        rationale=rationale,
        resolved_disputes=resolved_disputes,
    )
    operation = _attempt(actor, "decide", key, values)
    case = _lock_case(actor, case_id)
    refuse_own_account(actor, case.booking.customer_id)
    if operation.result_ref:
        return SettlementDecision.objects.get(pk=operation.result_ref)
    revision = _current(case, expected_revision)
    if revision is None or timezone.now() < revision.deadline_exclusive_at:
        raise BookingConflict("dispute_window_open", "Wait until the current window closes.")
    if SettlementDecision.objects.filter(revision=revision).exists():
        raise BookingConflict("settlement_decided", "Recover the original decision with its key.")
    disputes = list(Dispute.objects.filter(revision__case=case, resolved_at__isnull=True))
    if {str(row.pk) for row in disputes} != {str(value) for value in resolved_disputes}:
        raise ValidationError(
            {"resolved_disputes": "Review every open current or earlier dispute."}
        )
    if (
        type(assessed_minor) is not int
        or not 0 <= assessed_minor <= revision.total_minor
        or not rationale.strip()
    ):
        raise ValidationError(
            {"assessed_minor": "Record an amount within the claim and its reason."}
        )
    now = timezone.now()
    decision = SettlementDecision.objects.create(
        revision=revision,
        actor=actor,
        assessed_minor=assessed_minor,
        rationale=rationale,
        decided_at=now,
    )
    wallet = Wallet.objects.select_for_update().filter(owner_id=case.booking.customer_id).first()
    collected = net_collected(case)
    if collected > assessed_minor:
        refund_collected(case, wallet, actor, revision, decision, collected - assessed_minor)
        collected = assessed_minor
    held = deposit_total(remaining_deposit(case, wallet))
    charge = min(held, max(0, assessed_minor - collected))
    move_deposit(case, wallet, actor, revision, charge, decision=decision, charge=True)
    move_deposit(case, wallet, actor, revision, held - charge, decision=decision)
    _independent(case, revision, max(0, assessed_minor - collected - charge), "due")
    for dispute in disputes:
        review, _ = DisputeReview.objects.get_or_create(dispute=dispute, reviewed_revision=revision)
        review.decision = decision
        review.save(update_fields=["decision"])
        dispute.resolved_at = now
        dispute.save(update_fields=["resolved_at"])
    record_result(
        "settlement.decided", case.pk, case.booking.customer_id, occurrence_ref=decision.pk
    )
    return _complete(operation, decision)
