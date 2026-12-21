import tempfile
import unittest
from pathlib import Path

from interest_server import MetricsStore


class SharedMetricsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.metrics_path = Path(self.temp_dir.name) / "metrics.json"
        self.store = MetricsStore(self.metrics_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_two_anonymous_responses_share_metrics_and_synthetic_is_excluded(self):
        first = self.store.record_response(
            consent=True,
            anonymous_id="browser-a",
            role="ecommerce",
            pain=True,
            willingness="yes",
            synthetic=False,
        )
        second = self.store.record_response(
            consent=True,
            anonymous_id="browser-b",
            role="agency",
            pain=True,
            willingness="no",
            synthetic=False,
        )
        synthetic = self.store.record_response(
            consent=True,
            anonymous_id="synthetic-browser",
            role="ecommerce",
            pain=True,
            willingness="yes",
            synthetic=True,
        )

        self.assertTrue(first["recorded"])
        self.assertTrue(second["recorded"])
        self.assertFalse(synthetic["recorded"])
        self.assertEqual(synthetic["reason"], "synthetic_excluded")
        self.assertEqual(
            self.store.snapshot(),
            {"visits": 0, "responses": 2, "qualified": 2, "paidYes": 1},
        )

    def test_only_boolean_true_consent_is_accepted(self):
        false_visit = self.store.record_visit(consent="false", anonymous_id="browser-a")
        false_response = self.store.record_response(
            consent="false",
            anonymous_id="browser-a",
            role="ecommerce",
            pain=True,
            willingness="yes",
        )

        self.assertEqual(false_visit["reason"], "consent_required")
        self.assertEqual(false_response["reason"], "consent_required")
        self.assertEqual(
            self.store.snapshot(),
            {"visits": 0, "responses": 0, "qualified": 0, "paidYes": 0},
        )

    def test_visits_are_shared_and_deduplicated(self):
        first = self.store.record_visit(consent=True, anonymous_id="browser-a")
        duplicate = self.store.record_visit(consent=True, anonymous_id="browser-a")
        second = self.store.record_visit(consent=True, anonymous_id="browser-b")

        self.assertTrue(first["recorded"])
        self.assertEqual(duplicate["reason"], "duplicate_visitor")
        self.assertTrue(second["recorded"])
        self.assertEqual(
            self.store.snapshot(),
            {"visits": 2, "responses": 0, "qualified": 0, "paidYes": 0},
        )

    def test_interest_page_records_load_visits_and_uses_local_storage(self):
        page = Path(__file__).with_name("interest.html").read_text(encoding="utf-8")

        self.assertIn("localStorage", page)
        self.assertNotIn("sessionStorage", page)
        self.assertIn("recordVisit", page)
        self.assertIn("recordVisit();", page)
        self.assertIn("/api/visit", page)
        self.assertEqual(page.count("post('/api/visit'"), 1)
        self.assertIn('id="visits"', page)

    def test_consent_required_and_duplicate_is_not_counted(self):
        no_consent = self.store.record_response(
            consent=False,
            anonymous_id="browser-a",
            role="ecommerce",
            pain=True,
            willingness="yes",
        )
        first = self.store.record_response(
            consent=True,
            anonymous_id="browser-a",
            role="ecommerce",
            pain=True,
            willingness="yes",
        )
        duplicate = self.store.record_response(
            consent=True,
            anonymous_id="browser-a",
            role="ecommerce",
            pain=True,
            willingness="yes",
        )

        self.assertEqual(no_consent["reason"], "consent_required")
        self.assertTrue(first["recorded"])
        self.assertEqual(duplicate["reason"], "duplicate_response")
        self.assertEqual(
            self.store.snapshot(),
            {"visits": 0, "responses": 1, "qualified": 1, "paidYes": 1},
        )


if __name__ == "__main__":
    unittest.main()
