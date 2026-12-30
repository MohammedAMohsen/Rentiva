from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from threading import Barrier
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.db import connections
from django.test import SimpleTestCase, TestCase, TransactionTestCase
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.accounts.models import Profile, StaffAccess, User
from apps.accounts.operating import publish_operating_version
from apps.accounts.tokens import activation_token
from apps.catalog.models import EquipmentModel, ModelImage, Package
from apps.catalog.views import MAX_AVAILABILITY_SEARCH_MODELS
from apps.files.models import FileObject

from .availability import Availability
from .calendar import RentalCalendar
from .cart import MAX_CART_QUANTITY, digest, link_guest_cart
from .management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY
from .models import Allocation, CapacityDemand, Cart, CartLine, MergeIntent, Quote, Unit
from .tasks import cleanup_guest_carts
from .test_capacity import make_model

CART = "/api/v1/cart/"
QUOTE = CART + "quote/"
PASSWORD = "DevelopmentCartPassword!123"
NOW = datetime(2026, 11, 9, 6, tzinfo=UTC)
MONDAY = "2026-11-09"
THURSDAY = "2026-11-12"


class CalendarTests(SimpleTestCase):
    def setUp(self):
        self.calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})

    def test_local_today_same_day_holiday_and_closed_days_inside_period(self):
        now = datetime(2026, 11, 8, 22, 30, tzinfo=UTC)
        monday = date(2026, 11, 9)
        self.assertEqual(self.calendar.validate_dates(monday, monday, now), 1)
        self.assertEqual(self.calendar.instant(monday, self.calendar.pickup_start).hour, 7)
        self.assertEqual(
            self.calendar.validate_dates(date(2026, 11, 12), date(2026, 11, 15), now), 4
        )
        for closed in (date(2026, 11, 13), date(2026, 11, 18)):
            with self.subTest(closed=closed), self.assertRaises(ValidationError):
                self.calendar.validate_dates(closed, closed, now)
        with self.assertRaises(ValidationError):
            self.calendar.validate_dates(monday, monday, now.replace(day=9, hour=11))

    def test_inclusive_horizon_and_fourteen_day_limit(self):
        now = datetime(2026, 11, 11, 6, tzinfo=UTC)
        last = now.date() + timedelta(days=60)
        self.assertEqual(self.calendar.validate_dates(last, last, now), 1)
        with self.assertRaises(ValidationError):
            self.calendar.validate_dates(last + timedelta(days=1), last + timedelta(days=1), now)
        self.assertEqual(
            self.calendar.validate_dates(date(2026, 11, 12), date(2026, 11, 25), now), 14
        )
        with self.assertRaises(ValidationError):
            self.calendar.validate_dates(date(2026, 11, 12), date(2026, 11, 26), now)

    def test_turnaround_uses_next_eligible_open_window(self):
        day = date(2026, 11, 17)
        self.assertEqual(
            self.calendar.occupancy_end(day, 120), datetime(2026, 11, 19, 7, tzinfo=UTC)
        )
        self.assertEqual(
            self.calendar.occupancy_end(day, 121), datetime(2026, 11, 22, 7, tzinfo=UTC)
        )

    def test_clock_changes_keep_local_hours_and_whole_days(self):
        # Gaza moved to summer time on 28 March 2026 and back on 24 October.
        for start, end, days, pickup_hour, return_hour, next_hour in (
            (date(2026, 3, 26), date(2026, 3, 29), 4, 7, 13, 6),
            (date(2026, 10, 22), date(2026, 10, 25), 4, 6, 14, 7),
        ):
            with self.subTest(start=start):
                pickup = self.calendar.instant(start, self.calendar.pickup_start)
                due = self.calendar.instant(end, self.calendar.return_due)
                self.assertEqual((pickup.hour, due.hour), (pickup_hour, return_hour))
                self.assertEqual(self.calendar.validate_dates(start, end, pickup), days)
                # Two hours remain before closing on the return day; the rest moves on.
                for minutes, later in ((120, 1), (121, 2)):
                    free = self.calendar.occupancy_end(end, minutes)
                    self.assertEqual(
                        free, datetime.combine(end + timedelta(days=later), time(next_hour), UTC)
                    )

    def test_local_midnight_exists_where_the_clock_skips_it(self):
        cairo = RentalCalendar.from_configuration(
            {"calendar": {**DEMO_CALENDAR, "timezone": "Africa/Cairo"}}
        )
        skipped = cairo.instant(date(2026, 4, 24), time.min)
        self.assertEqual(skipped, datetime(2026, 4, 23, 22, tzinfo=UTC))
        self.assertEqual(skipped.astimezone(cairo.zone).date(), date(2026, 4, 24))


class CartTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user(
            username="owner",
            email="owner@example.test",
            password=PASSWORD,
            first_name="Rental",
            last_name="Customer",
        )
        cls.other = User.objects.create_user(
            username="other",
            email="other@example.test",
            password=PASSWORD,
            is_staff=True,
        )
        StaffAccess.objects.filter(user=cls.other).update(grants=["operations"])
        cls.manager = User.objects.create_user(username="manager", email="manager@example.test")
        StaffAccess.objects.filter(user=cls.manager).update(grants=["settings.manage"])
        cls.version = publish_operating_version(
            cls.manager,
            {"calendar": DEMO_CALENDAR, "currency": DEMO_CURRENCY},
            terms={"en": "Terms 1", "ar": "شروط"},
        )
        Profile.objects.filter(user=cls.owner).update(
            organization_name="Studio One", phone="+970599000000", preferred_language="en"
        )
        cls.item = make_model()
        cls.light = make_model("light")
        Unit.objects.create(model=cls.item, asset_no="A1")
        Unit.objects.create(model=cls.item, asset_no="A2")
        Unit.objects.create(model=cls.light, asset_no="L1")
        cls.package = Package.objects.create(slug="kit", status="published")
        version = cls.package.versions.create(version=1, labels={"en": "Kit", "ar": "حزمة"})
        version.components.create(model=cls.item, quantity=1, essential=True)
        version.components.create(model=cls.light, quantity=1, essential=False)
        cls.package.current_version = version
        cls.package.save(update_fields=["current_version"])

    def setUp(self):
        self.enterContext(patch("apps.rentals.quotes.timezone.now", return_value=NOW))
        cache.clear()
        self.addCleanup(cache.clear)
        self.owner_client = APIClient()
        self.owner_client.force_authenticate(self.owner)
        self.other_client = APIClient()
        self.other_client.force_authenticate(self.other)
        self.browser = APIClient(enforce_csrf_checks=True)
        self.browser.get("/api/v1/auth/csrf/")

    def csrf(self):
        return {"HTTP_X_CSRFTOKEN": self.browser.cookies[settings.CSRF_COOKIE_NAME].value}

    def edit(self, client, revision=0, start=MONDAY, end=MONDAY, lines=None, **headers):
        return client.patch(
            CART,
            {
                "revision": revision,
                "start_date": start,
                "end_date": end,
                "lines": lines if lines is not None else [{"model": "camera", "quantity": 1}],
            },
            format="json",
            **headers,
        )

    def sign_in(self, actor):
        return self.browser.post(
            "/api/v1/auth/jwt/create/",
            {"email": actor.email, "password": PASSWORD},
            format="json",
            **self.csrf(),
        )

    def test_guest_cookie_is_private_digest_only_sliding_expiry_and_csrf(self):
        self.assertEqual(self.edit(self.browser).status_code, 403)
        self.assertEqual(self.browser.get(CART).data["revision"], 0)
        initial = self.edit(self.browser, **self.csrf())
        self.assertEqual(initial.status_code, 200, initial.data)
        cookie = initial.cookies[settings.GUEST_CART_COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertTrue(cookie["secure"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(int(cookie["max-age"]), 7 * 24 * 3600)
        cart = Cart.objects.get()
        self.assertEqual(cart.guest_digest, digest(cookie.value))
        self.assertEqual(APIClient().get(CART).data["lines"], [])
        self.assertEqual(self.other_client.get(CART).data["lines"], [])
        self.assertEqual(self.browser.get(CART)["Cache-Control"], "no-store")
        old_expiry = timezone.now() + timedelta(days=1)
        Cart.objects.filter(pk=cart.pk).update(expires_at=old_expiry)
        stale = self.edit(self.browser, **self.csrf())
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.data["code"], "cart_revision_conflict")
        updated = self.edit(self.browser, revision=1, **self.csrf())
        self.assertEqual(updated.status_code, 200, updated.data)
        cart.refresh_from_db()
        self.assertGreater(cart.expires_at, old_expiry)
        Cart.objects.filter(pk=cart.pk).update(expires_at=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.browser.get(CART).data["lines"], [])
        self.assertEqual(cleanup_guest_carts(), 1)
        self.assertFalse(Cart.objects.filter(pk=cart.pk).exists())

    def test_cart_reuses_public_catalog_images_for_equipment_and_package_components(self):
        for position, state in [(1, FileObject.State.PENDING), (2, FileObject.State.READY)]:
            file = FileObject.objects.create(
                owner=self.manager, purpose=FileObject.Purpose.CATALOG_IMAGE, state=state,
                storage_key=f"cart/{position}.webp", source_key=f"cart/{position}.source",
                expires_at=timezone.now() + timedelta(days=1),
            )
            ModelImage.objects.create(
                model=self.item, file=file, position=position, labels={"en": "Camera view"},
            )
        expected = {
            "position": 2, "labels": {"en": "Camera view"},
            "url": f"/api/v1/catalog/images/{file.public_id}/",
        }
        lines = [{"model": "camera", "quantity": 1}, {"package": "kit", "quantity": 1}]
        written = self.edit(self.browser, lines=lines, start=None, end=None, **self.csrf())
        self.assertEqual(written.status_code, 200, written.data)
        reread = self.browser.get(CART)
        conflict = self.edit(self.browser, lines=lines, **self.csrf())
        self.assertEqual(conflict.status_code, 409)
        for cart in (written.data, reread.data, conflict.data["cart"]):
            by_type = {bool(line["package"]): line for line in cart["lines"]}
            self.assertEqual(by_type[False]["card_image"], expected)
            self.assertIsNone(by_type[True]["card_image"])
            self.assertEqual(by_type[True]["components"][0]["card_image"], expected)
            self.assertIsNone(by_type[True]["components"][1]["card_image"])
        self.assertEqual(self.other_client.get(CART).data["lines"], [])

        EquipmentModel.objects.filter(pk=self.item.pk).update(status="suspended")
        for line in self.browser.get(CART).data["lines"]:
            self.assertIsNone(line["card_image"])
            for component in line["components"]:
                self.assertIsNone(component["card_image"])

    def test_cart_can_review_and_edit_components_of_its_pinned_package(self):
        added = self.browser.patch(
            CART,
            {
                "revision": 0,
                "lines": [{
                    "package": "kit",
                    "package_version": 1,
                    "quantity": 1,
                    "excluded_optional": ["light"],
                }],
            },
            format="json",
            **self.csrf(),
        )
        self.assertEqual(added.status_code, 200, added.data)
        version = self.package.versions.create(version=2, labels={"en": "Replacement"})
        version.components.create(model=self.item, quantity=2, essential=True)
        self.package.current_version = version
        self.package.save(update_fields=["current_version"])
        self.light.status = "suspended"
        self.light.save(update_fields=["status"])

        cart = self.browser.get(CART).data
        line = cart["lines"][0]
        self.assertIsNone(cart["preview"])
        self.assertEqual(line["package_version"], 1)
        self.assertEqual(line["labels"]["en"], "Kit")
        self.assertEqual(line["excluded_optional"], ["light"])
        self.assertEqual(
            [(part["model"], part["quantity"], part["essential"]) for part in line["components"]],
            [("camera", 1, True), ("light", 1, False)],
        )
        self.assertIsNone(line["components"][1]["names"])
        self.assertEqual(self.other_client.get(CART).data["lines"], [])

        stale = self.edit(
            self.browser, revision=cart["revision"],
            lines=[{"package": "kit", "package_version": 1, "quantity": 1}], **self.csrf(),
        )
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(self.browser.get(CART).data["revision"], cart["revision"])
        restored = self.edit(
            self.browser, revision=cart["revision"],
            lines=[{"id": str(line["id"]), "quantity": 1, "excluded_optional": []}], **self.csrf(),
        )
        self.assertEqual(restored.status_code, 400, restored.data)
        self.assertEqual(restored.data["code"], "cart_quantity_unavailable")
        saved = self.browser.get(CART).data["lines"][0]
        self.assertEqual(saved["package_version"], 1)
        self.assertEqual(saved["excluded_optional"], ["light"])

    def test_guest_edit_checks_saved_line_ids_when_revision_is_reused(self):
        original = self.edit(self.browser, **self.csrf()).data
        Cart.objects.filter(owner__isnull=True).update(expires_at=timezone.now() - timedelta(1))
        newer = self.edit(self.browser, **self.csrf()).data
        self.assertEqual(newer["revision"], original["revision"])
        stale = self.browser.patch(
            CART,
            {
                "revision": original["revision"],
                "expected_line_ids": [str(original["lines"][0]["id"])],
                "lines": [],
            },
            format="json",
            **self.csrf(),
        )
        self.assertEqual(stale.status_code, 409, stale.data)
        current = self.browser.get(CART).data
        self.assertEqual(current["lines"], newer["lines"])
        self.assertEqual(current["revision"], newer["revision"])

    def test_same_period_replay_and_shared_device_isolation(self):
        self.assertEqual(self.edit(self.owner_client).status_code, 200)
        self.assertEqual(self.edit(self.browser, **self.csrf()).status_code, 200)
        guest = self.browser.cookies[settings.GUEST_CART_COOKIE_NAME].value
        response = self.sign_in(self.owner)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.cookies[settings.GUEST_CART_COOKIE_NAME].value, "")
        self.browser.cookies[settings.GUEST_CART_COOKIE_NAME] = guest
        self.assertEqual(self.sign_in(self.owner).status_code, 200)
        self.assertEqual(self.owner_client.get(CART).data["lines"][0]["quantity"], 2)
        self.assertEqual(MergeIntent.objects.count(), 1)
        self.browser.cookies[settings.GUEST_CART_COOKIE_NAME] = guest
        self.assertEqual(self.sign_in(self.other).status_code, 200)
        self.assertEqual(self.other_client.get(CART).data["lines"], [])
        self.assertEqual(self.owner_client.get(CART).data["lines"][0]["quantity"], 2)

    def test_google_registration_keeps_the_guest_cart_in_the_new_session(self):
        guest_cart = self.edit(self.browser, **self.csrf())
        self.assertEqual(guest_cart.status_code, 200, guest_cart.data)
        claims = {"email": "cart-customer@gmail.com", "email_verified": True}
        with self.settings(GOOGLE_CLIENT_ID="test-web-client"), patch(
            "apps.accounts.google_auth.id_token.verify_oauth2_token", return_value=claims,
        ):
            response = self.browser.post(
                "/api/v1/google/", {"token": "test"}, format="json", **self.csrf(),
            )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.cookies[settings.GUEST_CART_COOKIE_NAME].value, "")
        self.assertIn(settings.REFRESH_COOKIE_NAME, response.cookies)
        cart = self.browser.get(CART, HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
        self.assertEqual(cart.status_code, 200, cart.data)
        self.assertEqual(cart.data["lines"], guest_cart.data["lines"])
        self.assertEqual(cart.data["start_date"], guest_cart.data["start_date"])
        self.assertEqual(cart.data["merge_count"], 0)

    def test_different_period_merge_keeps_choices_and_requires_current_revision(self):
        self.assertEqual(self.edit(self.owner_client).status_code, 200)
        self.assertEqual(
            self.edit(
                self.browser,
                start=THURSDAY,
                end=THURSDAY,
                lines=[{"package": "kit", "quantity": 1}],
                **self.csrf(),
            ).status_code,
            200,
        )
        self.assertEqual(self.sign_in(self.owner).status_code, 200)
        snapshot = self.owner_client.get(CART).data
        merge = snapshot["merges"][0]
        self.assertEqual(merge["guest"]["start_date"], THURSDAY)
        self.assertEqual(merge["guest"]["lines"][0]["labels"], self.package.current_version.labels)
        self.assertTrue(merge["guest"]["lines"][0]["components"])
        request = {
            "revision": snapshot["revision"] - 1,
            "merge_id": merge["id"],
            "period": "guest",
            "keep_lines": [snapshot["lines"][0]["id"], merge["guest"]["lines"][0]["id"]],
        }
        self.assertEqual(
            self.other_client.post(CART + "merge/", request, format="json").status_code, 404
        )
        stale = self.owner_client.post(CART + "merge/", request, format="json")
        self.assertEqual(stale.status_code, 409, stale.data)
        self.assertEqual(len(stale.data["cart"]["merges"]), 1)
        self.assertIn("preview", stale.data["cart"])
        request["revision"] = snapshot["revision"]
        merged = self.owner_client.post(CART + "merge/", request, format="json")
        self.assertEqual(merged.status_code, 200, merged.data)
        self.assertEqual((merged.data["start_date"], len(merged.data["lines"])), (THURSDAY, 2))
        self.assertEqual(merged.data["merges"], [])
        repeat = self.owner_client.post(CART + "merge/", request, format="json")
        self.assertEqual(repeat.data["revision"], merged.data["revision"])
        self.assertEqual(
            self.edit(self.owner_client, revision=merged.data["revision"]).status_code, 200
        )
        old_repeat = self.owner_client.post(CART + "merge/", request, format="json")
        self.assertEqual(old_repeat.status_code, 409, old_repeat.data)
        self.assertEqual(old_repeat.data["cart"]["revision"], merged.data["revision"] + 1)

    def test_signup_binds_before_activation_on_a_second_device(self):
        self.assertEqual(self.edit(self.browser, **self.csrf()).status_code, 200)
        email = "new@example.test"
        signup = {
            "email": email,
            "first_name": "New",
            "last_name": "Customer",
            "password": PASSWORD,
            "re_password": PASSWORD,
        }
        self.assertEqual(
            self.browser.post("/api/v1/auth/users/", signup, format="json").status_code, 403
        )
        with self.captureOnCommitCallbacks(execute=True):
            response = self.browser.post(
                "/api/v1/auth/users/", signup, format="json", **self.csrf()
            )
        self.assertEqual(response.status_code, 201, response.data)
        user = User.objects.get(email=email)
        self.assertFalse(user.is_active)
        self.assertEqual(Cart.objects.get(owner=user).lines.count(), 1)
        self.assertEqual(self.browser.get(CART).data["lines"], [])
        second = APIClient()
        activate = second.post(
            "/api/v1/auth/users/activation/",
            {
                "uid": urlsafe_base64_encode(force_bytes(user.pk)),
                "token": activation_token.make_token(user),
            },
            format="json",
        )
        self.assertEqual(activate.status_code, 204, activate.data)
        second.force_authenticate(User.objects.get(pk=user.pk))
        self.assertEqual(second.get(CART).data["lines"][0]["model"], "camera")
        self.assertTrue(mail.outbox)

    @patch("apps.rentals.quotes.timezone.now", return_value=NOW)
    def test_quote_keeps_reviewed_pricing_contact_policy_and_package(self, now):
        choice = [
            {"model": "camera", "quantity": 1},
            {"package": "kit", "quantity": 1, "excluded_optional": ["light"]},
        ]
        result = self.edit(self.owner_client, lines=choice)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["preview"]["rent_minor"], "400")
        self.assertEqual(result.data["preview"]["deposit_minor"], "1800")
        self.assertEqual(result.data["preview"]["currency"], "USD")
        body = {"revision": result.data["revision"], "agreement": {"kind": "organization"}}
        self.assertEqual(self.browser.post(QUOTE, body, format="json").status_code, 401)
        issued = self.owner_client.post(QUOTE, body, format="json")
        self.assertEqual(issued.status_code, 201, issued.data)
        data = issued.data
        path = f"/api/v1/quotes/{data['quote_id']}/"
        self.assertEqual(self.other_client.get(path).status_code, 404)
        self.assertEqual(self.browser.get(path).status_code, 401)
        self.assertEqual(data["expires_at"], "2026-11-09T06:15:00Z")
        self.assertEqual(data["agreement"]["organization_name"], "Studio One")
        self.assertEqual(data["agreement"]["contact"]["phone"], "+970599000000")
        self.assertEqual([row["essential"] for row in data["agreement"]["items"]], [None, True])
        self.assertFalse(data["agreement"]["commercial_enabled"])
        self.assertEqual(data["agreement"]["cancellation"]["grace_minutes"], 60)
        self.assertNotIn("grace_ends_at", data["agreement"]["cancellation"])
        self.assertEqual(data["agreement"]["cancellation"]["full_refund_before_hours"], 24)
        self.item.prices.create(version=2, daily_minor=400, deposit_minor=500)
        Profile.objects.filter(user=self.owner).update(organization_name="Changed")
        publish_operating_version(self.manager, {}, terms={"en": "Changed", "ar": "شروط"})
        now.return_value = NOW + timedelta(minutes=15)
        old = self.owner_client.get(path).data
        self.assertTrue(old["expired"])
        self.assertEqual(old["rent_minor"], "400")
        self.assertEqual(old["agreement"]["organization_name"], "Studio One")
        self.assertEqual(old["agreement"]["terms"]["en"], "Terms 1")
        self.assertEqual(
            self.owner_client.post(QUOTE, body, format="json").data["rent_minor"], "800"
        )
        self.assertFalse(CapacityDemand.objects.exists())
        self.assertFalse(Allocation.objects.exists())

    @patch("apps.rentals.quotes.timezone.now", return_value=NOW)
    def test_quantity_from_package_and_single_model_share_capacity(self, _):
        original = self.edit(self.owner_client, start=None, end=None, lines=[
            {"model": "camera", "quantity": 1}, {"package": "kit", "quantity": 1},
        ])
        self.assertEqual(original.status_code, 200, original.data)
        self.assertIsNone(original.data["preview"])
        lines = [
            {"id": line["id"], "quantity": line["quantity"]} for line in original.data["lines"]
        ]
        excessive = self.owner_client.patch(CART, {
            "revision": original.data["revision"],
            "lines": [*lines, {"model": "camera", "quantity": 1}],
        }, format="json")
        self.assertEqual(excessive.status_code, 400, excessive.data)
        self.assertEqual(excessive.data["code"], "cart_quantity_unavailable")
        self.assertEqual(excessive.data["models"], ["camera"])

        missing_period = self.owner_client.post(QUOTE, {
            "revision": original.data["revision"], "agreement": {"kind": "personal"},
        }, format="json")
        self.assertEqual(missing_period.status_code, 400)
        Unit.objects.filter(asset_no="A2").update(physical_state=Unit.State.MAINTENANCE)
        dated = self.owner_client.patch(CART, {
            "revision": original.data["revision"], "start_date": MONDAY, "end_date": MONDAY,
        }, format="json")
        self.assertEqual(dated.status_code, 200, dated.data)
        failures = [item for item in dated.data["preview"]["items"]
                    if item["availability"] == "unavailable"]
        self.assertEqual([item["model"] for item in failures], ["camera", "camera"])
        payload = {"revision": dated.data["revision"], "agreement": {"kind": "personal"}}
        refused = self.owner_client.post(QUOTE, payload, format="json")
        self.assertEqual(refused.status_code, 409, refused.data)
        self.assertEqual(refused.data["code"], "capacity_unavailable")
        self.assertFalse(Quote.objects.exists())
        reduced = self.owner_client.patch(CART, {
            "revision": dated.data["revision"], "lines": lines[1:],
        }, format="json")
        self.assertEqual(reduced.status_code, 200, reduced.data)
        self.assertTrue(all(item["availability"] == "available"
                            for item in reduced.data["preview"]["items"]))

    def test_add_without_explicit_period_uses_saved_dates(self):
        added = self.edit(self.owner_client)
        self.assertEqual(added.status_code, 200, added.data)
        existing = added.data["lines"][0]
        with patch("apps.rentals.quotes.check_availability", return_value={
            self.item.pk: Availability("unavailable"),
        }) as check:
            refused = self.owner_client.patch(CART, {
                "revision": added.data["revision"],
                "lines": [{"id": existing["id"], "quantity": 2}],
            }, format="json")
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(refused.data["code"], "cart_quantity_unavailable")
        check.assert_called_once()
        saved = self.owner_client.get(CART).data
        self.assertEqual(saved["start_date"], MONDAY)
        self.assertEqual(saved["lines"], added.data["lines"])

    @patch("apps.rentals.quotes.timezone.now", return_value=NOW)
    def test_dated_catalog_reports_hq_currency_and_never_counts_hidden_inventory(self, _):
        query = {"start_date": MONDAY, "end_date": MONDAY, "quantity": 2}
        result = self.browser.get("/api/v1/catalog/camera/", query)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["availability"], "available")
        self.assertEqual(result.data["price"]["currency"], "USD")
        self.assertEqual(result.data["price"]["currency_exponent"], 2)
        result = self.browser.get("/api/v1/catalog/", query)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(
            [item["availability"] for item in result.data["results"]], ["available", "unavailable"]
        )
        self.assertEqual(
            self.browser.get("/api/v1/catalog/camera/", {"start_date": MONDAY}).status_code, 400
        )
        self.item.status = "suspended"
        self.item.save(update_fields=["status"])
        self.assertEqual(self.browser.get("/api/v1/catalog/camera/", query).status_code, 404)

    @patch("apps.catalog.views.timezone.now", return_value=NOW)
    def test_available_catalog_filters_before_pagination_and_keeps_order(self, _):
        for index in range(11):
            make_model(f"candidate-early-{index:02}")
        available = [make_model(f"candidate-late-{index:02}") for index in range(12)]
        Unit.objects.bulk_create(
            Unit(model=model, asset_no=f"AVAILABLE-{model.slug}") for model in available
        )
        query = {
            "start_date": MONDAY,
            "end_date": MONDAY,
            "ordering": "slug",
            "q": "candidate",
        }
        ordinary = self.browser.get("/api/v1/catalog/", {**query, "available_only": "false"})
        self.assertEqual(ordinary.status_code, 200, ordinary.data)
        self.assertEqual(ordinary.data["count"], 23)
        self.assertTrue(
            all(item["availability"] == "unavailable" for item in ordinary.data["results"])
        )

        query["available_only"] = "true"
        first = self.browser.get("/api/v1/catalog/", query)
        second = self.browser.get("/api/v1/catalog/", {**query, "page": 2})
        expected = [model.slug for model in available]
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(first.data["count"], len(expected))
        self.assertEqual(second.data["count"], len(expected))
        self.assertIn("available_only=true", first.data["next"])
        self.assertIsNone(second.data["next"])
        results = first.data["results"] + second.data["results"]
        self.assertEqual([item["slug"] for item in results], expected)
        self.assertTrue(all(item["availability"] == "available" for item in results))

    def test_available_catalog_requires_both_dates(self):
        for dates in ({}, {"start_date": MONDAY}, {"end_date": MONDAY}):
            with self.subTest(dates=dates):
                response = self.browser.get(
                    "/api/v1/catalog/", {"available_only": "true", **dates}
                )
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn("dates", response.data)

    @patch("apps.catalog.views.timezone.now", return_value=NOW)
    def test_available_catalog_rejects_over_cap_before_solver(self, _):
        EquipmentModel.objects.bulk_create(
            EquipmentModel(
                category=self.item.category, brand=self.item.brand,
                sku=f"CAP-{index}", sku_key=f"cap-{index}", slug=f"cap-{index}",
                names={"en": "Candidate", "ar": "معدّة"}, status="published",
            )
            for index in range(MAX_AVAILABILITY_SEARCH_MODELS - 1)
        )
        query = {"available_only": "true", "start_date": MONDAY, "end_date": MONDAY}
        with patch("apps.rentals.quotes.check_availability") as solver:
            response = self.browser.get("/api/v1/catalog/", query)
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data["code"], "availability_search_too_broad")
        solver.assert_not_called()
        narrowed = self.browser.get("/api/v1/catalog/", {**query, "q": "light"})
        self.assertEqual(narrowed.status_code, 200, narrowed.data)
        self.assertEqual([item["slug"] for item in narrowed.data["results"]], [self.light.slug])

    @patch("apps.catalog.views.timezone.now", return_value=NOW)
    def test_available_catalog_reports_unverified_instead_of_partial_results(self, _):
        query = {"start_date": MONDAY, "end_date": MONDAY}
        statuses = {
            self.item.pk: Availability("available", 1),
            self.light.pk: Availability("verification_unavailable"),
        }
        with patch("apps.rentals.quotes.check_availability", return_value=statuses):
            ordinary = self.browser.get("/api/v1/catalog/", query)
            filtered = self.browser.get(
                "/api/v1/catalog/", {**query, "available_only": "true"}
            )
        self.assertEqual(ordinary.status_code, 200, ordinary.data)
        self.assertEqual(
            [item["availability"] for item in ordinary.data["results"]],
            ["available", "verification_unavailable"],
        )
        self.assertEqual(filtered.status_code, 503, filtered.data)
        self.assertEqual(filtered.data["code"], "availability_verification_unavailable")
        self.assertNotIn("count", filtered.data)
        self.assertNotIn("results", filtered.data)

    @patch("apps.catalog.views.current_operating_version", return_value=None)
    def test_available_catalog_reports_missing_calendar(self, _):
        query = {"start_date": MONDAY, "end_date": MONDAY}
        ordinary = self.browser.get("/api/v1/catalog/", query)
        filtered = self.browser.get("/api/v1/catalog/", {**query, "available_only": "true"})
        self.assertEqual(ordinary.status_code, 503, ordinary.data)
        self.assertEqual(ordinary.data["code"], "rental_settings_unavailable")
        self.assertEqual(filtered.status_code, 503, filtered.data)
        self.assertEqual(filtered.data["code"], "availability_verification_unavailable")

    def test_merged_quantity_can_round_trip_through_edit(self):
        legacy = Cart.objects.create(owner=self.owner, start_date=MONDAY, end_date=MONDAY)
        CartLine.objects.create(cart=legacy, model=self.item, quantity=MAX_CART_QUANTITY)
        self.assertEqual(self.edit(self.browser, **self.csrf()).status_code, 200)
        self.assertEqual(self.sign_in(self.owner).status_code, 200)
        snapshot = self.owner_client.get(CART).data
        self.assertEqual(sum(line["quantity"] for line in snapshot["lines"]), MAX_CART_QUANTITY + 1)
        lines = [{"id": line["id"], "quantity": line["quantity"]} for line in snapshot["lines"]]
        edited = self.edit(self.owner_client, revision=snapshot["revision"], lines=lines)
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data["lines"], snapshot["lines"])

    @patch("apps.rentals.cart.MAX_CART_LINES", 2)
    def test_merge_overflow_keeps_both_sources_until_owner_selects_lines(self):
        self.assertEqual(
            self.edit(
                self.owner_client,
                lines=[
                    {"model": "camera", "quantity": 1},
                    {"model": "light", "quantity": 1},
                ],
            ).status_code,
            200,
        )
        self.assertEqual(
            self.edit(
                self.browser,
                lines=[
                    {"package": "kit", "quantity": 1},
                ],
                **self.csrf(),
            ).status_code,
            200,
        )
        self.assertEqual(self.sign_in(self.owner).status_code, 200)
        snapshot = self.owner_client.get(CART).data
        self.assertEqual(snapshot["merge_count"], 1)
        intent = snapshot["merges"][0]
        source_ids = [item["id"] for item in snapshot["lines"]]
        source_ids.append(intent["guest"]["lines"][0]["id"])
        selection = {
            "revision": snapshot["revision"],
            "merge_id": intent["id"],
            "period": "account",
            "keep_lines": source_ids,
        }
        refused = self.owner_client.post(CART + "merge/", selection, format="json")
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(self.owner_client.get(CART).data["merges"], snapshot["merges"])
        selection["keep_lines"] = source_ids[1:]
        selected = self.owner_client.post(CART + "merge/", selection, format="json")
        self.assertEqual(selected.status_code, 200, selected.data)
        self.assertEqual(len(selected.data["lines"]), 2)

    def test_pending_choices_are_paginated_for_owner_only(self):
        Cart.objects.create(owner=self.owner)
        for _ in range(11):
            MergeIntent.objects.create(
                account=self.owner,
                guest_cart=Cart.objects.create(),
                account_revision=1,
                guest_revision=1,
            )
        page = self.owner_client.get(CART).data
        self.assertEqual(
            (len(page["merges"]), page["merge_count"], page["next_merge_page"]), (10, 11, 2)
        )
        next_page = self.owner_client.get(CART, {"merge_page": 2}).data
        self.assertEqual((len(next_page["merges"]), next_page["next_merge_page"]), (1, None))
        self.assertEqual(self.other_client.get(CART).data["merge_count"], 0)


class CartConcurrencyTests(TransactionTestCase):
    def test_two_accounts_cannot_both_bind_one_guest_cart(self):
        first = User.objects.create_user(username="first", email="first@example.test")
        second = User.objects.create_user(username="second", email="second@example.test")
        token = "shared-guest-token"
        cart = Cart.objects.create(
            guest_digest=digest(token), expires_at=timezone.now() + timedelta(days=1)
        )
        cart.lines.create(model=make_model(), quantity=1)
        ready = Barrier(2, timeout=5)

        def link(actor):
            try:
                ready.wait()
                link_guest_cart(actor, token)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            workers = [pool.submit(link, actor) for actor in (first, second)]
            for worker in workers:
                worker.result(timeout=8)
        connection = connections["default"]
        connection.close()
        cart.refresh_from_db()
        self.assertIn(cart.owner_id, (first.pk, second.pk))
        self.assertIsNone(cart.guest_digest)
        self.assertEqual(Cart.objects.filter(owner__in=[first, second]).count(), 1)
        self.assertEqual(MergeIntent.objects.get(guest_cart=cart).account_id, cart.owner_id)
