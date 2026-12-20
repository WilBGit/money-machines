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
