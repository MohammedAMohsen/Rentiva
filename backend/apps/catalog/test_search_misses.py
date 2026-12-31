from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import DatabaseError, connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditEvent
from apps.wallet.test_fixtures import account

from . import search_misses
from .models import Brand, Category, EquipmentModel, ModelAlias, SearchMiss, Sector
from .tasks import forget_old_searches

CATALOG = "/api/v1/catalog/"
URL = "/api/v1/staff/search-misses/"


class SearchMissTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        sector = Sector.objects.create(
            slug="trips", labels={"ar": "رحلات", "en": "Trips"}, published=True
        )
        category = Category.objects.create(
            slug="tents", labels={"ar": "خيام", "en": "Tents"}, label_key="خيام tents",
            sector=sector,
        )
        brand = Brand.objects.create(
            slug="acme", labels={"ar": "أكمي", "en": "Acme"}, label_key="اكمي acme"
        )
        cls.tent = EquipmentModel.objects.create(
            slug="ridge", sku="RIDGE", sku_key="ridge", names={"ar": "خيمة جبلية", "en": "Ridge"},
            name_ar_key="خيمة جبلية", name_en_key="ridge", category=category, brand=brand,
            status="published",
        )
        cls.editor = account("miss-editor", "catalog.manage")
        cls.ops = account("miss-ops", "operations")

    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def search(self, words, **filters):
        answer = self.client.get(CATALOG, {"q": words, **filters})
        self.assertEqual(answer.status_code, 200, answer.data)
        return answer.data

    def test_one_phrase_is_one_row_however_it_is_spelled(self):
        for words in ("شادرة", "شادره", "  شَادرة "):
            self.search(words)
        miss = SearchMiss.objects.get()
        self.assertEqual((miss.phrase, miss.count, miss.quality), ("شادرة", 3, "none"))
        self.assertNotIn(
            "user", " ".join(field.name for field in SearchMiss._meta.get_fields())
        )

    def test_a_guess_is_listed_as_weak_and_an_answer_is_not_listed(self):
        self.assertEqual(self.search("fridge")["match_quality"], "weak")
        self.assertEqual(self.search("ridge")["match_quality"], "good")
        self.assertEqual(self.search("")["match_quality"], None)
        self.assertEqual(SearchMiss.objects.get().quality, "weak")

    def test_a_filter_or_a_later_page_is_not_a_missing_name(self):
        for filters in (
            {"sector": "tools"}, {"category": "x"}, {"brand": "x"}, {"tag": "x"},
            {"price_max": 0}, {"price_min": 5}, {"spec_key": "x", "spec_value": "y"},
        ):
            self.search("شادر", **filters)
        self.search("ridge", price_max=1)
        self.client.get(CATALOG, {"q": "شادر", "page": 2})
        self.assertFalse(SearchMiss.objects.exists())

    def test_what_looks_private_is_not_saved(self):
        for words in (
            "0599123456", "٠٥٩٩ ١٢٣ ٤٥٦", "+970-599-123-456", "sami@example.com",
            "sami＠example.com", "sami gmail com", "7", "samigmail.com", "sami_yahoo",
            "sami(at)company", "sami [at] company", "sami at company.ps", "059912",
        ):
            self.search(words)
        self.assertFalse(SearchMiss.objects.exists())
        # Names with many digits are still names.
        names = {"te 71", "sigma 70-200 f2.8", "tamron 150-600 f5", "canon 24-105 f4 r6"}
        for words in names:
            self.search(words)
        self.assertEqual(set(SearchMiss.objects.values_list("phrase", flat=True)), names)

    def test_a_failed_count_never_fails_the_search(self):
        broken = patch.object(search_misses, "count_phrase", side_effect=DatabaseError("شادر"))
        with broken, self.assertLogs("apps.catalog.search_misses", "WARNING") as logs:
            self.assertEqual(self.search("شادر")["count"], 0)
        self.assertNotIn("شادر", str(logs.output))
        # Unifying the letters can make a short phrase long. It is skipped, not an error.
        with self.assertLogs("apps.catalog.search_misses", "WARNING"):
            self.assertEqual(self.search("㌖" * 150)["count"], 0)

    def test_the_number_of_phrases_is_bounded_and_common_ones_stay(self):
        with patch.object(search_misses, "MAX_PHRASES", 3):
            for _ in range(2):
                self.search("شادر")
            for words in ("qqaa", "qqbb", "qqcc", "qqdd"):
                self.search(words)
        self.assertEqual(
            set(SearchMiss.objects.values_list("phrase", flat=True)), {"شادر", "qqcc", "qqdd"}
        )

    def test_the_team_lists_and_removes_phrases(self):
        for words, times in (("شادر", 2), ("qqaa", 1), ("fridge", 1)):
            for _ in range(times):
                self.search(words)
        self.client.force_authenticate(self.editor)
        with self.assertNumQueries(3):  # the grant, the count and the page
            rows = self.client.get(URL).data["results"]
        self.assertEqual((rows[0]["phrase"], rows[0]["count"]), ("شادر", 2))
        self.assertEqual(self.client.get(URL, {"quality": "weak"}).data["count"], 1)
        self.assertEqual(self.client.get(URL, {"quality": "good"}).status_code, 400)
        ModelAlias.objects.create(model=self.tent, value="شادر", normalized_value="شادر")
        self.assertEqual(self.client.delete(f"{URL}{rows[0]['id']}/").status_code, 204)
        self.assertEqual(self.client.delete(f"{URL}{rows[0]['id']}/").status_code, 404)
        self.assertEqual(self.search("شادر")["match_quality"], "good")
        self.assertFalse(SearchMiss.objects.filter(phrase="شادر").exists())
        audit = AuditEvent.objects.get(action="catalog.search_miss_dismissed")
        self.assertNotIn("شادر", str(audit.changes))

    def test_only_the_catalog_team_reads_the_list(self):
        self.search("شادر")
        url = f"{URL}{SearchMiss.objects.get().pk}/"
        self.assertEqual(self.client.get(URL).status_code, 401)
        self.client.force_authenticate(self.ops)
        self.assertEqual(self.client.get(URL).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)
        self.client.force_authenticate(self.editor)
        self.assertEqual(self.client.post(URL, {"phrase": "x"}).status_code, 405)

    def test_phrases_are_deleted_90_days_after_the_last_search(self):
        for words, days in (("qqaa", 91), ("qqbb", 89)):
            self.search(words)
            SearchMiss.objects.filter(phrase=words).update(
                last_searched_at=timezone.now() - timedelta(days=days)
            )
        self.assertEqual(forget_old_searches(), 1)
        self.assertEqual(SearchMiss.objects.get().phrase, "qqbb")

    def test_counting_a_known_phrase_costs_one_write(self):
        self.search("شادر")
        with connection.execute_wrapper(self.collect):
            self.statements = []
            search_misses.note_search({"q": "شادر"}, "none")
        writes = [sql for sql in self.statements if sql.startswith(("UPDATE", "INSERT", "DELETE"))]
        self.assertEqual(len(writes), 1)

    def collect(self, execute, sql, params, many, context):
        self.statements.append(sql)
        return execute(sql, params, many, context)


class ConcurrentSearchTests(TransactionTestCase):
    def note(self, words):
        try:
            # Waiting is right here: this test is about the count, not the time limit.
            with patch.object(search_misses, "LOCK_WAIT", "20s"):
                search_misses.note_search({"q": words}, "none")
        finally:
            connections.close_all()

    def test_simultaneous_searches_keep_the_limit_and_every_count(self):
        with patch.object(search_misses, "MAX_PHRASES", 10), ThreadPoolExecutor(6) as pool:
            list(pool.map(self.note, [f"word {number}x" for number in range(60)]))
            self.assertEqual(SearchMiss.objects.count(), 10)
            list(pool.map(self.note, ["qqaa"] * 12))
        self.assertEqual(SearchMiss.objects.get(phrase="qqaa").count, 12)
