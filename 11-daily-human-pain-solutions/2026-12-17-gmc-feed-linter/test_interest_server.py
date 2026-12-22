import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from interest_server import InterestHandler, MetricsStore, MetricsUnavailable


def seed_metrics(path):
    path.write_text(json.dumps({
        "visits": 0,
        "responses": 0,
        "qualified": 0,
        "paidYes": 0,
        "visitor_ids": [],
        "respondent_ids": [],
    }), encoding="utf-8")


class SharedMetricsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.metrics_path = Path(self.temp_dir.name) / "metrics.json"
        seed_metrics(self.metrics_path)
        self.store = MetricsStore(self.metrics_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_non_boolean_pain_is_rejected_by_store(self):
        result = self.store.record_response(
            consent=True,
            anonymous_id="visitor-1",
            role="merchant",
            pain="false",
            willingness="yes",
            synthetic=False,
        )
        self.assertFalse(result["recorded"])
        self.assertEqual(result["reason"], "pain_boolean_required")
        self.assertEqual(self.store.snapshot()["responses"], 0)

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

    def test_missing_metrics_storage_raises_unavailable(self):
        self.metrics_path.unlink()
        with self.assertRaises(MetricsUnavailable):
            self.store.snapshot()

    def test_inconsistent_metrics_storage_raises_unavailable(self):
        self.metrics_path.write_text(json.dumps({
            "visits": 0,
            "responses": 0,
            "qualified": 10,
            "paidYes": 0,
            "visitor_ids": [],
            "respondent_ids": [],
        }), encoding="utf-8")
        with self.assertRaises(MetricsUnavailable):
            self.store.snapshot()

    def test_interest_page_records_load_visits_and_uses_local_storage(self):
        page = Path(__file__).with_name("interest.html").read_text(encoding="utf-8")

        self.assertIn("localStorage", page)
        self.assertNotIn("sessionStorage", page)
        self.assertIn("recordVisit", page)
        self.assertIn("/api/visit", page)
        self.assertEqual(page.count("post('/api/visit'"), 1)
        self.assertIn('id="visits"', page)
        self.assertIn("Consented visits:", page)
        self.assertIn("const VISIT_RECORDED_KEY", page)
        self.assertIn("if (!consentCheckbox.checked) return;", page)
        self.assertIn("consentCheckbox.addEventListener('change'", page)
        self.assertNotIn("\n    recordVisit();\n    refreshMetrics();", page)
        self.assertIn("renderUnavailable", page)
        self.assertIn("if (!response.ok)", page)
        self.assertIn("Unavailable", page)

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


class HttpInterestTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.metrics_path = Path(self.temp_dir.name) / "metrics.json"
        seed_metrics(self.metrics_path)
        self.previous_store = getattr(InterestHandler, "store", None)
        self.previous_page = getattr(InterestHandler, "page_path", None)
        InterestHandler.store = MetricsStore(self.metrics_path)
        InterestHandler.page_path = Path(__file__).with_name("interest.html")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), InterestHandler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        if self.previous_store is None:
            delattr(InterestHandler, "store")
        else:
            InterestHandler.store = self.previous_store
        if self.previous_page is None:
            delattr(InterestHandler, "page_path")
        else:
            InterestHandler.page_path = self.previous_page
        self.temp_dir.cleanup()

    def get_json(self, path):
        try:
            with urlopen(self.base_url + path) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def post_json(self, path, payload):
        request = Request(
            self.base_url + path,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_http_rejects_string_pain_without_recording(self):
        status, payload = self.post_json("/api/response", {
            "consent": True, "anonymous_id": "http-string-pain",
            "role": "ecommerce", "pain": "false", "willingness": "yes",
            "synthetic": False,
        })
        self.assertEqual(status, 400)
        self.assertEqual(payload["reason"], "pain_boolean_required")
        self.assertEqual(InterestHandler.store.snapshot()["responses"], 0)

    def test_http_accepts_boolean_false_as_unqualified(self):
        status, payload = self.post_json("/api/response", {
            "consent": True, "anonymous_id": "http-boolean-pain",
            "role": "ecommerce", "pain": False, "willingness": "yes",
            "synthetic": False,
        })
        self.assertEqual(status, 200)
        self.assertTrue(payload["recorded"])
        self.assertFalse(payload["qualified"])
        self.assertFalse(payload["paidYes"])
        self.assertEqual(
            InterestHandler.store.snapshot(),
            {"visits": 0, "responses": 1, "qualified": 0, "paidYes": 0},
        )

    def test_http_rejects_string_consent_without_visit(self):
        status, payload = self.post_json("/api/visit", {
            "consent": "true", "anonymous_id": "http-string-consent",
            "synthetic": False,
        })
        self.assertEqual(status, 400)
        self.assertEqual(payload["reason"], "consent_required")
        self.assertEqual(InterestHandler.store.snapshot()["visits"], 0)

    def test_http_metrics_returns_503_when_storage_missing(self):
        self.metrics_path.unlink()
        status, payload = self.get_json("/api/metrics")
        self.assertEqual(status, 503)
        self.assertEqual(payload, {"error": "metrics_unavailable"})

    def test_http_metrics_returns_503_when_storage_inconsistent(self):
        self.metrics_path.write_text(json.dumps({
            "visits": 0,
            "responses": 0,
            "qualified": 10,
            "paidYes": 0,
            "visitor_ids": [],
            "respondent_ids": [],
        }), encoding="utf-8")
        status, payload = self.get_json("/api/metrics")
        self.assertEqual(status, 503)
        self.assertEqual(payload, {"error": "metrics_unavailable"})

    def test_http_post_returns_503_when_storage_missing(self):
        self.metrics_path.unlink()
        status, payload = self.post_json("/api/response", {
            "anonymous_id": "browser-a",
            "role": "ecommerce",
            "pain": True,
            "willingness": "yes",
            "consent": True,
            "synthetic": False,
        })
        self.assertEqual(status, 503)
        self.assertEqual(payload["reason"], "metrics_unavailable")


if __name__ == "__main__":
    unittest.main()
