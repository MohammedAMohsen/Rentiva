"""Demo rentals: one booking in every state, moved there by the real services.

Each scene is looked up by the key its booking was confirmed with. A scene that
is still current is left alone, so a second run changes nothing. A scene whose
dates have passed is finished the way the shop would, then played again.
"""

from dataclasses import dataclass
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.files.models import FileObject
from apps.support.models import Conversation
from apps.support.services import assign_conversation, create_conversation, send_message
from apps.wallet.models import Dispute, SettlementCase
from apps.wallet.settlements import dispute_settlement, publish_settlement

from .booking import confirm_booking
from .changes import commit_change, mark_no_show, preview_change
from .demo import demo_account
from .demo_catalog import DEMO_DATA, upload
from .demo_clock import WorkingDays, at
from .demo_money import (
    ensure_complete_refund,
    ensure_pending_topup,
    ensure_rejected_topup,
    ensure_waiting_refund,
    fund,
)
from .models import (
    Allocation,
    Booking,
    Inspection,
    OperationIntent,
    PriceSegment,
    ReturnRecord,
    Unit,
)
from .operations import latest_inspections, prepare_booking
from .pickup import handover_booking, issue_pickup_code
from .quotes import create_phone_quote
from .returns import inspect_return, receive_unit

State = Booking.State
UNINSPECTED_DAYS = 7


@dataclass(frozen=True)
class Scene:
    name: str
    customer: str
    lines: tuple
    confirmed: int
    start: int
    end: int
    state: str


# The numbers are working days from today. Every scene ends in a different state.
SCENES = (
    Scene("closed", "lian", (("sony-fx30-kit", 1), ("zoom-h5", 1)), -11, -9, -7, State.CLOSED),
    Scene("disputed", "samer", (("makita-djv181", 1),), -9, -7, -5, State.CLOSED),
    Scene("cancelled", "rana", (("garden-party", 1),), -5, 8, 8, State.CANCELLED),
    Scene(
        "no-show", "hadi", (("epson-eb-u04", 1), ("yamaha-mg10-2", 1)), -4, -2, -1, State.NO_SHOW
    ),
    Scene(
        "inspection",
        "nour",
        (("sony-a7-iv-kit", 1), ("manfrotto-190xb", 1)),
        -5,
        -3,
        -1,
        State.INSPECTION,
    ),
    Scene(
        "partial-return",
        "daniel",
        (("hilleberg-nammatj-2", 1), ("therm-a-rest-mattress", 2), ("petzl-tikka", 2)),
        -5,
        -3,
        2,
        State.PARTIAL_RETURN,
    ),
    Scene(
        "handed-over",
        "samer",
        (("bosch-gbh-2-26-dfr", 1), ("einhell-tc-ma-1300", 1), ("karcher-wd-3", 1)),
        -3,
        -1,
        2,
        State.HANDED_OVER,
    ),
    Scene("preparing", "rana", (("hall-seminar", 1),), -2, 1, 1, State.PREPARING),
    Scene("confirmed", "lian", (("wedding-photography", 1),), -1, 3, 5, State.CONFIRMED),
)


def tell_story(data):
    """Play every missing scene and return the ones the services refused."""
    story = Story(data)
    steps = [("finish past rentals", story.finish_past_rentals)]
    steps += [(scene.name, lambda scene=scene: story.play(scene)) for scene in SCENES]
    days, finance = story.days, story.finance
    hadi, nour = demo_account("hadi"), demo_account("nour")
    steps += [
        ("rejected top-up", lambda: ensure_rejected_topup(hadi, finance, days)),
        ("waiting top-up", lambda: ensure_pending_topup(hadi, days)),
        ("completed refund", lambda: ensure_complete_refund(nour, finance, days)),
        ("waiting refund", lambda: ensure_waiting_refund(nour, finance, days)),
        ("support", story.talk_to_support),
    ]
    problems = []
    for name, step in steps:
        try:
            step()
        except APIException as error:
            problems.append((name, reason(error)))
    return problems


def reason(error):
    details = error.detail
    return details.get("detail", details) if isinstance(details, dict) else details


class Story:
    def __init__(self, data):
        self.days = WorkingDays()
        self.operator = demo_account("operations")
        self.finance = demo_account("finance")
        self.packages = {row["slug"] for row in data["packages"]}
        self.included = {row["slug"]: row["included"]["ar"].split("، و") for row in data["items"]}

    # Finding and finishing

    def bookings(self, name=None):
        intents = OperationIntent.objects.filter(
            action=OperationIntent.Action.BOOKING_CONFIRM,
            key__startswith=f"demo-{name}-" if name else "demo-",
            actor__username__startswith="demo-",
            result__isnull=False,
        )
        return Booking.objects.filter(pk__in=intents.values("result__booking")).select_related(
            "current_revision", "customer"
        )

    def finish_past_rentals(self):
        now = timezone.now()
        old_return = now - timedelta(days=UNINSPECTED_DAYS)
        for booking in self.bookings().filter(
            state__in=(State.CONFIRMED, State.PREPARING), no_show_at__lte=now
        ):
            mark_no_show(booking.pk, booking.current_revision.sequence)
        for booking in self.bookings().filter(
            state__in=(State.HANDED_OVER, State.PARTIAL_RETURN), current_revision__due_at__lte=now
        ):
            due = booking.current_revision.due_at
            self.receive(booking, due)
            self.inspect(booking, due + timedelta(minutes=40))
        for booking in self.bookings().filter(state=State.INSPECTION):
            returns = ReturnRecord.objects.filter(allocation__demand__booking=booking)
            if not returns.filter(returned_at__gt=old_return).exists():
                self.inspect(booking, returns.latest("returned_at").returned_at)

    def is_current(self, scene, booking):
        if scene.name == "disputed":
            return Dispute.objects.filter(
                revision__case__booking=booking, resolved_at__isnull=True
            ).exists()
        return booking.state == scene.state

    # Playing

    def play(self, scene):
        bookings = self.bookings(scene.name)
        if any(self.is_current(scene, booking) for booking in bookings):
            return
        if scene.name == "disputed":
            self.repair_returned_units(bookings)
        booking = self.book(scene, f"demo-{scene.name}-{bookings.count() + 1}")
        getattr(self, f"play_{scene.name.replace('-', '_')}")(scene, booking)

    def book(self, scene, key):
        customer = demo_account(scene.customer)
        moment = self.days.moment(scene.confirmed, 10)
        lines = [
            {"package" if slug in self.packages else "model": slug, "quantity": quantity}
            for slug, quantity in scene.lines
        ]
        kind = "organization" if customer.profile.organization_name else "personal"
        with at(moment):
            quote = create_phone_quote(
                self.operator,
                customer.pk,
                self.days.day(scene.start),
                self.days.day(scene.end),
                lines,
                {"kind": kind},
            )
        fund(
            customer,
            self.finance,
            quote.rent_minor + quote.deposit_minor,
            self.days.moment(scene.confirmed - 1, 12),
        )
        with at(moment + timedelta(minutes=5)):
            revision, _ = confirm_booking(customer, quote.public_id, quote.revision, key)
        return self.reload(revision.booking)

    def play_confirmed(self, scene, booking):
        """A confirmed booking needs nothing more."""

    def play_preparing(self, scene, booking):
        self.prepare(booking, self.days.moment(-1, 15))

    def play_handed_over(self, scene, booking):
        self.hand_over(booking)

    def play_partial_return(self, scene, booking):
        self.hand_over(booking)
        first = self.out(booking).first()
        moment = self.days.moment(-1, 14)
        self.receive(booking, moment, [first])
        self.inspect(booking, moment + timedelta(minutes=30))

    def play_inspection(self, scene, booking):
        self.hand_over(booking)
        self.receive(booking, self.days.moment(scene.end, 14))

    def play_closed(self, scene, booking):
        self.hand_over(booking)
        moment = self.days.moment(scene.end, 14)
        self.receive(booking, moment)
        self.inspect(booking, moment + timedelta(minutes=40))

    def play_cancelled(self, scene, booking):
        with at(self.days.moment(-3, 11)):
            change = preview_change(booking.customer, booking.pk, 1, "cancel", {})
            commit_change(booking.customer, booking.pk, change.pk, f"demo-cancel-{booking.pk}")

    def play_no_show(self, scene, booking):
        mark_no_show(booking.pk, booking.current_revision.sequence)

    def play_disputed(self, scene, booking):
        self.hand_over(booking)
        moment = self.days.moment(scene.end, 14)
        self.receive(booking, moment)
        with at(moment + timedelta(minutes=20)):
            photo = upload(
                self.operator,
                (DEMO_DATA / "images" / "makita-djv181.webp").read_bytes(),
                FileObject.Purpose.INSPECTION_PHOTO,
                booking_id=booking.pk,
            )
        self.inspect(
            booking,
            moment + timedelta(minutes=40),
            result="damaged",
            condition="القاعدة المعدنية ملتوية، والقص لم يعد مستقيماً.",
            customer_note="القاعدة ملتوية ولا تجلس على الخشب. سنرسل لك تكلفة تبديلها.",
            team_note="يبدو أنه سقط على زاويته. اطلبوا قاعدة جديدة.",
            photos=[photo.public_id],
        )
        allocation = Allocation.objects.get(demand__booking=booking)
        with at(self.days.moment(-4, 10)):
            revision = publish_settlement(
                self.finance,
                f"demo-claim-{booking.pk}",
                booking_id=booking.pk,
                allocation_id=allocation.pk,
                expected_revision=0,
                reason="تكلفة تبديل القاعدة بعد الفحص.",
                lines=[
                    {
                        "kind": "damaged",
                        "amount_minor": 3_500,
                        "rationale": "سعر القاعدة 25 دولاراً، وأجرة التركيب 10.",
                        "evidence": [photo.public_id],
                    }
                ],
            )
        case = SettlementCase.objects.get(booking=booking)
        with at(self.days.moment(-3, 12)):
            dispute_settlement(
                booking.customer,
                f"demo-dispute-{booking.pk}",
                case.pk,
                expected_revision=1,
                lines=[{"line_id": revision.lines.get().pk, "amount_minor": 1_000}],
                reason="أوافق على سعر القاعدة، لكن أجرة التركيب مرتفعة. أستطيع تركيبها بنفسي.",
            )

    # Steps shared by the scenes

    def reload(self, booking):
        return Booking.objects.select_related("current_revision", "customer").get(pk=booking.pk)

    def out(self, booking):
        return Allocation.objects.filter(
            demand__booking=booking, active=True, handed_over_at__isnull=False
        ).select_related("unit__model").order_by("pk")

    def prepare(self, booking, moment):
        chosen = {}
        segments = PriceSegment.objects.filter(line__revision=booking.current_revision)
        for segment in segments.select_related("line__model").order_by("slot_id"):
            model = segment.line.model
            unit = self.free_unit(booking, model, {row["unit_id"] for row in chosen.values()})
            chosen[segment.slot_id] = {
                "unit_id": unit.pk,
                "accessories": self.included.get(model.slug, []),
                "condition": "نظيفة وتعمل. جُرّبت قبل التسليم.",
            }
        with at(moment):
            return prepare_booking(
                self.operator, booking.pk, booking.current_revision.sequence, chosen
            )

    def free_unit(self, booking, model, taken):
        revision = booking.current_revision
        busy = Allocation.objects.filter(
            active=True, period__overlap=(revision.pickup_at, revision.due_at)
        )
        unit = (
            Unit.objects.filter(model=model, physical_state=Unit.State.READY)
            .filter(Q(available_after=None) | Q(available_after__lte=revision.pickup_at))
            .exclude(pk__in=taken)
            .exclude(pk__in=busy.values("unit"))
            .order_by("asset_no")
            .first()
        )
        if unit is None:
            raise APIException(f"No free unit of {model.slug}.")
        return unit

    def hand_over(self, booking):
        revision = booking.current_revision
        booking = self.prepare(booking, revision.pickup_at)
        with at(revision.pickup_at + timedelta(minutes=30)):
            code = issue_pickup_code(
                booking.customer, booking.pk, revision.sequence, booking.prepared_at, True
            )
            handover_booking(
                self.operator,
                booking.pk,
                revision.sequence,
                code["code"],
                revision.agreement["contact"]["name"],
                True,
            )

    def receive(self, booking, moment, allocations=None):
        with at(moment):
            for allocation in allocations or list(self.out(booking)):
                receive_unit(self.operator, booking.pk, allocation.pk)

    def inspect(self, booking, moment, **details):
        returned = ReturnRecord.objects.filter(
            allocation__demand__booking=booking,
        ).exclude(allocation__inspections__kind="return")
        with at(moment):
            for record in returned.select_related("allocation__unit__model"):
                slug = record.allocation.unit.model.slug
                inspect_return(
                    self.operator,
                    booking.pk,
                    record.allocation_id,
                    {
                        "result": "clear",
                        "accessories": self.included.get(slug, []),
                        "condition": "عادت سليمة ونظيفة.",
                        **details,
                    },
                )

    def repair_returned_units(self, bookings):
        """Correct the inspection after the repair, or each replay would use up a unit."""
        for booking in bookings:
            for inspection in Inspection.objects.filter(
                allocation__demand__booking=booking,
                kind=Inspection.Kind.RETURN,
                result=Inspection.Result.DAMAGED,
                inspection__isnull=True,
                allocation__unit__physical_state=Unit.State.MAINTENANCE,
            ):
                inspect_return(
                    self.operator,
                    booking.pk,
                    inspection.allocation_id,
                    {
                        "result": "clear",
                        "accessories": self.accessories_at_handover(inspection.allocation_id),
                        "condition": "بُدّلت القاعدة، والقص مستقيم.",
                        "supersedes": inspection.pk,
                        "correction_reason": "انتهى الإصلاح بعد حسم المطالبة.",
                    },
                )

    def accessories_at_handover(self, allocation_id):
        return latest_inspections([allocation_id], Inspection.Kind.HANDOVER)[
            allocation_id
        ].accessories

    # Support

    def talk_to_support(self):
        lian, maryam = demo_account("lian"), demo_account("maryam")
        talks = Conversation.objects.exclude(state=Conversation.State.CLOSED)
        talks = talks.filter(messages__isnull=False)
        if not talks.filter(owner=lian, assigned_to__isnull=False).exists():
            self.answered_question(lian)
        if not talks.filter(owner=maryam, assigned_to=None).exists():
            self.waiting_question(maryam)

    @transaction.atomic
    def waiting_question(self, customer):
        with at(self.days.moment(-1, 16)):
            talk = create_conversation(customer)
            send_message(
                customer, talk.pk, "demo-1", "مرحباً، هل عندكم خيمة تكفي أربعة أشخاص؟"
            )

    @transaction.atomic
    def answered_question(self, customer):
        agent = demo_account("support")
        booking = self.bookings("confirmed").filter(customer=customer).last()
        with at(self.days.moment(-1, 11)):
            talk = create_conversation(customer, booking_id=booking and booking.pk)
            send_message(
                customer,
                talk.pk,
                "demo-1",
                "السلام عليكم، هل الفلاشان مشحونان عند الاستلام؟ الحفل يبدأ بعد الظهر مباشرة.",
            )
        with at(self.days.moment(-1, 11, 20)):
            assign_conversation(demo_account("support-lead"), talk.pk, agent.pk)
            send_message(
                agent,
                talk.pk,
                "demo-2",
                "وعليكم السلام. نعم، نشحن الفلاشين والبطاريات قبل التسليم، ومعهما شاحن.",
            )
            send_message(
                agent, talk.pk, "demo-3", "ذكّروا العمليات بشحن V350C قبل التسليم.", internal=True
            )
        with at(self.days.moment(-1, 11, 45)):
            send_message(customer, talk.pk, "demo-4", "ممتاز، شكراً لكم.")
