from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import StaffAccess, User
from apps.files.models import FileObject
from apps.rentals.models import Unit

from .images import link_model_image
from .models import (
    Brand,
    CatalogStatus,
    Category,
    EquipmentModel,
    ModelPriceVersion,
    Sector,
    SpecDefinition,
    SpecValue,
    Tag,
)
from .services import set_model_status

CATALOG = "/api/v1/catalog/"
PACKAGES = "/api/v1/staff/catalog/packages/"


class CatalogReviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sector = Sector.objects.create(
            slug="tools",
            labels={"ar": "أدوات", "en": "Tools"},
            published=True,
        )
        cls.category = Category.objects.create(
            sector=sector,
            slug="power-tools",
            labels={"ar": "أدوات كهربائية", "en": "Power tools"},
            label_key="ادوات كهربائية power tools",
        )
        cls.brand = Brand.objects.create(
            slug="rentiva",
            labels={"ar": "رينتيفا", "en": "Rentiva"},
            label_key="رينتيفا rentiva",
        )
        cls.manager = User.objects.create_user(username="manager", email="catalog@example.test")
        StaffAccess.objects.filter(user=cls.manager).update(grants=["catalog.manage"])

    def create_model(self, slug, brand=None):
        model = EquipmentModel.objects.create(
            slug=slug,
            sku=slug.upper(),
            sku_key=slug,
            category=self.category,
            brand=brand or self.brand,
            names={"ar": "معدة", "en": "Equipment"},
            name_ar_key="معدة",
            name_en_key="equipment",
            status=CatalogStatus.PUBLISHED,
        )
        ModelPriceVersion.objects.create(model=model, version=1, daily_minor=100, deposit_minor=500)
        return model

    def test_brand_match_ranks_ahead_of_tag_match(self):
        matching_brand = Brand.objects.create(
            slug="hammer",
            labels={"ar": "هامر", "en": "Hammer"},
            label_key="هامر hammer",
        )
        self.create_model("z-first", matching_brand)
        tag_only = self.create_model("a-second")
        tag_only.tags.add(
            Tag.objects.create(
                slug="hammer",
                labels={"ar": "مطرقة", "en": "Hammer"},
                label_key="مطرقة hammer",
            )
        )

        response = APIClient().get(CATALOG, {"q": "hammer"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["slug"] for item in response.data["results"]], ["z-first", "a-second"]
        )

    def test_decimal_specification_filter_matches_equivalent_input(self):
        model = self.create_model("decimal-scale")
        definition = SpecDefinition.objects.create(
            category=self.category,
            key="scale",
            labels={"ar": "مقياس", "en": "Scale"},
            kind=SpecDefinition.Kind.DECIMAL,
            filterable=True,
        )
        SpecValue.objects.create(
            model=model,
            definition=definition,
            value="2.5",
            normalized_value="2.5",
        )
        text_model = self.create_model("text-scale")
        text_category = Category.objects.create(
            sector=self.category.sector,
            slug="display-tools",
            labels={"ar": "عرض", "en": "Display"},
            label_key="عرض display",
        )
        text_model.category = text_category
        text_model.save(update_fields=["category"])
        text_definition = SpecDefinition.objects.create(
            category=text_category,
            key="scale",
            labels={"ar": "مقياس", "en": "Scale"},
            kind=SpecDefinition.Kind.TEXT,
            filterable=True,
        )
        SpecValue.objects.create(
            model=text_model,
            definition=text_definition,
            value="2.5",
            normalized_value="2.5",
        )

        response = APIClient().get(CATALOG, {"spec_key": "scale", "spec_value": "٢.٥٠"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["slug"] for item in response.data["results"]], [model.slug])

    def test_identical_package_replacement_keeps_current_version(self):
        model = self.create_model("package-equipment")
        client = APIClient()
        client.force_authenticate(self.manager)
        payload = {
            "slug": "kit",
            "labels": {"ar": "حزمة", "en": "Kit"},
            "components": [{"model": model.pk, "quantity": 1, "essential": True}],
        }
        initial = client.post(PACKAGES, payload, format="json")
        self.assertEqual(initial.status_code, 201)
        detail = f"{PACKAGES}{initial.data['id']}/"
        payload["components"][0]["quantity"] = 2

        first = client.put(detail, payload, format="json")
        retry = client.put(detail, payload, format="json")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(retry.status_code, 200)
        self.assertEqual(first.data["current_version"]["version"], 2)
        self.assertEqual(retry.data["current_version"], first.data["current_version"])

    def test_oversized_block_id_returns_not_found(self):
        StaffAccess.objects.filter(user=self.manager).update(grants=["operations"])
        unit = Unit.objects.create(model=self.create_model("unit-model"), asset_no="unit-01")
        client = APIClient()
        client.force_authenticate(self.manager)
        oversized_id = "9" * 4400

        response = client.post(f"/api/v1/staff/units/{unit.pk}/blocks/{oversized_id}/cancel/")

        self.assertEqual(response.status_code, 404)


class CatalogPublicationRaceTests(TransactionTestCase):
    def test_detail_cannot_read_image_linked_after_suspension(self):
        self.check_publication_snapshot("camera/")

    def test_list_cannot_read_image_linked_after_suspension(self):
        self.check_publication_snapshot("")

    def check_publication_snapshot(self, suffix):
        sector = Sector.objects.create(
            slug="tools", labels={"ar": "أدوات", "en": "Tools"}, published=True
        )
        category = Category.objects.create(
            sector=sector, slug="tools", labels={"ar": "أدوات", "en": "Tools"}
        )
        brand = Brand.objects.create(slug="rentiva", labels={"ar": "رينتيفا", "en": "Rentiva"})
        model = EquipmentModel.objects.create(
            slug="camera",
            sku="CAM",
            sku_key="cam",
            category=category,
            brand=brand,
            names={"ar": "كاميرا", "en": "Camera"},
            status=CatalogStatus.PUBLISHED,
        )
        ModelPriceVersion.objects.create(model=model, version=1, daily_minor=100, deposit_minor=500)
        editor = User.objects.create_user(username="editor", email="editor@example.test")
        StaffAccess.objects.filter(user=editor).update(grants=["catalog.manage"])
        upload = FileObject.objects.create(
            owner=editor,
            purpose=FileObject.Purpose.CATALOG_IMAGE,
            state=FileObject.State.READY,
            source_key="test/quarantine.upload",
            storage_key="test/derivative.webp",
            expires_at=timezone.now() + timedelta(hours=1),
        )
        labels = {"ar": "مسودة داخلية", "en": "Unpublished draft"}
        crossed_boundary = False

        def suspend_and_link():
            try:
                set_model_status(editor, model.pk, CatalogStatus.SUSPENDED)
                link_model_image(editor, model.pk, 1, upload.public_id, labels)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:

            def write_after_detail_select(execute, sql, params, many, context):
                nonlocal crossed_boundary
                result = execute(sql, params, many, context)
                if not crossed_boundary and '"catalog_modelpriceversion"' in sql:
                    crossed_boundary = True
                    pool.submit(suspend_and_link).result(timeout=5)
                return result

            with connection.execute_wrapper(write_after_detail_select):
                response = APIClient().get(f"{CATALOG}{suffix}")

        self.assertTrue(crossed_boundary)
        self.assertIn(response.status_code, (200, 404))
        self.assertNotContains(response, labels["en"], status_code=response.status_code)
        self.assertNotContains(response, str(upload.public_id), status_code=response.status_code)
        self.assertEqual(model.images.get().file_id, upload.pk)
        self.assertEqual(APIClient().get(f"{CATALOG}{model.slug}/").status_code, 404)
