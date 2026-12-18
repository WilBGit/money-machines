#!/usr/bin/env python3
"""Create a local, read-only accounts-receivable follow-up queue from CSV/TSV."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


DATE_FORMAT = "%Y-%m-%d"
REMINDER_INTERVAL_DAYS = 7
ACTIVE_STATUSES = {"open", "partial"}
VALID_STATUSES = ACTIVE_STATUSES | {"paid", "void", "disputed"}
HEADER_PATTERN = re.compile(r"[^a-z0-9]+")
ISO_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
AMOUNT_PATTERN = re.compile(r"^\$?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?$")


@dataclass(frozen=True)
class Issue:
    row: int
    field: str
    code: str
    message: str

    def as_dict(self) -> Dict[str, object]:
        return {
            "row": self.row,
            "field": self.field,
            "code": self.code,
            "message": self.message,
        }


@dataclass(frozen=True)
class Invoice:
    row: int
    invoice_id: str
    customer: str
    issue_date: Optional[date]
    due_date: date
    amount: Decimal
    currency: str
    status: str
    last_reminder_date: Optional[date]


def normalize_header(value: str) -> str:
    """Normalize common spreadsheet header spellings without changing values."""

    return HEADER_PATTERN.sub("_", value.strip().lower()).strip("_")


def parse_date_value(
    value: str, row: int, field: str, required: bool = False
) -> Tuple[Optional[date], Optional[Issue]]:
    value = value.strip()
    if not value:
        if required:
            return None, Issue(row, field, "missing_value", "value is required")
        return None, None

    try:
        parsed = datetime.strptime(value, DATE_FORMAT).date()
    except ValueError:
        return None, Issue(
            row,
            field,
            "invalid_date",
            "use an ISO date in YYYY-MM-DD format",
        )
    if parsed.strftime(DATE_FORMAT) != value:
        return None, Issue(
            row,
            field,
            "invalid_date",
            "use an ISO date in YYYY-MM-DD format",
        )
    return parsed, None


def parse_amount(value: str, row: int, field: str) -> Tuple[Optional[Decimal], Optional[Issue]]:
    value = value.strip()
    if not value:
        return None, Issue(row, field, "missing_value", "value is required")
    if not AMOUNT_PATTERN.fullmatch(value):
        return None, Issue(
            row,
            field,
            "invalid_amount",
            "use a positive amount with at most two decimal places",
        )
    try:
        amount = Decimal(value.replace("$", "").replace(",", ""))
    except InvalidOperation:
        return None, Issue(row, field, "invalid_amount", "amount is not numeric")
    if not amount.is_finite() or amount <= 0:
        return None, Issue(
            row,
            field,
            "invalid_amount",
            "amount must be greater than zero",
        )
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), None


def _sniff_delimiter(sample: str) -> str:
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
    except csv.Error:
        return ","


def _row_value(row: Dict[str, str], field: str) -> str:
    value = row.get(field, "")
    return "" if value is None else value.strip()


def load_invoices(path: Path) -> Tuple[List[Invoice], List[Issue], int]:
    """Read a CSV/TSV and return valid rows, deterministic validation issues, and row count."""

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        sample = handle.read(8192)
        if not sample:
            return [], [Issue(0, "input", "empty_input", "file has no content")], 0
        delimiter = _sniff_delimiter(sample)
        handle.seek(0)
        reader = csv.DictReader(handle, delimiter=delimiter)
        if not reader.fieldnames:
            return [], [Issue(0, "header", "missing_header", "a header row is required")], 0

        normalized_headers = [normalize_header(name) for name in reader.fieldnames]
        issues: List[Issue] = []
        seen_headers = set()
        for name in normalized_headers:
            if not name:
                issues.append(Issue(1, "header", "invalid_header", "header cannot be blank"))
            elif name in seen_headers:
                issues.append(
                    Issue(1, name, "duplicate_header", "normalized header appears more than once")
                )
            seen_headers.add(name)

        required_headers = {"invoice_id", "customer", "due_date", "amount", "status"}
        missing_headers = sorted(required_headers - set(normalized_headers))
        for name in missing_headers:
            issues.append(Issue(1, name, "missing_header", "required column is missing"))
        if missing_headers:
            return [], issues, 0

        invoices: List[Invoice] = []
        seen_ids = set()
        input_rows = 0
        for row_number, raw_row in enumerate(reader, start=2):
            input_rows += 1
            row = {
                normalized_headers[index]: (raw_row.get(original) or "")
                for index, original in enumerate(reader.fieldnames)
            }
            row_issues: List[Issue] = []

            invoice_id = _row_value(row, "invoice_id")
            if not invoice_id:
                row_issues.append(Issue(row_number, "invoice_id", "missing_value", "value is required"))
            elif invoice_id in seen_ids:
                row_issues.append(
                    Issue(row_number, "invoice_id", "duplicate_invoice_id", "invoice ID was already used")
                )
            else:
                seen_ids.add(invoice_id)

            customer = _row_value(row, "customer")
            if not customer:
                row_issues.append(Issue(row_number, "customer", "missing_value", "value is required"))

            issue_date, issue_error = parse_date_value(_row_value(row, "issue_date"), row_number, "issue_date")
            if issue_error:
                row_issues.append(issue_error)
            due_date, due_error = parse_date_value(
                _row_value(row, "due_date"), row_number, "due_date", required=True
            )
            if due_error:
                row_issues.append(due_error)
            amount, amount_error = parse_amount(_row_value(row, "amount"), row_number, "amount")
            if amount_error:
                row_issues.append(amount_error)

            status = _row_value(row, "status").lower()
            if not status:
                row_issues.append(Issue(row_number, "status", "missing_value", "value is required"))
            elif status not in VALID_STATUSES:
                row_issues.append(
                    Issue(
                        row_number,
                        "status",
                        "invalid_status",
                        "use open, partial, paid, void, or disputed",
                    )
                )

            currency = (_row_value(row, "currency") or "USD").upper()
            if not ISO_CURRENCY_PATTERN.fullmatch(currency):
                row_issues.append(
                    Issue(row_number, "currency", "invalid_currency", "use a three-letter ISO currency code")
                )

            last_reminder_date, reminder_error = parse_date_value(
                _row_value(row, "last_reminder_date"), row_number, "last_reminder_date"
            )
            if reminder_error:
                row_issues.append(reminder_error)

            if issue_date and due_date and issue_date > due_date:
                row_issues.append(
                    Issue(row_number, "issue_date", "date_order", "issue date cannot be after due date")
                )

            if row_issues:
                issues.extend(row_issues)
                continue

            assert due_date is not None
            assert amount is not None
            invoices.append(
                Invoice(
                    row=row_number,
                    invoice_id=invoice_id,
                    customer=customer,
                    issue_date=issue_date,
                    due_date=due_date,
                    amount=amount,
                    currency=currency,
                    status=status,
                    last_reminder_date=last_reminder_date,
                )
            )

    if input_rows == 0:
        issues.append(Issue(0, "input", "empty_input", "file has a header but no data rows"))
    return invoices, issues, input_rows


def _amount_text(amount: Decimal) -> str:
    return format(amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), ".2f")


def _bucket_and_priority(days_overdue: int, days_until_due: int) -> Tuple[str, str]:
    if days_overdue >= 60:
        return "overdue_60_plus", "urgent"
    if days_overdue >= 30:
        return "overdue_30_59", "high"
    if days_overdue > 0:
        return "overdue_1_29", "normal"
    if days_until_due == 0:
        return "due_today", "due_today"
    return "upcoming", "scheduled"


def triage_invoice(invoice: Invoice, as_of: date) -> Dict[str, Any]:
    days_from_due = (as_of - invoice.due_date).days
    days_overdue = max(days_from_due, 0)
    days_until_due = max(-days_from_due, 0)
    last_reminder_age = (
        (as_of - invoice.last_reminder_date).days
        if invoice.last_reminder_date is not None
        else None
    )

    if invoice.status == "paid":
        bucket, priority, action = "closed_paid", "none", "closed_paid"
        follow_up = False
    elif invoice.status == "void":
        bucket, priority, action = "closed_void", "none", "closed_void"
        follow_up = False
    elif invoice.status == "disputed":
        bucket, priority, action = "disputed", "hold_for_review", "hold_dispute"
        follow_up = False
    else:
        bucket, priority = _bucket_and_priority(days_overdue, days_until_due)
        due_for_contact = days_from_due >= 0
        reminder_is_old = (
            invoice.last_reminder_date is None
            or (last_reminder_age is not None and last_reminder_age >= REMINDER_INTERVAL_DAYS)
        )
        follow_up = due_for_contact and reminder_is_old
        if follow_up:
            action = "follow_up"
        elif due_for_contact:
            action = "recently_reminded"
        else:
            action = "wait_until_due"

    return {
        "source_row": invoice.row,
        "invoice_id": invoice.invoice_id,
        "customer": invoice.customer,
        "status": invoice.status,
        "currency": invoice.currency,
        "amount": _amount_text(invoice.amount),
        "issue_date": invoice.issue_date.isoformat() if invoice.issue_date else None,
        "due_date": invoice.due_date.isoformat(),
        "last_reminder_date": (
            invoice.last_reminder_date.isoformat() if invoice.last_reminder_date else None
        ),
        "last_reminder_age_days": last_reminder_age,
        "days_overdue": days_overdue,
        "days_until_due": days_until_due,
        "bucket": bucket,
        "priority": priority,
        "action": action,
        "follow_up": follow_up,
    }


def _sum_by_currency(rows: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    totals: Dict[str, Decimal] = {}
    for row in rows:
        currency = str(row["currency"])
        totals[currency] = totals.get(currency, Decimal("0")) + Decimal(str(row["amount"]))
    return {currency: _amount_text(total) for currency, total in sorted(totals.items())}


def build_report(path: Path, as_of: date) -> Dict[str, Any]:
    invoices, issues, input_rows = load_invoices(path)
    rows = [triage_invoice(invoice, as_of) for invoice in invoices]

    for invoice in invoices:
        if invoice.last_reminder_date and invoice.last_reminder_date > as_of:
            issues.append(
                Issue(
                    invoice.row,
                    "last_reminder_date",
                    "future_date",
                    "last reminder date cannot be after as-of date",
                )
            )

    rows.sort(
        key=lambda row: (
            0 if row["follow_up"] else 1,
            -int(row["days_overdue"]),
            str(row["invoice_id"]),
        )
    )
    active_rows = [row for row in rows if row["status"] in ACTIVE_STATUSES]
    follow_up_rows = [row for row in rows if row["follow_up"]]
    overdue_rows = [row for row in active_rows if int(row["days_overdue"]) > 0]
    due_today_rows = [row for row in active_rows if row["bucket"] == "due_today"]
    upcoming_rows = [row for row in active_rows if row["bucket"] == "upcoming"]
    excluded_rows = [row for row in rows if row["status"] not in ACTIVE_STATUSES]

    summary = {
        "input_rows": input_rows,
        "valid_invoice_rows": len(rows),
        "error_count": len(issues),
        "open_invoice_count": len(active_rows),
        "follow_up_count": len(follow_up_rows),
        "overdue_count": len(overdue_rows),
        "due_today_count": len(due_today_rows),
        "upcoming_count": len(upcoming_rows),
        "excluded_count": len(excluded_rows),
        "follow_up_amount_by_currency": _sum_by_currency(follow_up_rows),
        "overdue_amount_by_currency": _sum_by_currency(overdue_rows),
    }
    return {
        "as_of": as_of.isoformat(),
        "summary": summary,
        "errors": [issue.as_dict() for issue in issues],
        "rows": rows,
    }


def render_text(report: Dict[str, Any]) -> str:
    summary = report["summary"]
    assert isinstance(summary, dict)
    lines = [
        "Accounts-receivable follow-up triage",
        f"as_of: {report['as_of']}",
        f"input_rows: {summary['input_rows']}",
        f"valid_invoice_rows: {summary['valid_invoice_rows']}",
        f"follow_up_count: {summary['follow_up_count']}",
        f"overdue_count: {summary['overdue_count']}",
        f"due_today_count: {summary['due_today_count']}",
        f"upcoming_count: {summary['upcoming_count']}",
        f"error_count: {summary['error_count']}",
        "",
        "QUEUE",
        "invoice_id | customer | amount | due_date | bucket | action",
    ]
    rows = report["rows"]
    assert isinstance(rows, list)
    for row in rows:
        lines.append(
            f"{row['invoice_id']} | {row['customer']} | {row['currency']} {row['amount']} | "
            f"{row['due_date']} | {row['bucket']} | {row['action']}"
        )

    errors = report["errors"]
    assert isinstance(errors, list)
    if errors:
        lines.extend(["", "ERRORS"])
        for error in errors:
            lines.append(
                f"row {error['row']} {error['field']} [{error['code']}]: {error['message']}"
            )
    return "\n".join(lines) + "\n"


def parse_as_of(value: str) -> date:
    try:
        parsed = datetime.strptime(value, DATE_FORMAT).date()
    except ValueError as exc:
        raise argparse.ArgumentTypeError("use an ISO date in YYYY-MM-DD format") from exc
    if parsed.strftime(DATE_FORMAT) != value:
        raise argparse.ArgumentTypeError("use an ISO date in YYYY-MM-DD format")
    return parsed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Create a local read-only follow-up queue from an invoice CSV or TSV."
    )
    parser.add_argument("input_file", type=Path, help="CSV or TSV file with invoice rows")
    parser.add_argument(
        "--as-of",
        required=True,
        type=parse_as_of,
        help="date used for aging, in YYYY-MM-DD format",
    )
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--output", type=Path, help="write the report to a local file")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        report = build_report(args.input_file, args.as_of)
        rendered = (
            json.dumps(report, indent=2, sort_keys=True) + "\n"
            if args.format == "json"
            else render_text(report)
        )
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
        else:
            sys.stdout.write(rendered)
    except OSError as exc:
        print(f"input_error: {exc}", file=sys.stderr)
        return 2
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())