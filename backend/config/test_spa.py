from unittest.mock import patch

from django.test import RequestFactory, TestCase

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
    def test_suspended_equipment_and_its_package_stop_indexing(self, _):
        self.model.status = "suspended"
        self.model.save(update_fields=["status"])
        factory = RequestFactory()
        for path in ("/equipment/demo", "/guides/demo", "/packages/demo-kit"):
            with self.subTest(path=path):
                response = app_shell(factory.head(path))
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response["X-Robots-Tag"], "noindex, nofollow")
