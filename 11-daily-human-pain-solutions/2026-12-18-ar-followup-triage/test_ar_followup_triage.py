import csv
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from ar_followup_triage import build_report, main, render_text


HEADERS = [
    "invoice_id",
    "customer",
    "issue_date",
    "due_date",
    "amount",
    "currency",
    "status",
    "last_reminder_date",
]


def write_rows(path: Path, rows, delimiter=","):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(HEADERS)
        writer.writerows(rows)


class AccountsReceivableTriageTests(unittest.TestCase):
    def test_aging_queue_and_summary_are_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invoices.csv"
            write_rows(
                path,
                [
                    ["INV-001", "Alpha Studio", "2026-09-01", "2026-10-01", "1250", "USD", "open", ""],
                    ["INV-002", "Beta Works", "2026-11-01", "2026-12-18", "85.00", "USD", "partial", "2026-12-12"],
                    ["INV-003", "Gamma Shop", "2026-12-01", "2026-12-25", "40", "USD", "open", ""],
                    ["INV-004", "Delta Co", "2026-10-01", "2026-11-01", "200", "USD", "paid", ""],
                    ["INV-005", "Epsilon LLC", "2026-10-01", "2026-11-15", "300", "USD", "disputed", ""],
                ],
            )
            report = build_report(path, date(2026, 12, 18))

        self.assertEqual(report["errors"], [])
        self.assertEqual(report["summary"]["follow_up_count"], 1)
        self.assertEqual(report["summary"]["overdue_count"], 1)
        self.assertEqual(report["summary"]["due_today_count"], 1)
        self.assertEqual(report["summary"]["upcoming_count"], 1)
        self.assertEqual(report["summary"]["excluded_count"], 2)
        self.assertEqual(report["summary"]["follow_up_amount_by_currency"], {"USD": "1250.00"})
        self.assertEqual(report["rows"][0]["invoice_id"], "INV-001")
        self.assertEqual(report["rows"][0]["bucket"], "overdue_60_plus")
        self.assertEqual(report["rows"][0]["action"], "follow_up")

    def test_recent_reminder_suppresses_queue_until_seven_days(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invoices.csv"
            write_rows(
                path,
                [["INV-001", "Beta Works", "2026-11-01", "2026-12-01", "85", "USD", "open", "2026-12-12"]],
            )
            report = build_report(path, date(2026, 12, 18))
        row = report["rows"][0]
        self.assertFalse(row["follow_up"])
        self.assertEqual(row["action"], "recently_reminded")
        self.assertEqual(row["last_reminder_age_days"], 6)

    def test_tsv_and_header_normalization_work(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invoices.tsv"
            with path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle, delimiter="\t")
                writer.writerow(["Invoice ID", "Customer", "Due Date", "Amount", "Status"])
                writer.writerow(["INV-001", "Alpha", "2026-12-18", "12.50", "open"])
            report = build_report(path, date(2026, 12, 18))
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["summary"]["follow_up_count"], 1)

    def test_validation_errors_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "bad.csv"
            write_rows(
                path,
                [
                    ["INV-001", "Alpha", "2026-12-20", "2026-12-01", "12.345", "USD", "open", ""],
                    ["INV-001", "Beta", "", "not-a-date", "0", "US", "unknown", "2026-12-19"],
                ],
            )
            report = build_report(path, date(2026, 12, 18))
        codes = {error["code"] for error in report["errors"]}
        self.assertTrue(
            {"date_order", "invalid_amount", "duplicate_invoice_id", "invalid_date", "invalid_currency", "invalid_status"}
            <= codes
        )
        self.assertEqual(report["summary"]["follow_up_count"], 0)

    def test_missing_header_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing.csv"
            path.write_text("invoice_id,customer\nINV-001,Alpha\n", encoding="utf-8")
            report = build_report(path, date(2026, 12, 18))
        self.assertTrue(any(error["code"] == "missing_header" for error in report["errors"]))
        self.assertEqual(report["summary"]["valid_invoice_rows"], 0)

    def test_json_output_and_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            clean = directory_path / "clean.csv"
            write_rows(
                clean,
                [["INV-001", "Alpha", "2026-12-01", "2026-12-18", "12.50", "USD", "open", ""]],
            )
            output = directory_path / "report.json"
            exit_code = main(
                [str(clean), "--as-of", "2026-12-18", "--format", "json", "--output", str(output)]
            )
            parsed = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(exit_code, 0)
            self.assertEqual(parsed["summary"]["follow_up_count"], 1)
            self.assertIn("QUEUE", render_text(parsed))


if __name__ == "__main__":
    unittest.main()