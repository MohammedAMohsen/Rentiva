import tempfile
from datetime import timedelta

from django.contrib import admin
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.accounts.models import OperatingVersion, PolicyVersion, StaffAccess, User
from apps.files.models import FileObject
from apps.files.services import cleanup_file
from apps.files.storage import private_storage
from apps.files.tests import image_upload
from apps.rentals.models import Unit

from .models import CatalogStatus, Category, EquipmentModel, ModelImage, Package, Sector
from .services import set_model_status

CATALOG = "/api/v1/catalog/"
STAFF = "/api/v1/staff/catalog/"
UNITS = "/api/v1/staff/units/"


class CatalogSchemaTests(SimpleTestCase):
    def test_available_only_has_boolean_parameter_and_failure_responses(self):
        catalog = SchemaGenerator().get_schema(public=True)["paths"][CATALOG]["get"]
        params = {parameter["name"]: parameter for parameter in catalog["parameters"]}
        self.assertEqual(params["available_only"]["schema"], {"type": "boolean", "default": False})
        page = SchemaGenerator().get_schema(public=True)["components"]["schemas"][
            "PaginatedCatalogModelList"
        ]
        self.assertIn("match_quality", page["required"])
        result = catalog["responses"]["503"]["content"]["application/json"]["schema"]
        self.assertIn("availability_verification_unavailable", result["properties"]["code"]["enum"])

    def test_public_comparison_array_and_facet_parameters(self):
        paths = SchemaGenerator().get_schema(public=True)["paths"]
        compare = paths[f"{CATALOG}compare/"]["get"]
        response = compare["responses"]["200"]["content"]["application/json"]["schema"]
        self.assertEqual(
            response,
            {"type": "array", "items": {"$ref": "#/components/schemas/CatalogDetail"}},
        )
        self.assertNotIn("page", {parameter["name"] for parameter in compare["parameters"]})

        for resource, name in (("categories", "sector"), ("specifications", "category")):
            with self.subTest(resource=resource):
                read = paths[f"{CATALOG}{resource}/"]["get"]
                parameters = {parameter["name"]: parameter for parameter in read["parameters"]}
                self.assertIn("page", parameters)
                self.assertEqual(parameters[name]["in"], "query")
                self.assertEqual(parameters[name]["schema"]["type"], "string")
                self.assertFalse(parameters[name].get("required", False))


class CatalogTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for name, grants in (
            ("manager", ["catalog.manage", "settings.manage"]),
            ("editor", ["catalog.manage"]),
            ("operator", ["operations"]),
            ("support", ["support"]),
            ("finance", ["finance"]),
            ("customer", []),
            ("other", []),
        ):
            actor = User.objects.create_user(
                username=name,
                email=f"{name}@example.test",
                is_staff=name in ("manager", "support"),
            )
            StaffAccess.objects.filter(user=actor).update(grants=grants)
            setattr(cls, name, actor)
        cls.sector = Sector.objects.create(
            slug="photography",
            labels={"ar": "تصوير", "en": "Photography"},
            published=True,
        )
        cls.category = Category.objects.create(
            sector=cls.sector,
            slug="camera",
            labels={"ar": "كاميرات", "en": "Cameras"},
            label_key="كاميرات cameras",
        )
        cls.hidden_sector = Sector.objects.create(
            slug="unlisted",
            labels={"ar": "خاص", "en": "Unlisted"},
        )
        cls.hidden_category = Category.objects.create(
            sector=cls.hidden_sector,
            slug="hidden",
            labels={"ar": "خاص", "en": "Hidden"},
        )

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.public = APIClient()
        self.staff = self.client_for(self.manager)
        response = self.staff.post(
            f"{STAFF}brands/",
            {"slug": "canon", "labels": {"ar": "كانون", "en": "Canon"}},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        self.brand = response.data["id"]

    def client_for(self, actor):
        client = APIClient()
        client.force_authenticate(actor)
        return client

    def create_model(self, slug, *, publish=True, **extra):
        response = self.staff.post(
            STAFF,
            {
                "slug": slug,
                "sku": slug.upper(),
                "category": self.category.pk,
                "brand": self.brand,
                "names": {"ar": "كاميرا ٧", "en": f"Canon {slug}"},
                **extra,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        model_id = response.data["id"]
        if publish:
            price = self.staff.post(
                f"{STAFF}{model_id}/prices/",
                {"daily_minor": 200, "deposit_minor": 900},
                format="json",
            )
            self.assertEqual(price.status_code, 201, price.data)
            changed = self.staff.post(
                f"{STAFF}{model_id}/status/",
                {"status": "published"},
                format="json",
            )
            self.assertEqual(changed.status_code, 200, changed.data)
        return model_id

    def test_public_visibility_before_count_comparison_and_accessories(self):
        visible = self.create_model("first")
        hidden = self.create_model("secret", publish=False)
        self.create_model(
            "second",
            accessories=[
                {"accessory_model": hidden, "relation": "rentable", "quantity": 1},
                {"accessory_model": visible, "relation": "included", "quantity": 2},
            ],
        )
        for actor in (None, self.customer, self.other, self.support, self.finance, self.manager):
            client = self.client_for(actor)
            with self.subTest(actor=actor):
                self.assertEqual(client.get(CATALOG).data["count"], 2)
                self.assertEqual(client.get(CATALOG, {"q": "secret"}).data["count"], 0)
                self.assertEqual(client.get(f"{CATALOG}secret/").status_code, 404)
                self.assertEqual(
                    client.get(f"{CATALOG}second/").data["accessories"][0]["model"], "first"
                )
                self.assertEqual(
                    len(client.get(f"{CATALOG}second/").data["accessories"]),
                    1,
                )
                self.assertEqual(
                    client.get(f"{CATALOG}compare/", {"models": "first,secret"}).status_code,
                    404,
                )
        data = self.public.get(f"{CATALOG}compare/", {"models": "second,first"}).data
        self.assertEqual([item["slug"] for item in data], ["second", "first"])
        self.assertEqual(data[0]["availability"], "not_checked")
        self.assertIsNone(data[0]["price"]["currency"])

    def test_staff_resource_matrix_and_revocation(self):
        model_id = self.create_model("camera-1", publish=False)
        for path in (
            STAFF,
            f"{STAFF}{model_id}/",
            f"{STAFF}{model_id}/prices/",
            f"{STAFF}sectors/",
            f"{STAFF}categories/",
            f"{STAFF}brands/",
            f"{STAFF}tags/",
            f"{STAFF}packages/",
            f"{STAFF}specifications/",
        ):
            self.assertEqual(self.public.get(path).status_code, 401)
            for actor in (self.customer, self.other, self.operator, self.support, self.finance):
                self.assertEqual(self.client_for(actor).get(path).status_code, 403)
            self.assertEqual(self.staff.get(path).status_code, 200)
        operations = self.client_for(self.operator)
        self.assertEqual(self.public.get(UNITS).status_code, 401)
        self.assertEqual(operations.get(UNITS).status_code, 200)
        for actor in (
            self.customer,
            self.other,
            self.editor,
            self.manager,
            self.support,
            self.finance,
        ):
            self.assertEqual(self.client_for(actor).get(UNITS).status_code, 403)
            self.assertEqual(self.client_for(actor).post(UNITS, {}, format="json").status_code, 403)
        staff = self.client_for(self.editor)
        self.assertEqual(staff.get(STAFF).status_code, 200)
        StaffAccess.objects.filter(user=self.editor).update(grants=[])
        self.assertEqual(staff.get(STAFF).status_code, 403)
        self.assertEqual(staff.patch(f"{STAFF}{model_id}/", {}, format="json").status_code, 403)
        with self.assertRaises(PermissionDenied):
            set_model_status(self.editor, model_id, "archived")
        self.assertEqual(EquipmentModel.objects.get(pk=model_id).status, "draft")

    def test_catalog_admin_requires_grant_and_is_read_only(self):
        view = admin.site._registry[EquipmentModel]
        request = RequestFactory().get("/admin/")
        request.user = self.support
        self.assertFalse(view.has_view_permission(request))
        request.user = self.manager
        self.assertTrue(view.has_view_permission(request))
        self.assertFalse(view.has_add_permission(request))
        self.assertFalse(view.has_change_permission(request))
        self.assertFalse(view.has_delete_permission(request))

    def test_mixed_search_normalizes_and_ranks_exact_before_prefix(self):
        self.create_model(
            "camera-70", sku="AX-70", aliases=[{"language": "en", "value": "A7 special"}]
        )
        self.create_model(
            "camera-7", sku="AX-7", aliases=[{"language": "en", "value": "Alpha VII"}]
        )
        for term, expected in (
            (" aX-٧ ", ["camera-7", "camera-70"]),
            ("camEra-7", ["camera-7", "camera-70"]),
            ("كَامِيرا ٧ ALPHA", ["camera-7"]),
            ("alpha vii", ["camera-7"]),
            ("AlphaVII", ["camera-7"]),
            ("AX7", ["camera-7", "camera-70"]),
            ("canon photography missing", []),
        ):
            with self.subTest(term=term):
                data = self.public.get(CATALOG, {"q": term}).data
                self.assertEqual([item["slug"] for item in data["results"]], expected)

    def test_public_lists_filters_and_comparison_use_bounded_queries(self):
        self.create_model("first")
        self.create_model("second")
        # One more than a list without words: whether anything matches as written.
        with self.assertNumQueries(3):
            self.assertEqual(self.public.get(CATALOG, {"q": "canon"}).status_code, 200)
        with self.assertNumQueries(1):
            self.assertEqual(
                self.public.get(f"{CATALOG}compare/", {"models": "first,second"}).status_code,
                200,
            )
        self.assertEqual(self.public.get(CATALOG, {"spec_key": "only"}).status_code, 400)
        self.assertEqual(
            self.public.get(CATALOG, {"price_min": 4, "price_max": 1}).status_code, 400
        )
        self.assertEqual(
            self.public.get(f"{CATALOG}compare/", {"models": "first,first"}).status_code, 400
        )
        self.assertEqual(self.public.get(f"{CATALOG}sectors/").data["count"], 1)
        self.assertEqual(self.public.get(f"{CATALOG}categories/").data["count"], 1)

    def add_model_image(self, model_id, position, **file_values):
        key = f"catalog-test/{model_id}/{position}"
        item = FileObject.objects.create(
            owner=self.manager,
            source_key=f"{key}.upload",
            storage_key=f"{key}.webp",
            expires_at=timezone.now() + timedelta(hours=1),
            **{
                "purpose": FileObject.Purpose.CATALOG_IMAGE,
                "state": FileObject.State.READY,
                **file_values,
            },
        )
        return ModelImage.objects.create(
            model_id=model_id, file=item, position=position,
            labels={"ar": f"صورة {position}", "en": f"Image {position}"},
        )

    def test_card_image_uses_first_eligible_link_or_null_and_matches_detail(self):
        model_id = self.create_model("camera")
        other_id = self.create_model("other-camera")
        self.add_model_image(model_id, 0, state=FileObject.State.PENDING)
        self.add_model_image(model_id, 1, purpose=FileObject.Purpose.AVATAR)
        self.add_model_image(model_id, 2, state=FileObject.State.REJECTED)
        self.add_model_image(model_id, 3, state=FileObject.State.PURGED)
        for path in (
            CATALOG, f"{CATALOG}camera/", f"{CATALOG}compare/?models=camera,other-camera"
        ):
            response = self.public.get(path)
            data = response.data
            item = data[0] if isinstance(data, list) else data.get("results", [data])[0]
            self.assertIsNone(item["card_image"])

        later = self.add_model_image(model_id, 9)
        first = self.add_model_image(model_id, 7)
        self.add_model_image(other_id, 0)
        response = self.public.get(CATALOG, {"q": "camera", "category": "camera"})
        card = next(item for item in response.data["results"] if item["slug"] == "camera")
        expected = {
            "position": 7, "labels": first.labels,
            "url": f"http://testserver{CATALOG}images/{first.file.public_id}/",
            "transparent": None, "small": None, "large": None,
        }
        self.assertEqual(card["card_image"], expected)
        self.assertIn("no-store", response["Cache-Control"])
        detail = self.public.get(f"{CATALOG}camera/").data
        compared = self.public.get(f"{CATALOG}compare/?models=camera,other-camera").data[0]
        self.assertEqual(detail["card_image"], detail["images"][0])
        self.assertEqual(compared["card_image"], expected)
        self.assertEqual([item["position"] for item in detail["images"]], [7, 9])
        ModelImage.objects.filter(pk=first.pk).delete()
        self.assertEqual(self.public.get(f"{CATALOG}camera/").data["card_image"]["position"], 9)
        FileObject.objects.filter(pk=later.file_id).update(state=FileObject.State.REJECTED)
        self.assertIsNone(self.public.get(f"{CATALOG}camera/").data["card_image"])

    def test_card_image_visibility_follows_parent_even_for_staff_readers(self):
        model_id = self.create_model("camera")
        self.add_model_image(model_id, 1)
        for status in (CatalogStatus.DRAFT, CatalogStatus.SUSPENDED, CatalogStatus.ARCHIVED):
            EquipmentModel.objects.filter(pk=model_id).update(status=status)
            for client in (self.public, self.staff):
                with self.subTest(status=status, client=client):
                    self.assertEqual(client.get(CATALOG).data["count"], 0)
        EquipmentModel.objects.filter(pk=model_id).update(status=CatalogStatus.PUBLISHED)
        Category.objects.filter(pk=self.category.pk).update(archived=True)
        self.assertEqual(self.public.get(CATALOG).data["count"], 0)
        Category.objects.filter(pk=self.category.pk).update(archived=False)
        Sector.objects.filter(pk=self.sector.pk).update(published=False)
        self.assertEqual(self.public.get(CATALOG).data["count"], 0)

    def test_card_images_keep_list_queries_bounded_as_page_grows(self):
        for number in range(10):
            model_id = self.create_model(f"camera-{number}")
            self.add_model_image(model_id, 1)
            if number in (0, 9):
                with self.assertNumQueries(2):
                    response = self.public.get(CATALOG)
                self.assertEqual(len(response.data["results"]), number + 1)
                self.assertTrue(all(item["card_image"] for item in response.data["results"]))

    def test_public_search_and_comparison_share_search_scope(self):
        self.create_model("first")
        self.create_model("second")
        comparison = f"{CATALOG}compare/?models=first,second"
        for _ in range(10):
            self.assertEqual(self.public.get(CATALOG, {"q": "canon"}).status_code, 200)
            self.assertEqual(self.public.get(comparison).status_code, 200)
        response = self.public.get(CATALOG, {"q": "canon"})
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)

    def test_category_validates_parent_scope_cycle_and_archive(self):
        response = self.staff.post(
            f"{STAFF}categories/",
            {
                "sector": self.sector.pk,
                "parent": self.hidden_category.pk,
                "slug": "child",
                "labels": {"ar": "فرعي", "en": "Child"},
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        child = Category.objects.create(
            sector=self.sector,
            parent=self.category,
            slug="child",
            labels={"ar": "فرعي", "en": "Child"},
        )
        parent = f"{STAFF}categories/{self.category.pk}/"
        self.assertEqual(
            self.staff.patch(parent, {"parent": child.pk}, format="json").status_code, 400
        )
        self.assertEqual(self.staff.post(f"{parent}archive/").status_code, 400)
        self.assertEqual(self.staff.post(f"{STAFF}categories/{child.pk}/archive/").status_code, 200)
        self.assertEqual(self.staff.post(f"{parent}archive/").status_code, 200)
        self.assertEqual(self.public.get(f"{CATALOG}categories/").data["count"], 0)

    def test_specifications_require_category_type_and_preserve_on_failure(self):
        spec = self.staff.post(
            f"{STAFF}specifications/",
            {
                "category": self.category.pk,
                "key": "weight",
                "labels": {"ar": "وزن", "en": "Weight"},
                "kind": "decimal",
                "unit": "kg",
                "filterable": True,
            },
            format="json",
        )
        self.assertEqual(spec.status_code, 201, spec.data)
        spec_id = spec.data["id"]
        model_id = self.create_model(
            "camera", specifications=[{"definition": spec_id, "value": "2.50"}]
        )
        response = self.staff.patch(
            f"{STAFF}{model_id}/",
            {
                "names": {"ar": "بديل", "en": "Replacement"},
                "specifications": [{"definition": spec_id, "value": "NaN"}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        response = self.staff.patch(
            f"{STAFF}{model_id}/",
            {
                "category": self.hidden_category.pk,
                "specifications": [{"definition": spec_id, "value": "2.5"}],
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        public = self.public.get(f"{CATALOG}camera/").data
        self.assertEqual(public["specifications"][0]["value"], "2.5")
        self.assertEqual(public["names"]["en"], "Canon camera")
        self.assertEqual(
            self.public.get(CATALOG, {"spec_key": "weight", "spec_value": "٢.٥"}).data["count"], 1
        )

    def test_price_versions_immutable_ordered_and_repeated_request(self):
        model_id = self.create_model("camera")
        self.create_model("cheap", publish=False)
        path = f"{STAFF}{model_id}/prices/"
        values = {"daily_minor": 50, "deposit_minor": 20, "version": 99}
        self.assertEqual(self.staff.post(path, values, format="json").data["version"], 2)
        self.assertEqual(self.staff.post(path, values, format="json").data["version"], 2)
        values["deposit_minor"] = -1
        self.assertEqual(self.staff.post(path, values, format="json").status_code, 400)
        prices = self.staff.get(path).data["results"]
        self.assertEqual(
            [(price["version"], price["daily_minor"]) for price in prices], [(2, "50"), (1, "200")]
        )
        self.assertEqual(self.public.get(CATALOG, {"price_max": 49}).data["count"], 0)
        self.assertEqual(self.public.get(CATALOG, {"price_max": 50}).data["count"], 1)

    def test_catalog_and_staff_price_outputs_use_decimal_strings(self):
        model_id = self.create_model("camera")
        self.create_model("lens")
        price_path = f"{STAFF}{model_id}/prices/"
        created = self.staff.post(
            price_path, {"daily_minor": "250", "deposit_minor": "1000"}, format="json"
        )
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(
            (created.data["daily_minor"], created.data["deposit_minor"]), ("250", "1000")
        )
        public = self.public.get(CATALOG).data["results"]
        detail = self.public.get(f"{CATALOG}camera/").data
        comparison = self.public.get(f"{CATALOG}compare/", {"models": "camera,lens"}).data
        for row in [*public, detail, *comparison]:
            for field in ("daily_minor", "deposit_minor"):
                self.assertIsInstance(row["price"][field], str)
                self.assertTrue(row["price"][field].isascii())
                self.assertTrue(row["price"][field].isdecimal())
        for price in self.staff.get(price_path).data["results"]:
            self.assertIsInstance(price["daily_minor"], str)
            self.assertIsInstance(price["deposit_minor"], str)
        for amount in ("-1", "2147483648", "1.5"):
            invalid = self.staff.post(
                price_path, {"daily_minor": amount, "deposit_minor": "1000"}, format="json"
            )
            self.assertEqual(invalid.status_code, 400, invalid.data)

    def test_package_versions_preserve_components_and_hide_when_component_is_archived(self):
        model_id = self.create_model("camera")
        other_id = self.create_model("lens")
        values = {
            "slug": "kit",
            "labels": {"ar": "حزمة", "en": "Kit"},
            "components": [
                {"model": model_id, "quantity": 1, "essential": True},
                {"model": other_id, "quantity": 2, "essential": False},
            ],
        }
        created = self.staff.post(f"{STAFF}packages/", values, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        package_id = created.data["id"]
        path = f"{STAFF}packages/{package_id}/"
        self.assertEqual(self.public.get(f"{CATALOG}packages/kit/").status_code, 404)
        self.assertEqual(
            self.staff.post(f"{path}status/", {"status": "published"}, format="json").status_code,
            200,
        )
        values["components"][0]["quantity"] = 3
        updated = self.staff.put(path, values, format="json")
        self.assertEqual(updated.data["current_version"]["version"], 2)
        original = Package.objects.get(pk=package_id).versions.get(version=1)
        self.assertEqual(original.components.get(model_id=model_id).quantity, 1)
        public = self.public.get(f"{CATALOG}packages/kit/").data["current_version"]
        self.assertEqual(public["components"][0]["quantity"], 3)
        self.assertFalse(public["components"][1]["essential"])
        self.staff.post(f"{STAFF}{model_id}/status/", {"status": "archived"}, format="json")
        self.assertEqual(self.public.get(f"{CATALOG}packages/").data["count"], 0)
        self.assertEqual(self.public.get(f"{CATALOG}packages/kit/").status_code, 404)
        self.assertEqual(self.staff.get(f"{STAFF}{model_id}/").data["status"], "archived")
        self.assertEqual(self.staff.delete(f"{STAFF}{model_id}/").status_code, 405)

    def test_policy_and_pickup_versions_are_allowlisted_and_closed(self):
        self.assertIsNone(self.public.get("/api/v1/policies/current/").data["policy"])
        for address in ("First", "Second"):
            response = self.staff.post(
                "/api/v1/staff/settings/",
                {
                    "configuration": {"pickup_address": address},
                    "terms": {"ar": "شروط", "en": f"{address} terms"},
                },
                format="json",
            )
            self.assertEqual(response.status_code, 201, response.data)
        previous = OperatingVersion.objects.order_by("id").first()
        self.assertEqual(previous.policy.terms["en"], "First terms")
        self.assertEqual(PolicyVersion.objects.count(), 2)
        data = self.public.get("/api/v1/policies/current/").data
        self.assertEqual(data["policy"]["terms"]["en"], "Second terms")
        self.assertEqual(data["pickup"]["pickup_address"], "Second")
        self.assertFalse(self.public.get("/api/v1/operating-status/").data["rentals_enabled"])

    def test_catalog_images_require_owner_purpose_current_publication_and_verified_bytes(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            override_settings(PRIVATE_MEDIA_ROOT=directory),
        ):
            self.exercise_image_access()

    def exercise_image_access(self):
        model_id = self.create_model("camera")
        path = f"{STAFF}{model_id}/images/1/"
        rejected = self.client_for(self.customer).post(
            "/api/v1/files/",
            {"purpose": "catalog_image", "file": image_upload()},
            format="multipart",
        )
        self.assertEqual(rejected.status_code, 403)
        with self.captureOnCommitCallbacks(execute=True):
            uploaded = self.staff.post(
                "/api/v1/files/",
                {"purpose": "catalog_image", "file": image_upload()},
                format="multipart",
            )
        self.assertEqual(uploaded.status_code, 202, uploaded.data)
        file_id = uploaded.data["id"]
        public_path = f"{CATALOG}images/{file_id}/"
        self.assertEqual(self.public.get(public_path).status_code, 404)
        preview = self.staff.get(f"/api/v1/files/{file_id}/").data["preview"]
        header = {"HTTP_X_FILE_REFERENCE": preview["download_reference"]}
        self.assertEqual(self.public.get(preview["url"], **header).status_code, 401)
        self.assertEqual(
            self.client_for(self.editor).get(preview["url"], **header).status_code, 404
        )
        self.assertEqual(
            self.client_for(self.operator).get(preview["url"], **header).status_code, 403
        )
        self.assertEqual(self.staff.get(preview["url"]).status_code, 404)
        derivative = self.staff.get(preview["url"], **header)
        self.assertEqual(derivative["Cache-Control"], "private, no-store")
        self.assertTrue(b"".join(derivative.streaming_content).startswith(b"RIFF"))
        for actor in (self.customer, self.other, self.editor):
            self.assertEqual(
                self.client_for(actor).get(f"/api/v1/files/{file_id}/").status_code, 404
            )
        self.assertEqual(
            self.client_for(self.editor).put(path, {"file_id": file_id}, format="json").status_code,
            404,
        )
        self.assertEqual(
            self.staff.patch(
                "/api/v1/profile/me/",
                {"avatar_file": file_id},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(self.staff.put(path, {"file_id": file_id}, format="json").status_code, 200)
        detail = self.public.get(f"{CATALOG}camera/")
        self.assertEqual(detail.status_code, 200)
        self.assertTrue(detail.data["images"][0]["url"].endswith(public_path))
        self.assertEqual(
            self.public.get(CATALOG).data["results"][0]["card_image"],
            detail.data["images"][0],
        )
        image = self.public.get(public_path)
        self.assertEqual(image.status_code, 200)
        self.assertEqual(image["Cache-Control"], "public, max-age=0, must-revalidate")
        self.assertEqual(image["Content-Type"], "image/webp")
        self.assertTrue(b"".join(image.streaming_content).startswith(b"RIFF"))
        self.assertEqual(
            self.public.get(public_path, HTTP_IF_NONE_MATCH=image["ETag"]).status_code, 304
        )
        self.assertEqual(self.staff.get(f"/api/v1/files/{file_id}/download/").status_code, 404)
        item = FileObject.objects.get(public_id=file_id)
        FileObject.objects.filter(pk=item.pk).update(expires_at=timezone.now() - timedelta(hours=1))
        self.assertFalse(cleanup_file(item.pk))
        private_storage().delete(item.storage_key)
        self.assertEqual(self.public.get(public_path).status_code, 503)
        self.assertEqual(
            self.staff.post(
                f"{STAFF}{model_id}/status/",
                {"status": "archived"},
                format="json",
            ).status_code,
            200,
        )
        self.assertEqual(
            self.public.get(public_path, HTTP_IF_NONE_MATCH=image["ETag"]).status_code, 404
        )
        self.assertEqual(self.public.get(CATALOG).data["count"], 0)

    def test_bad_image_cannot_replace_ready_link(self):
        with (
            tempfile.TemporaryDirectory() as directory,
            override_settings(PRIVATE_MEDIA_ROOT=directory),
        ):
            model_id = self.create_model("camera")
            with self.captureOnCommitCallbacks(execute=True):
                response = self.staff.post(
                    "/api/v1/files/",
                    {
                        "purpose": "catalog_image",
                        "file": SimpleUploadedFile("spoof.png", b"fake", content_type="image/png"),
                    },
                    format="multipart",
                )
            file_id = response.data["id"]
            self.assertEqual(self.staff.get(f"/api/v1/files/{file_id}/").status_code, 422)
            link = self.staff.put(
                f"{STAFF}{model_id}/images/1/", {"file_id": file_id}, format="json"
            )
            self.assertEqual(link.status_code, 409)
            self.assertEqual(self.public.get(f"{CATALOG}camera/").data["images"], [])

    def test_operations_units_and_block_history_are_private_and_bounded(self):
        model_id = self.create_model("camera")
        operations = self.client_for(self.operator)
        response = operations.post(
            UNITS, {"model": model_id, "asset_no": "PRIVATE-01"}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        unit_path = f"{UNITS}{response.data['id']}/"
        self.assertEqual(self.client_for(self.customer).get(unit_path).status_code, 403)
        blocks = f"{unit_path}blocks/"
        values = {
            "starts_at": "2026-11-10T09:00:00Z",
            "ends_at": "2026-11-10T10:00:00Z",
            "kind": "maintenance",
            "reason": "PRIVATE reason",
        }
        created = operations.post(blocks, values, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(
            operations.post(blocks, values, format="json").data["id"], created.data["id"]
        )
        self.assertEqual(operations.get(blocks).data["count"], 1)
        self.assertEqual(
            operations.post(
                blocks,
                {**values, "ends_at": values["starts_at"]},
                format="json",
            ).status_code,
            400,
        )
        self.assertEqual(
            operations.patch(unit_path, {"physical_state": "retired"}, format="json").status_code,
            200,
        )
        self.assertEqual(operations.post(blocks, values, format="json").status_code, 400)
        self.assertIsNotNone(Unit.objects.get(asset_no="PRIVATE-01").retired_at)
        cancel = f"{blocks}{created.data['id']}/cancel/"
        self.assertEqual(operations.post(cancel).status_code, 200)
        self.assertEqual(operations.post(cancel).status_code, 200)
        self.assertIsNotNone(operations.get(blocks).data["results"][0]["cancelled_at"])
        self.assertNotIn("PRIVATE", self.public.get(f"{CATALOG}camera/").content.decode())
