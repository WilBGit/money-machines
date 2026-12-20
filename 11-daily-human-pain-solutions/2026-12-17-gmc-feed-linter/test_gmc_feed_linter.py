#!/usr/bin/env python3
"""Tests for the local Google Merchant Center feed linter."""

from __future__ import annotations

import csv
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gmc_feed_linter import FeedInputError, lint_feed, main, valid_gtin  # noqa: E402


HEADERS = [
    "id",
    "title",
    "description",
    "link",
    "image_link",
    "availability",
    "availability_date",
    "price",
    "sale_price",
    "brand",
    "gtin",
    "condition",
]


def write_feed(directory: str, name: str, rows: list[dict[str, str]], delimiter: str = ",") -> Path:
    path = Path(directory) / name
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=HEADERS, delimiter=delimiter)
        writer.writeheader()
        writer.writerows(rows)
    return path


class FeedLinterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR"))
        self.base_row = {
            "id": "sku-100",
            "title": "Canvas Tote",
            "description": "A durable cotton tote for everyday errands.",
            "link": "https://shop.example.test/products/canvas-tote",
            "image_link": "https://shop.example.test/images/canvas-tote.jpg",
            "availability": "in_stock",
            "price": "24.00 USD",
            "brand": "Example Goods",
            "gtin": "4006381333931",
            "condition": "new",
        }

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_clean_csv_passes(self) -> None:
        self.assertTrue(valid_gtin("4006381333931"))
        path = write_feed(self.temp_dir.name, "clean.csv", [self.base_row])
        report = lint_feed(path)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["row_count"], 1)
        self.assertEqual(report["error_count"], 0)

    def test_required_and_item_errors_are_reported(self) -> None:
        bad_row = dict(self.base_row)
        bad_row.update(
            {
                "id": "duplicate",
                "title": "",
                "link": "not-a-url",
                "availability": "maybe",
                "price": "free",
                "gtin": "1234567890123",
                "brand": "Generic",
            }
        )
        duplicate = dict(self.base_row)
        duplicate["id"] = "duplicate"
        path = write_feed(self.temp_dir.name, "bad.csv", [bad_row, duplicate])
        report = lint_feed(path)
        codes = {issue["code"] for issue in report["issues"]}
        self.assertEqual(report["status"], "fail")
        self.assertTrue({"missing_value", "invalid_url", "invalid_availability", "invalid_price"}.issubset(codes))
        self.assertIn("invalid_gtin", codes)
        self.assertIn("placeholder_brand", codes)
        self.assertIn("duplicate_id", codes)

    def test_conditional_and_sale_price_rules_are_checked(self) -> None:
        row = dict(self.base_row)
        row.update(
            {
                "availability": "preorder",
                "price": "10.00 USD",
                "sale_price": "10.00 USD",
            }
        )
        path = write_feed(self.temp_dir.name, "conditional.csv", [row])
        report = lint_feed(path)
        codes = {issue["code"] for issue in report["issues"]}
        self.assertIn("missing_availability_date", codes)
        self.assertIn("sale_price_not_lower", codes)

    def test_tsv_is_detected(self) -> None:
        path = write_feed(self.temp_dir.name, "clean.tsv", [self.base_row], delimiter="\t")
        report = lint_feed(path)
        self.assertEqual(report["delimiter"], "tab")
        self.assertEqual(report["status"], "pass")

    def test_missing_required_header_fails_closed(self) -> None:
        path = Path(self.temp_dir.name) / "missing.csv"
        path.write_text("id,title\nsku-1,Thing\n", encoding="utf-8")
        report = lint_feed(path)
        self.assertEqual(report["status"], "fail")
        self.assertGreater(report["error_count"], 0)
        self.assertTrue(all(issue["row"] == 1 for issue in report["issues"]))

    def test_missing_file_is_an_input_error(self) -> None:
        with self.assertRaises(FeedInputError):
            lint_feed(Path(self.temp_dir.name) / "does-not-exist.csv")


    def test_empty_feed_fails_closed(self):
        path = Path(self.temp_dir.name) / "empty.csv"
        path.write_text(",".join(HEADERS) + "\n", encoding="utf-8")

        report = lint_feed(path)

        self.assertEqual(report["status"], "fail")
        self.assertIn("empty_feed", {issue["code"] for issue in report["issues"]})

    def test_invalid_currency_code_fails_closed(self):
        row = dict(self.base_row)
        row["price"] = "24.00 ZZZ"
        path = write_feed(self.temp_dir.name, "invalid-currency.csv", [row])

        report = lint_feed(path)
        codes = {issue["code"] for issue in report["issues"]}

        self.assertEqual(report["status"], "fail")
        self.assertIn("invalid_currency", codes)

    def test_malformed_url_is_reported_not_raised(self):
        row = dict(self.base_row)
        row["link"] = "http://["
        path = write_feed(self.temp_dir.name, "malformed-url.csv", [row])

        report = lint_feed(path)
        codes = {issue["code"] for issue in report["issues"]}

        self.assertEqual(report["status"], "fail")
        self.assertIn("invalid_url", codes)

    def test_output_path_cannot_overwrite_input(self):
        path = write_feed(self.temp_dir.name, "same.csv", [self.base_row])
        original = path.read_bytes()

        exit_code = main([str(path), "--output", str(path), "--format", "json"])

        self.assertEqual(exit_code, 2)
        self.assertEqual(path.read_bytes(), original)

    def test_hard_link_output_cannot_overwrite_input(self):
        path = write_feed(self.temp_dir.name, "source.csv", [self.base_row])
        alias = Path(self.temp_dir.name) / "alias.csv"
        try:
            os.link(path, alias)
        except (OSError, NotImplementedError):
            self.skipTest("hard links unavailable")
        original = path.read_bytes()

        exit_code = main([str(path), "--output", str(alias), "--format", "json"])

        self.assertEqual(exit_code, 2)
        self.assertEqual(path.read_bytes(), original)
        self.assertEqual(alias.read_bytes(), original)

    def test_case_insensitive_output_name_cannot_overwrite_input(self):
        path = write_feed(self.temp_dir.name, "CaseSensitive.csv", [self.base_row])
        alias = path.with_name("casesensitive.csv")
        original = path.read_bytes()

        exit_code = main([str(path), "--output", str(alias), "--format", "json"])

        self.assertEqual(exit_code, 2)
        self.assertEqual(path.read_bytes(), original)
        if alias.exists():
            self.assertTrue(alias.samefile(path))


class InterestPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parent
        cls.page = (root / "interest.html").read_text(encoding="utf-8")
        cls.protocol = (root / "DEMAND_TEST.md").read_text(encoding="utf-8")

    def test_form_separates_qualification_willingness_and_requires_consent(self):
        self.assertIn('id="role"', self.page)
        self.assertIn('id="pain"', self.page)
        self.assertIn('name="willingness"', self.page)
        self.assertIn('id="consent"', self.page)
        self.assertIn("qualified", self.page)
        self.assertIn("paidYes", self.page)
        self.assertNotIn('name="email"', self.page)
        self.assertNotIn('name="phone"', self.page)
        self.assertNotIn('name="name"', self.page)

    def test_page_records_shared_anonymous_metrics_and_prevents_duplicate_local_submission(self):
        for token in (
            "/api/visit",
            "/api/response",
            "/api/metrics",
            "anonymous_id",
            "sessionStorage",
            "synthetic",
            "responses",
            "qualified",
            "paidYes",
        ):
            self.assertIn(token, self.page)
        self.assertIn("consent", self.page.lower())
        self.assertIn("This browser has already submitted", self.page)
        self.assertNotIn("localStorage", self.page)

    def test_protocol_defines_separate_qualification_and_willingness(self):
        self.assertIn("qualified respondent", self.protocol)
        self.assertIn("willingness to pay", self.protocol)
        self.assertIn("consent", self.protocol.lower())
        self.assertIn("anonymous aggregate", self.protocol.lower())
        self.assertNotIn("every qualified visitor is a commitment", self.protocol.lower())


if __name__ == "__main__":
    unittest.main()
