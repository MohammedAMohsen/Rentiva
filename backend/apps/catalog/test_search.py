import json
from datetime import UTC, date, datetime
from unittest.mock import patch

from django.conf import settings
from django.db import connection
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import StaffAccess, User
from apps.accounts.operating import publish_operating_version
from apps.rentals.availability import Availability
from apps.rentals.management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY
from apps.rentals.models import Unit, UnitBlock

from .models import (
    Brand,
    Category,
    EquipmentModel,
    ModelAccessory,
    ModelAlias,
    ModelPriceVersion,
    Package,
    PackageComponent,
    PackageVersion,
    Sector,
)
from .queries import model_cards
from .search import approximate_search, search_catalog
from .validation import search_key

CATALOG = "/api/v1/catalog/"
DEMO = settings.BASE_DIR / "demo"
NOW = datetime(2026, 11, 9, 6, tzinfo=UTC)
MONDAY = {"start_date": "2026-11-09", "end_date": "2026-11-09"}


def read(path):
    return json.loads((DEMO / path).read_text(encoding="utf-8"))


def label(model, slug, labels, **fields):
    if model is not Sector:
        fields["label_key"] = search_key(" ".join(labels.values()))
    return model.objects.create(slug=slug, labels=labels, **fields)


class DemoCatalogSearchTests(TestCase):
    """Search the demo catalog with queries written by someone who never saw this code."""

    @classmethod
    def setUpTestData(cls):
        data = read("catalog.json")
        sectors = {
            row["slug"]: label(Sector, row["slug"], row["labels"], published=True)
            for row in data["sectors"]
        }
        categories = {
            row["slug"]: label(
                Category, row["slug"], row["labels"], sector=sectors[row["sector"]]
            )
            for row in data["categories"]
        }
        brands = {
            row["slug"]: label(Brand, row["slug"], {"ar": row["name"], "en": row["name"]})
            for row in data["brands"]
        }
        for row in data["items"]:
            sku = row["slug"].upper()
            model = EquipmentModel.objects.create(
                slug=row["slug"], sku=sku, sku_key=search_key(sku), names=row["names"],
                name_ar_key=search_key(row["names"]["ar"]),
                name_en_key=search_key(row["names"]["en"]),
                category=categories[row["category"]], brand=brands[row["brand"]],
                status="published",
            )
            ModelPriceVersion.objects.create(
                model=model, version=1, daily_minor=row["daily_usd"] * 100, deposit_minor=0
            )
            ModelAlias.objects.bulk_create(
                ModelAlias(
                    model=model, language=language, value=value,
                    normalized_value=search_key(value),
                )
                for language, values in row["aliases"].items()
                for value in values
            )

    def search(self, query, **filters):
        found, quality = search_catalog(model_cards(), {"q": query, **filters})
        return [model.slug for model in found], quality

    def test_nine_in_ten_queries_find_the_right_item_in_the_first_three(self):
        for name in ("main", "holdout"):
            with self.subTest(queries=name):
                cases = read(f"search_queries/{name}.json")
                missed = [
                    case["id"] for case in cases
                    if not set(self.search(case["q"])[0][:3]) & set(case["expected"])
                ]
                self.assertLessEqual(len(missed), len(cases) / 10, missed)

    def test_equipment_the_shop_does_not_have_is_never_a_good_match(self):
        for case in read("search_queries/absent.json"):
            with self.subTest(query=case["q"]):
                self.assertIn(self.search(case["q"])[1], ("weak", "none"))

    def test_a_distant_guess_is_never_a_good_match(self):
        for query in ("fridge", "wedding", "oven", "microwave", "canoe", "fishing", "سيف"):
            with self.subTest(query=query):
                self.assertIn(self.search(query)[1], ("weak", "none"))

    def test_partial_matches_do_not_join_results_that_match_every_word(self):
        # Otherwise a filter that removes the full match would leave a good label on the rest.
        full, partial = EquipmentModel.objects.order_by("pk")[:2]
        scores = {full.pk: 0.9, partial.pk: 0.8}
        with patch("apps.catalog.search.score_models", return_value=(scores, {full.pk}, set())):
            self.assertEqual(self.search("zzzz"), ([full.slug], "good"))
        with patch("apps.catalog.search.score_models", return_value=(scores, set(), set())):
            self.assertEqual(self.search("zzzz"), ([full.slug, partial.slug], "weak"))

    def test_a_category_comes_before_a_part_of_another_items_alias(self):
        cameras = {"cameras", "video-cameras", "action-cameras"}
        lights = {"lighting", "light-power"}
        for query, categories in (
            # As written, in both languages, singular and plural.
            ("camera", cameras), ("cameras", cameras), ("كاميرا", cameras), ("الكاميرات", cameras),
            ("video", {"video-cameras"}), ("drones", {"drones"}), ("lens", {"lenses"}),
            ("عدسة", {"lenses"}), ("light", lights), ("إضاءة", lights), ("tripods", {"tripods"}),
            ("drill", {"drilling"}), ("تكسير", {"drilling"}), ("قص", {"cutting"}),
            ("كهرباء", {"generators"}), ("كهربا", {"generators"}),
            ("مولد", {"generators"}), ("تنظيف", {"cleaning"}),
            ("welding", {"welding"}), ("دهان", {"finishing"}), ("قياس", {"measuring"}),
            ("microphone", {"microphones"}), ("mixer", {"mixers"}), ("تسجيل", {"recording"}),
            ("speaker", {"speakers"}), ("سماعة", {"speakers"}), ("dj", {"dj"}), ("دي جي", {"dj"}),
            ("عرض", {"projection"}), ("radio", {"crew-radios", "navigation"}),
            ("خيام", {"tents"}), ("ملاحة", {"navigation"}), ("طبخ", {"cooking"}),
            ("ماء", {"water"}), ("power", {"light-power"}), ("sleep", {"bags-sleep"}),
            ("garden", {"garden"}), ("stargazing", {"stargazing"}),
            # Misspelled.
            ("camra", cameras), ("كامرا", cameras), ("كميرا", cameras), ("عدصة", {"lenses"}),
            ("genrator", {"generators"}), ("مكروفون", {"microphones"}), ("speker", {"speakers"}),
        ):
            with self.subTest(query=query):
                found, _ = search_catalog(model_cards(), {"q": query})
                matches = [model.category.slug in categories for model in found]
                self.assertTrue(matches and matches[0], [model.slug for model in found])
                self.assertEqual(matches, sorted(matches, reverse=True))

    def test_the_closest_name_stays_first_inside_the_category(self):
        for query, first in (
            ("camera", "canon-eos-r6-mark-ii-kit"), ("نوم", "therm-a-rest-mattress"),
            ("record", "zoom-h5"), ("drill", "makita-ddf485"), ("طبخ", "trangia-stove-set"),
        ):
            with self.subTest(query=query):
                self.assertEqual(self.search(query)[0][0], first)

    def test_a_whole_alias_still_comes_before_the_category(self):
        self.assertEqual(self.search("camera stand")[0][0], "manfrotto-190xb")
        self.assertEqual(self.search("camera drone")[0][0], "dji-mavic-3-pro")

    def test_database_reads_arabic_letters(self):
        # A database created with the "C" locale would ignore every Arabic word.
        with connection.cursor() as cursor:
            cursor.execute("SELECT show_trgm('كانون')")
            self.assertTrue(cursor.fetchone()[0])

    def test_final_letters_count_as_the_same_letter(self):
        self.assertEqual(self.search("سماعه راس"), self.search("سماعة رأس"))
        self.assertEqual(self.search("مايك لاسلكى"), self.search("مايك لاسلكي"))
        self.assertEqual(self.search("سماعه راس")[1], "good")

    def test_words_that_match_as_written_never_bring_approximate_results(self):
        with patch("apps.catalog.search.approximate_search", wraps=approximate_search) as approx:
            self.assertEqual(self.search("SM58"), (["shure-sm58"], "good"))
            approx.assert_not_called()
            self.assertEqual(self.search("projecter"), (["epson-eb-u04"], "weak"))
            approx.assert_called_once()

    def test_the_article_and_preposition_do_not_hide_an_item(self):
        self.assertIn("epson-eb-u04", self.search("البروجكتر")[0])
        self.assertIn("campingaz-bleuet-micro-plus", self.search("موقد للتخييم")[0])

    def test_a_wrong_number_is_reported_as_weak_instead_of_guessed(self):
        self.assertEqual(self.search("sm59"), ([], "none"))
        found, quality = self.search("hilti te 71")
        self.assertIn("hilti-te-70", found)
        self.assertEqual(quality, "weak")

    def test_filters_and_price_order_apply_to_approximate_results(self):
        found, _ = self.search("مكيتا", ordering="price")
        prices = [
            EquipmentModel.objects.get(slug=slug).prices.get().daily_minor for slug in found
        ]
        self.assertEqual(len(found), 3)
        self.assertEqual(prices, sorted(prices))
        self.assertEqual(self.search("مكيتا", category="drilling")[0], ["makita-ddf485"])
        self.assertEqual(self.search("مكيتا", sector="photography"), ([], "none"))

    def test_a_hidden_item_stays_hidden_from_a_misspelled_search(self):
        EquipmentModel.objects.filter(slug="epson-eb-u04").update(status="suspended")
        self.assertEqual(self.search("projecter"), ([], "none"))

    def test_symbols_alone_find_nothing(self):
        for query in ("؟؟؟", "%", "_", "\\", "' OR 1=1 --"):
            with self.subTest(query=query):
                self.assertNotEqual(self.search(query)[1], "good")

    def test_response_tells_how_well_the_results_answer(self):
        client = APIClient()
        for query, quality in (
            ({}, None), ({"q": "  "}, None), ({"q": "drill"}, "good"),
            ({"q": "projecter"}, "weak"), ({"q": "سقالة"}, "none"),
        ):
            with self.subTest(query=query):
                response = client.get(CATALOG, query)
                self.assertEqual(response.data["match_quality"], quality)
        second_page = client.get(CATALOG, {"q": "a", "page": 2})
        self.assertEqual(second_page.data["match_quality"], "good")


class DiscoveryTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        manager = User.objects.create_user(username="manager", email="manager@example.test")
        StaffAccess.objects.filter(user=manager).update(grants=["settings.manage"])
        publish_operating_version(
            manager, {"calendar": DEMO_CALENDAR, "currency": DEMO_CURRENCY},
            terms={"en": "Terms", "ar": "شروط"},
        )
        sector = label(Sector, "tools", {"ar": "أدوات", "en": "Tools"}, published=True)
        cls.category = label(
            Category, "drills", {"ar": "مثاقب", "en": "Drills"}, sector=sector
        )
        cls.other_category = label(
            Category, "vacuums", {"ar": "مكانس", "en": "Vacuums"}, sector=sector
        )
        cls.brand = label(Brand, "acme", {"ar": "أكمي", "en": "Acme"})
        cls.item = cls.create_model("item", 1000)
        cls.unit = Unit.objects.get(model=cls.item)

    def setUp(self):
        self.client = APIClient()
        clock = patch("apps.catalog.views.timezone.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)

    @classmethod
    def create_model(cls, slug, price, *, category=None, units=1, status="published"):
        model = EquipmentModel.objects.create(
            slug=slug, sku=slug.upper(), sku_key=slug, names={"ar": slug, "en": slug},
            name_ar_key=slug, name_en_key=slug, category=category or cls.category,
            brand=cls.brand, status=status,
        )
        if price is not None:
            ModelPriceVersion.objects.create(
                model=model, version=1, daily_minor=price, deposit_minor=0
            )
        for number in range(units):
            Unit.objects.create(model=model, asset_no=f"{slug}-{number}")
        return model

    def block(self, unit, start, end):
        UnitBlock.objects.create(unit=unit, reason="Service", period=DateTimeTZRange(start, end))

    def options(self, slug="item", **query):
        return self.client.get(f"{CATALOG}{slug}/availability/", {**MONDAY, **query})

    def test_available_item_needs_no_other_options(self):
        self.create_model("similar", 900)
        data = self.options().data
        self.assertEqual(data["availability"], "available")
        self.assertEqual(
            (data["next_available"], data["searched_until"], data["alternatives"]),
            (None, None, []),
        )

    def test_nearest_period_keeps_the_length_and_skips_closed_days(self):
        # Free again on Thursday evening. Friday and Saturday are closed.
        self.block(self.unit, NOW, datetime(2026, 11, 12, 18, tzinfo=UTC))
        data = self.options(end_date="2026-11-10").data
        self.assertEqual(data["availability"], "unavailable")
        self.assertEqual(
            data["next_available"], {"start_date": "2026-11-15", "end_date": "2026-11-16"}
        )
        self.assertEqual(data["searched_until"], "2026-11-15")

    def test_no_period_is_promised_beyond_the_horizon_or_the_stock(self):
        self.block(self.unit, NOW, datetime(2027, 6, 1, tzinfo=UTC))
        data = self.options().data
        self.assertIsNone(data["next_available"])
        self.assertEqual(data["searched_until"], date(2027, 1, 7).isoformat())
        with patch("apps.catalog.discovery.date_availability") as check:
            data = self.options(quantity=2).data
            check.assert_not_called()
        self.assertEqual((data["next_available"], data["searched_until"]), (None, None))

    def test_a_day_that_could_not_be_verified_ends_the_search(self):
        self.block(self.unit, NOW, datetime(2026, 11, 10, 18, tzinfo=UTC))
        unknown = (1, None, {}, {self.item.pk: Availability("verification_unavailable")})
        taken = (1, None, {}, {self.item.pk: Availability("unavailable")})
        for answers, searched_until in (([unknown], None), ([taken, unknown], "2026-11-10")):
            with (
                self.subTest(answers=len(answers)),
                patch("apps.catalog.discovery.date_availability", side_effect=answers),
            ):
                data = self.options().data
                self.assertIsNone(data["next_available"])
                self.assertEqual(data["searched_until"], searched_until)

    def test_alternatives_are_available_priced_and_closest_in_price(self):
        self.block(self.unit, NOW, datetime(2026, 11, 10, 6, tzinfo=UTC))
        self.create_model("dear", 5000)
        self.create_model("close", 1100)
        self.create_model("cheaper", 700)
        self.create_model("no-units", 1000, units=0)
        self.create_model("no-price", None)
        self.create_model("draft", 1000, status="draft")
        self.create_model("vacuum", 1000, category=self.other_category)
        data = self.options().data
        self.assertEqual(
            [model["slug"] for model in data["alternatives"]], ["close", "cheaper", "dear"]
        )
        self.assertEqual(
            {model["availability"] for model in data["alternatives"]}, {"available"}
        )

    def test_options_need_dates_and_a_published_item(self):
        response = self.client.get(f"{CATALOG}item/availability/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"start_date", "end_date"})
        self.create_model("draft", 1000, status="draft")
        self.assertEqual(self.options("draft").status_code, 404)

    def rented_with(self, slug="item", **query):
        response = self.client.get(f"{CATALOG}{slug}/rented-with/", query)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def package(self, slug, *models):
        package = Package.objects.create(slug=slug, status="published")
        version = PackageVersion.objects.create(
            package=package, version=1, labels={"ar": slug, "en": slug}
        )
        PackageComponent.objects.bulk_create(
            PackageComponent(package_version=version, model=model, quantity=1, essential=True)
            for model in models
        )
        package.current_version = version
        package.save()
        return package

    def test_rented_with_lists_accessories_then_package_partners(self):
        accessory, once, twice, included, hidden, unpriced = (
            self.create_model("z-accessory", 100), self.create_model("a-once", 100),
            self.create_model("b-twice", 100), self.create_model("included", 100),
            self.create_model("hidden", 100, status="suspended"),
            self.create_model("unpriced", None),
        )
        for model, relation in (
            (accessory, "rentable"), (included, "included"), (hidden, "rentable"),
            (unpriced, "rentable"),
        ):
            ModelAccessory.objects.create(
                model=self.item, accessory_model=model, relation=relation, quantity=1
            )
        self.package("first", self.item, once, twice)
        self.package("second", self.item, twice)
        self.package("unrelated", included, once)
        # A package with a hidden component is not offered, so its partners do not count.
        self.package("broken", self.item, hidden, included)
        self.assertEqual(
            [model["slug"] for model in self.rented_with()], ["z-accessory", "b-twice", "a-once"]
        )
        with self.assertNumQueries(2):
            self.assertEqual(self.rented_with()[0]["availability"], "not_checked")
        self.assertEqual(self.rented_with(**MONDAY)[0]["availability"], "available")
        self.assertEqual(self.rented_with("z-accessory"), [])

    def test_only_the_current_package_version_counts(self):
        partner = self.create_model("partner", 100)
        package = self.package("kit", self.item, partner)
        package.current_version = PackageVersion.objects.create(
            package=package, version=2, labels={"ar": "kit", "en": "kit"}
        )
        package.save()
        self.assertEqual(self.rented_with(), [])
