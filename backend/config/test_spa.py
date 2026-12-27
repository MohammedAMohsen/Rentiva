from unittest.mock import patch

from django.middleware.security import SecurityMiddleware
from django.test import RequestFactory, TestCase, override_settings

from apps.catalog.models import Brand, Category, EquipmentModel, Package, Sector
from config.spa import app_shell


class StorefrontIndexingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        labels = {"en": "Sample", "ar": "مثال"}
        sector = Sector.objects.create(slug="photo", labels=labels, published=True)
        category = Category.objects.create(sector=sector, slug="cameras", labels=labels)
        brand = Brand.objects.create(slug="studio", labels=labels)
        cls.model = EquipmentModel.objects.create(
            category=category, brand=brand, sku="Demo", sku_key="demo",
            slug="demo", names={}, guide={"ar": "دليل", "en": "Guide"}, status="published",
        )
        kit = Package.objects.create(slug="demo-kit", status="published")
        version = kit.versions.create(version=1, labels={"en": "Kit", "ar": "حزمة"})
        version.components.create(model=cls.model, quantity=1, essential=True)
        kit.current_version = version
        kit.save(update_fields=["current_version"])

    @patch("config.spa._shell", return_value="<html>Rentiva</html>")
    def test_public_and_private_routes(self, _):
        factory = RequestFactory()
        for path, status, indexed in (
            ("/", 200, True),
            ("/equipment?sector=photo&category=cameras", 200, True),
            ("/equipment?q=camera", 200, False),
            ("/equipment/demo", 200, True),
            ("/equipment/demo?start_date=2026-12-09&end_date=2026-12-09", 200, False),
            ("/guides/demo", 200, True),
            ("/packages/demo-kit", 200, True),
            ("/equipment/compare", 200, False),
            ("/equipment/missing", 404, False),
            ("/info/draft", 404, False),
            ("/account", 200, False),
            ("/cart", 200, False),
            ("/assistant", 200, False),
            ("/activate/encoded/token", 200, False),
        ):
            with self.subTest(path=path):
                response = app_shell(factory.get(path))
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.has_header("X-Robots-Tag"), not indexed)

    @patch("config.spa._shell", return_value="<html>Rentiva</html>")
    def test_account_shell_protects_private_cache_and_mailed_links(self, _):
        factory = RequestFactory()
        for path in (
            "/register", "/login", "/forgot-password", "/account/security", "/cart",
            "/activate/encoded/token", "/reset-password/encoded/token",
            "/confirm-email/encoded/token",
        ):
            with self.subTest(path=path):
                response = app_shell(factory.get(path))
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
                if path.count("/") == 3:
                    self.assertEqual(response["Referrer-Policy"], "no-referrer")

    @patch("config.spa._shell", return_value="<html>Rentiva</html>")
    def test_financial_shells_are_private_and_excluded_from_indexing(self, _):
        factory = RequestFactory()
        for path in (
            "/account/wallet",
            "/account/wallet/topups/new",
            "/account/wallet/refunds/record",
            "/staff",
            "/staff/login",
            "/staff/finance",
            "/staff/finance/refunds/record",
        ):
            with self.subTest(path=path):
                response = app_shell(factory.get(path))
                self.assertIn("private", response["Cache-Control"])
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")

    @patch("config.spa._shell", return_value="<html>Rentiva</html>")
    def test_booking_shells_are_private_and_excluded_from_indexing(self, _):
        factory = RequestFactory()
        record = "a1b2c3d4-0123-4567-8901-aabbccddeeff"
        for path in (
            "/cart/checkout", f"/checkout/{record}", "/account/overview", "/account/quotes",
            "/account/bookings", f"/account/bookings/{record}",
            f"/account/bookings/{record}/amend", f"/account/bookings/{record}/cancel",
            f"/ACCOUNT/BOOKINGS/{record.upper()}/AMEND", f"/CHECKOUT/{record.upper()}",
        ):
            with self.subTest(path=path):
                response = app_shell(factory.head(path))
                self.assertEqual(response.status_code, 200)
                self.assertIn("private", response["Cache-Control"])
                self.assertIn("no-store", response["Cache-Control"])
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")

    @patch("config.spa._shell", return_value="<html>Rentiva</html>")
    @override_settings(GOOGLE_CLIENT_ID="public-web-client")
    def test_google_popup_policy_keeps_mail_link_referrers_private(self, _):
        factory = RequestFactory()
        storefront = SecurityMiddleware(app_shell)
        for path in ("/", "/login", "/register"):
            with self.subTest(path=path):
                response = storefront(factory.head(path))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Cross-Origin-Opener-Policy"], "same-origin-allow-popups")
                self.assertFalse(response.has_header("Cross-Origin-Embedder-Policy"))
        mailed = app_shell(factory.get("/confirm-email/encoded/token"))
        self.assertEqual(mailed["Referrer-Policy"], "no-referrer")
        self.assertFalse(mailed.has_header("Cross-Origin-Opener-Policy"))

    @patch("config.spa._shell", return_value="<html>Rentiva</html>")
    def test_suspended_equipment_and_its_package_stop_indexing(self, _):
        self.model.status = "suspended"
        self.model.save(update_fields=["status"])
        factory = RequestFactory()
        for path in ("/equipment/demo", "/guides/demo", "/packages/demo-kit"):
            with self.subTest(path=path):
                response = app_shell(factory.head(path))
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
