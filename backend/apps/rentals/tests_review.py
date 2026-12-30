from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import UUID

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image
from rest_framework.test import APITestCase

from apps.files.models import FileObject
from apps.files.services import cleanup_file, process_file
from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import (
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from apps.rentals.calendar import RentalCalendar
from apps.rentals.models import (
    Allocation,
    Booking,
    Inspection,
    OperationalIssue,
    PriceSegment,
    Unit,
)
from apps.rentals.quotes import create_phone_quote
from apps.rentals.test_capacity import make_model
from apps.wallet.test_fixtures import account


class OperationReviewTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("review07-owner")
        cls.ops = account("review07-operations", "operations", "operations.emergency_close")
        cls.finance = account("review07-finance", "finance")
        cls.manager = account("review07-settings", "settings.manage", "catalog.manage")
        cls.configuration = set_booking_gate(cls.manager, True).configuration
        cls.item = make_model()
        cls.unit = Unit.objects.create(model=cls.item, asset_no="REVIEW07-CAMERA")
        cls.wallet = fund_wallet(cls.owner, cls.finance, 5000)

    def setUp(self):
        cache.clear()

    def quote(self, day, recipient="Synthetic Customer"):
        return create_phone_quote(
            self.ops,
            self.owner.pk,
            day,
            day,
            [{"model": self.item.slug, "quantity": 1}],
            {
                "kind": "personal",
                "contact": {
                    "name": recipient,
                    "email": self.owner.email,
                    "phone": "+970599000000",
                },
            },
        )

    def book(self, day, key, **kwargs):
        quote = self.quote(day, **kwargs)
        revision, created = confirm_booking(self.owner, quote.public_id, quote.revision, key)
        self.assertTrue(created)
        return revision

    def staff_booking_path(self, booking_id):
        return f"/api/v1/staff/bookings/{booking_id}/"

    def prep(self, revision, *, photos=(), expected=200):
        self.client.force_authenticate(self.ops)
        response = self.client.post(
            self.staff_booking_path(revision.booking_id) + "prepare/",
            {
                "revision": 1,
                "assignments": [
                    {
                        "slot_id": PriceSegment.objects.get(line__revision=revision).slot_id,
                        "unit_id": self.unit.pk,
                        "condition": "Inspected before pickup",
                        "accessories": ["Battery"],
                        "photos": list(photos),
                    }
                ],
            },
            format="json",
        )
        self.assertEqual(response.status_code, expected, response.data)
        return response.data

    def pickup_code(self, revision, prepared):
        self.client.force_authenticate(self.owner)
        return self.client.post(
            f"/api/v1/bookings/{revision.booking_id}/pickup-code/",
            {
                "revision": 1,
                "prepared_at": prepared["prepared_at"],
                "acknowledge_condition": True,
            },
            format="json",
        )

    def handover(self, revision, prepared):
        with patch("django.utils.timezone.now", return_value=revision.pickup_at):
            pickup = self.pickup_code(revision, prepared)
            self.assertEqual(pickup.status_code, 201, pickup.data)
            self.client.force_authenticate(self.ops)
            return self.client.post(
                self.staff_booking_path(revision.booking_id) + "handover/",
                {
                    "revision": 1,
                    "code": pickup.data["code"],
                    "recipient_name": revision.agreement["contact"]["name"],
                },
                format="json",
            )

    def receive(self, revision, at, *, preparation=None):
        response = self.handover(revision, preparation or self.prep(revision))
        self.assertEqual(response.status_code, 200, response.data)
        allocation = Allocation.objects.get(demand__booking_id=revision.booking_id, active=True)
        path = self.staff_booking_path(revision.booking_id) + f"units/{allocation.pk}/"
        with patch("django.utils.timezone.now", return_value=at):
            response = self.client.post(path + "return/", {}, format="json")
            self.assertEqual(response.status_code, 201, response.data)
        return allocation, path

    def inspect(self, path, result, **values):
        return self.client.post(
            path + "inspect/",
            {
                "result": result,
                "condition": "Checked at the counter",
                "accessories": ["Battery"],
                **values,
            },
            format="json",
        )

    def test_new_physical_return_invalidates_prepared_condition_for_next_booking(self):
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration(self.configuration)
        original = self.book(day, "out")
        future = self.book(calendar.next_workday(day), "next")
        handed = self.handover(original, self.prep(original))
        self.assertEqual(handed.status_code, 200, handed.data)
        out = Allocation.objects.get(demand__booking_id=original.booking_id, active=True)
        with patch(
            "django.utils.timezone.now", return_value=original.pickup_at + timedelta(minutes=5)
        ):
            prepared_while_out = self.prep(future)
        original_path = self.staff_booking_path(original.booking_id) + f"units/{out.pk}/"
        with patch("django.utils.timezone.now", return_value=original.due_at):
            received = self.client.post(original_path + "return/", {}, format="json")
            self.assertEqual(received.status_code, 201, received.data)
            inspected = self.inspect(original_path, "clear", condition="Freshly documented scratch")
            self.assertEqual(inspected.status_code, 201, inspected.data)
        with patch("django.utils.timezone.now", return_value=future.pickup_at):
            pickup = self.pickup_code(future, prepared_while_out)
        self.assertEqual(pickup.status_code, 409, pickup.data)
        self.assertEqual(pickup.data["code"], "preparation_changed")
        self.assertIsNone(
            Allocation.objects.get(demand__booking_id=future.booking_id, active=True).handed_over_at
        )
        with patch("django.utils.timezone.now", return_value=future.pickup_at):
            refreshed = self.prep(future)
            handed_next = self.handover(future, refreshed)
        self.assertEqual(handed_next.status_code, 200, handed_next.data)

    def test_maintenance_invalidates_prepared_condition_for_next_booking(self):
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration(self.configuration)
        original = self.book(day, "completed")
        future = self.book(calendar.next_workday(day), "after-maintenance")
        _, path = self.receive(original, original.due_at)
        with patch(
            "django.utils.timezone.now", return_value=original.due_at + timedelta(minutes=5)
        ):
            inspected = self.inspect(path, "clear")
            self.assertEqual(inspected.status_code, 201, inspected.data)
            prepared = self.prep(future)
            for state in ("maintenance", "ready"):
                updated = self.client.patch(
                    f"/api/v1/staff/units/{self.unit.pk}/",
                    {"physical_state": state},
                    format="json",
                )
                self.assertEqual(updated.status_code, 200, updated.data)
        with patch("django.utils.timezone.now", return_value=future.pickup_at):
            pickup = self.pickup_code(future, prepared)
        self.assertEqual(pickup.status_code, 409, pickup.data)
        self.assertEqual(pickup.data["code"], "preparation_changed")
        with patch("django.utils.timezone.now", return_value=future.pickup_at):
            refreshed = self.prep(future)
            handed = self.handover(future, refreshed)
        self.assertEqual(handed.status_code, 200, handed.data)

    def test_inspection_revisions_follow_supersedes_when_clock_is_frozen(self):
        original = self.book(next_rental_day(), "frozen-inspection")
        _, path = self.receive(original, original.due_at)
        with (
            patch("django.utils.timezone.now", return_value=original.due_at + timedelta(minutes=5)),
            patch.object(
                Inspection._meta.get_field("id"),
                "_get_default",
                side_effect=[UUID(int=3), UUID(int=2), UUID(int=1)],
            ),
        ):
            first = self.inspect(path, "missing")
            self.assertEqual(first.status_code, 201, first.data)
            second = self.inspect(
                path,
                "clear",
                supersedes=first.data["id"],
                correction_reason="Accessory present",
            )
            self.assertEqual(second.status_code, 201, second.data)
            third = self.inspect(
                path,
                "clear",
                supersedes=second.data["id"],
                correction_reason="Confirmed state",
            )
            self.assertEqual(third.status_code, 201, third.data)

    def test_pickup_accepts_full_saved_recipient_name(self):
        recipient = "A" * 80 + " " + "B" * 80
        revision = self.book(next_rental_day(), "long-name", recipient=recipient)
        response = self.handover(revision, self.prep(revision))
        self.assertEqual(response.status_code, 200, response.data)

    def test_inventory_patch_cannot_bypass_return_inspection(self):
        today = next_rental_day()
        calendar = RentalCalendar.from_configuration(self.configuration)
        original = self.book(today, "first")
        future = self.book(calendar.next_workday(today), "second")
        original_allocation, _ = self.receive(original, original.due_at)
        self.assertFalse(
            Inspection.objects.filter(
                allocation=original_allocation, kind=Inspection.Kind.RETURN
            ).exists()
        )
        update = self.client.patch(
            f"/api/v1/staff/units/{self.unit.pk}/",
            {"physical_state": "ready"},
            format="json",
        )
        self.assertEqual(update.status_code, 400, update.data)
        prepared = self.prep(future)
        with patch("django.utils.timezone.now", return_value=future.pickup_at):
            pickup = self.pickup_code(future, prepared)
        self.assertEqual(pickup.status_code, 409, pickup.data)
        self.assertEqual(pickup.data["code"], "unit_not_ready")
        self.assertEqual(Booking.objects.get(pk=future.booking_id).state, Booking.State.PREPARING)

    def test_corrected_missing_accessory_resolves_unit_block_and_releases_deposit(self):
        original = self.book(next_rental_day(), "first")
        allocation, path = self.receive(original, original.due_at)
        with patch(
            "django.utils.timezone.now", return_value=original.due_at + timedelta(minutes=10)
        ):
            missing = self.inspect(path, "missing")
            self.assertEqual(missing.status_code, 201, missing.data)
            clear = self.inspect(
                path,
                "clear",
                supersedes=missing.data["id"],
                correction_reason="Battery was present",
            )
            self.assertEqual(clear.status_code, 201, clear.data)
        self.unit.refresh_from_db()
        self.wallet.refresh_from_db()
        issue_open = OperationalIssue.objects.filter(
            allocation=allocation, closed_at__isnull=True
        ).exists()
        self.assertEqual(
            (self.unit.physical_state, self.wallet.held_minor, issue_open), ("ready", 0, False)
        )

    def test_maintenance_block_puts_future_booking_on_risk_list(self):
        revision = self.book(next_rental_day(), "future")
        self.client.force_authenticate(self.ops)
        block = self.client.post(
            f"/api/v1/staff/units/{self.unit.pk}/blocks/",
            {
                "starts_at": revision.pickup_at.isoformat(),
                "ends_at": (revision.due_at + timedelta(hours=1)).isoformat(),
                "kind": "maintenance",
                "reason": "Emergency repair on the only eligible unit",
            },
            format="json",
        )
        self.assertEqual(block.status_code, 201, block.data)
        today = self.client.get("/api/v1/staff/today/")
        self.assertEqual(today.status_code, 200, today.data)
        flagged = {row["booking_id"]: row["at_risk"] for row in today.data["results"]}
        self.assertTrue(flagged.get(str(revision.booking_id)), today.data)

    def test_private_evidence_scope_and_retention_follow_corrected_inspection(self):
        day = next_rental_day()
        calendar = RentalCalendar.from_configuration(self.configuration)
        original = self.book(day, "evidence")
        other = self.book(calendar.next_workday(day), "other-evidence")
        support = account("review07-support", "support")
        picture = Image.new("RGB", (4, 4), "red")
        exif = picture.getexif()
        exif[270] = "synthetic metadata"
        buffer = BytesIO()
        picture.save(buffer, format="JPEG", exif=exif)
        with (
            TemporaryDirectory() as storage,
            override_settings(
                PRIVATE_MEDIA_ROOT=storage,
                DEMO_MODE=True,
            ),
        ):
            self.client.force_authenticate(self.ops)
            with (
                patch("apps.files.tasks.enqueue_file"),
                self.captureOnCommitCallbacks(execute=True),
            ):
                upload = self.client.post(
                    "/api/v1/files/",
                    {
                        "booking_id": str(original.booking_id),
                        "purpose": "inspection_photo",
                        "file": SimpleUploadedFile("review.jpg", buffer.getvalue(), "image/jpeg"),
                    },
                    format="multipart",
                )
            self.assertEqual(upload.status_code, 202, upload.data)
            photo = FileObject.objects.get(public_id=upload.data["id"])
            process_file(photo.pk)
            self.prep(other, photos=[upload.data["id"]], expected=404)
            self.assertFalse(
                Allocation.objects.filter(demand__booking_id=other.booking_id).exists()
            )
            prepared = self.prep(original, photos=[upload.data["id"]])
            reference_path = f"/api/v1/files/{photo.public_id}/inspection-reference/"
            self.client.force_authenticate(self.finance)
            self.assertEqual(self.client.get(reference_path).status_code, 404)
            _, path = self.receive(original, original.due_at, preparation=prepared)
            with patch(
                "django.utils.timezone.now", return_value=original.due_at + timedelta(minutes=10)
            ):
                damaged = self.inspect(path, "damaged")
                self.assertEqual(damaged.status_code, 201, damaged.data)
            self.client.force_authenticate(support)
            self.assertEqual(self.client.get(reference_path).status_code, 404)
            self.client.force_authenticate(self.finance)
            reference = self.client.get(reference_path)
            self.assertEqual(reference.status_code, 200, reference.data)
            image = self.client.get(
                reference.data["url"],
                HTTP_X_FILE_REFERENCE=reference.data["download_reference"],
            )
            self.assertEqual(image.status_code, 200)
            with Image.open(BytesIO(b"".join(image.streaming_content))) as normalized:
                self.assertEqual(normalized.format, "PNG")
                self.assertEqual(len(normalized.getexif()), 0)
            corrected_at = original.due_at + timedelta(days=35)
            with patch("django.utils.timezone.now", return_value=corrected_at):
                self.assertFalse(cleanup_file(photo.pk))
                self.client.force_authenticate(self.ops)
                correction = self.inspect(
                    path,
                    "clear",
                    supersedes=damaged.data["id"],
                    correction_reason="Reviewed repair",
                )
                self.assertEqual(correction.status_code, 201, correction.data)
                self.assertFalse(cleanup_file(photo.pk))
            self.client.force_authenticate(self.finance)
            self.assertEqual(self.client.get(reference_path).status_code, 404)
            with patch("django.utils.timezone.now", return_value=corrected_at + timedelta(days=30)):
                self.assertTrue(cleanup_file(photo.pk))
            photo.refresh_from_db()
            self.assertEqual(photo.state, FileObject.State.PURGED)

    def test_invalid_calendar_dates_and_staff_booking_id_are_handled(self):
        self.client.force_authenticate(self.ops)
        self.client.raise_request_exception = False
        calendar = self.client.get(
            "/api/v1/staff/calendar/?start_date=9999-12-31&end_date=9999-12-31"
        )
        first_day = self.client.get(
            "/api/v1/staff/calendar/?start_date=0001-01-01&end_date=0001-01-01"
        )
        malformed_id = self.client.post(
            self.staff_booking_path("-" * 36) + "handover/",
            {"revision": 1, "code": "11111111", "recipient_name": "Test Name"},
            format="json",
        )
        self.assertEqual((calendar.status_code, malformed_id.status_code), (400, 404))
        self.assertEqual(first_day.status_code, 400)
