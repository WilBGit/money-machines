#!/usr/bin/env python3
"""Local, dependency-free Google Merchant Center product-feed linter.

The linter reads a CSV or TSV export and reports conservative, item-level
checks that can be performed without network access. It never uploads the
feed, fetches URLs, or changes a merchant account.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple
from urllib.parse import urlparse


VERSION = "0.1.0"
REQUIRED_ALTERNATIVES: Sequence[Tuple[str, ...]] = (
    ("id",),
    ("title", "structured_title"),
    ("description", "structured_description"),
    ("link",),
    ("image_link",),
    ("availability",),
    ("price",),
)
ALLOWED_AVAILABILITY = {"in_stock", "out_of_stock", "preorder", "backorder"}
ALLOWED_CONDITION = {"new", "refurbished", "used"}
PLACEHOLDER_BRANDS = {"n/a", "generic", "no brand", "does not exist"}
ISO_4217_CURRENCY_CODES = {
    "AED", "AFN", "ALL", "AMD", "ANG", "AOA", "ARS", "AUD", "AWG", "AZN",
    "BAM", "BBD", "BDT", "BGN", "BHD", "BIF", "BMD", "BND", "BOB", "BOV",
    "BRL", "BSD", "BTN", "BWP", "BYN", "BZD", "CAD", "CDF", "CHE", "CHF",
    "CHW", "CLF", "CLP", "CNY", "COP", "COU", "CRC", "CUC", "CUP", "CVE",
    "CZK", "DJF", "DKK", "DOP", "DZD", "EGP", "ERN", "ETB", "EUR", "FJD",
    "FKP", "GBP", "GEL", "GHS", "GIP", "GMD", "GNF", "GTQ", "GYD", "HKD",
    "HNL", "HTG", "HUF", "IDR", "ILS", "INR", "IQD", "IRR", "ISK", "JMD",
    "JOD", "JPY", "KES", "KGS", "KHR", "KMF", "KPW", "KRW", "KWD", "KYD",
    "KZT", "LAK", "LBP", "LKR", "LRD", "LSL", "LYD", "MAD", "MDL", "MGA",
    "MKD", "MMK", "MNT", "MOP", "MRU", "MUR", "MVR", "MWK", "MXN", "MXV",
    "MYR", "MZN", "NAD", "NGN", "NIO", "NOK", "NPR", "NZD", "OMR", "PAB",
    "PEN", "PGK", "PHP", "PKR", "PLN", "PYG", "QAR", "RON", "RSD", "RUB",
    "RWF", "SAR", "SBD", "SCR", "SDG", "SEK", "SGD", "SHP", "SLE", "SLL",
    "SOS", "SRD", "SSP", "STN", "SVC", "SYP", "SZL", "THB", "TJS", "TMT",
    "TND", "TOP", "TRY", "TTD", "TWD", "TZS", "UAH", "UGX", "USD", "USN",
    "UYI", "UYU", "UYW", "UZS", "VED", "VES", "VND", "VUV", "WST",
    "XAF", "XAG", "XAU", "XBA", "XBB", "XBC", "XCD", "XDR", "XOF", "XPF",
    "XPT", "XSU", "XTS", "XUA", "YER", "ZAR", "ZMW", "ZWL",
}
PRICE_RE = re.compile(r"^\s*([0-9]+(?:[.,][0-9]+)?)\s+([A-Za-z]{3})\s*$")
ISO_DATE_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:?\d{2})$"
)


class FeedInputError(ValueError):
    """Raised when a feed cannot be safely parsed."""


@dataclass(frozen=True)
class Issue:
    severity: str
    row: int
    field: str
    code: str
    message: str

    def as_dict(self) -> Dict[str, object]:
        return asdict(self)


def normalize_header(value: str) -> str:
    """Normalize common CSV header spelling without changing field values."""
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    normalized = re.sub(r"\[([^]]+)\]", r"\1", normalized)
    normalized = re.sub(r"_+", "_", normalized)
    return normalized.strip("_")


def detect_delimiter(path: Path, sample: str) -> str:
    if path.suffix.lower() in {".tsv", ".tab"}:
        return "\t"
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
    except csv.Error:
        return ","


def read_feed(path: Path, delimiter: Optional[str] = None) -> Tuple[List[str], List[Dict[str, str]], str]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            sample = handle.read(8192)
            if not sample.strip():
                raise FeedInputError("feed is empty")
            chosen_delimiter = delimiter or detect_delimiter(path, sample)
            handle.seek(0)
            reader = csv.DictReader(handle, delimiter=chosen_delimiter)
            if not reader.fieldnames:
                raise FeedInputError("feed has no header row")
            headers = [normalize_header(field or "") for field in reader.fieldnames]
            if any(not field for field in headers):
                raise FeedInputError("feed contains a blank column name")
            if len(headers) != len(set(headers)):
                raise FeedInputError("feed contains duplicate column names after normalization")

            rows: List[Dict[str, str]] = []
            for row_number, raw_row in enumerate(reader, start=2):
                if None in raw_row:
                    raise FeedInputError(f"row {row_number} has more values than the header")
                row = {
                    headers[index]: (value or "").strip()
                    for index, value in enumerate(raw_row.values())
                }
                if any(row.values()):
                    rows.append(row)
            return headers, rows, chosen_delimiter
    except FileNotFoundError as exc:
        raise FeedInputError(f"feed file not found: {path}") from exc
    except UnicodeDecodeError as exc:
        raise FeedInputError("feed is not valid UTF-8") from exc
    except OSError as exc:
        raise FeedInputError(f"cannot read feed: {exc}") from exc


def parse_price(value: str) -> Optional[Tuple[Decimal, str]]:
    match = PRICE_RE.fullmatch(value.replace("\u00a0", " ").replace(",", "."))
    if not match:
        return None
    try:
        amount = Decimal(match.group(1))
    except InvalidOperation:
        return None
    return amount, match.group(2)


def valid_url(value: str) -> bool:
    try:
        parsed = urlparse(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def valid_gtin(value: str) -> bool:
    digits = re.sub(r"[\s-]", "", value)
    if len(digits) not in {8, 12, 13, 14} or not digits.isdigit():
        return False
    total = 0
    for position, digit in enumerate(reversed(digits[:-1]), start=1):
        total += int(digit) * (3 if position % 2 else 1)
    check_digit = (10 - (total % 10)) % 10
    return check_digit == int(digits[-1])


def valid_availability_date(value: str) -> bool:
    if not ISO_DATE_RE.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def add_issue(issues: List[Issue], severity: str, row: int, field: str, code: str, message: str) -> None:
    issues.append(Issue(severity, row, field, code, message))


def first_present(row: Dict[str, str], fields: Iterable[str]) -> Tuple[Optional[str], str]:
    for field in fields:
        if field in row:
            return field, row.get(field, "")
    return None, ""


def lint_rows(headers: Sequence[str], rows: Sequence[Dict[str, str]]) -> List[Issue]:
    issues: List[Issue] = []

    for alternatives in REQUIRED_ALTERNATIVES:
        if not any(field in headers for field in alternatives):
            add_issue(
                issues,
                "error",
                1,
                "/".join(alternatives),
                "missing_required_column",
                f"one of these columns is required: {', '.join(alternatives)}",
            )

    if any(issue.code == "missing_required_column" for issue in issues):
        return issues

    if not rows:
        add_issue(
            issues,
            "error",
            1,
            "feed",
            "empty_feed",
            "feed must contain at least one product row",
        )
        return issues

    seen_ids: Dict[str, int] = {}
    for index, row in enumerate(rows, start=2):
        product_id = row.get("id", "")
        if not product_id:
            add_issue(issues, "error", index, "id", "missing_value", "product ID is blank")
        else:
            if len(product_id) > 50:
                add_issue(issues, "error", index, "id", "id_too_long", "ID exceeds Google's 50-character limit")
            if product_id in seen_ids:
                add_issue(
                    issues,
                    "error",
                    index,
                    "id",
                    "duplicate_id",
                    f"ID duplicates row {seen_ids[product_id]}",
                )
            else:
                seen_ids[product_id] = index

        title_field, title = first_present(row, ("title", "structured_title"))
        if not title:
            add_issue(issues, "error", index, title_field or "title", "missing_value", "title is blank")
        elif len(title) > 150:
            add_issue(issues, "error", index, title_field or "title", "title_too_long", "title exceeds 150 characters")

        description_field, description = first_present(row, ("description", "structured_description"))
        if not description:
            add_issue(
                issues,
                "error",
                index,
                description_field or "description",
                "missing_value",
                "description is blank",
            )
        elif len(description) > 5000:
            add_issue(
                issues,
                "error",
                index,
                description_field or "description",
                "description_too_long",
                "description exceeds 5,000 characters",
            )

        for field in ("link", "image_link"):
            value = row.get(field, "")
            if not value:
                add_issue(issues, "error", index, field, "missing_value", f"{field} is blank")
            elif not valid_url(value):
                add_issue(issues, "error", index, field, "invalid_url", f"{field} must be an absolute HTTP(S) URL")

        availability = row.get("availability", "")
        if not availability:
            add_issue(issues, "error", index, "availability", "missing_value", "availability is blank")
        elif availability not in ALLOWED_AVAILABILITY:
            add_issue(
                issues,
                "error",
                index,
                "availability",
                "invalid_availability",
                f"use one of: {', '.join(sorted(ALLOWED_AVAILABILITY))}",
            )
        elif availability in {"preorder", "backorder"} and not row.get("availability_date", ""):
            add_issue(
                issues,
                "error",
                index,
                "availability_date",
                "missing_availability_date",
                f"availability_date is required for {availability}",
            )
        elif row.get("availability_date", "") and not valid_availability_date(row["availability_date"]):
            add_issue(
                issues,
                "error",
                index,
                "availability_date",
                "invalid_availability_date",
                "use an ISO 8601 date such as 2027-01-31T00:00Z",
            )

        price_value = row.get("price", "")
        parsed_price = parse_price(price_value) if price_value else None
        if parsed_price is None:
            add_issue(
                issues,
                "error",
                index,
                "price",
                "invalid_price",
                "use a positive numeric amount followed by an ISO 4217 currency, for example 19.99 USD",
            )
        else:
            amount, currency = parsed_price
            if currency not in ISO_4217_CURRENCY_CODES:
                add_issue(
                    issues,
                    "error",
                    index,
                    "price",
                    "invalid_currency",
                    "currency must be a recognized three-letter ISO code",
                )
            if amount <= 0:
                add_issue(issues, "error", index, "price", "non_positive_price", "price must be greater than zero")

            sale_value = row.get("sale_price", "")
            if sale_value:
                parsed_sale = parse_price(sale_value)
                if parsed_sale is None:
                    add_issue(
                        issues,
                        "error",
                        index,
                        "sale_price",
                        "invalid_price",
                        "sale_price must use the same amount-and-currency format as price",
                    )
                else:
                    sale_amount, sale_currency = parsed_sale
                    if sale_currency != currency:
                        add_issue(
                            issues,
                            "error",
                            index,
                            "sale_price",
                            "currency_mismatch",
                            "sale_price currency must match price currency",
                        )
                    if sale_amount <= 0 or sale_amount >= amount:
                        add_issue(
                            issues,
                            "error",
                            index,
                            "sale_price",
                            "sale_price_not_lower",
                            "sale_price must be greater than zero and lower than price",
                        )

        condition = row.get("condition", "")
        if condition and condition not in ALLOWED_CONDITION:
            add_issue(
                issues,
                "error",
                index,
                "condition",
                "invalid_condition",
                f"use one of: {', '.join(sorted(ALLOWED_CONDITION))}",
            )

        gtin = row.get("gtin", "")
        if gtin and not valid_gtin(gtin):
            add_issue(
                issues,
                "error",
                index,
                "gtin",
                "invalid_gtin",
                "GTIN must be an 8, 12, 13, or 14 digit value with a valid checksum",
            )

        brand = row.get("brand", "").casefold()
        if brand in PLACEHOLDER_BRANDS:
            add_issue(
                issues,
                "error",
                index,
                "brand",
                "placeholder_brand",
                "do not submit a placeholder brand such as Generic or N/A",
            )

    return issues


def lint_feed(path: Path, delimiter: Optional[str] = None) -> Dict[str, Any]:
    headers, rows, chosen_delimiter = read_feed(path, delimiter)
    issues = lint_rows(headers, rows)
    error_count = sum(issue.severity == "error" for issue in issues)
    warning_count = sum(issue.severity == "warning" for issue in issues)
    return {
        "tool": "gmc-feed-linter",
        "version": VERSION,
        "file": path.name,
        "delimiter": "tab" if chosen_delimiter == "\t" else chosen_delimiter,
        "row_count": len(rows),
        "status": "pass" if error_count == 0 else "fail",
        "error_count": error_count,
        "warning_count": warning_count,
        "issues": [issue.as_dict() for issue in issues],
    }


def render_text(report: Dict[str, Any]) -> str:
    lines = [
        f"{report['tool']} {report['version']}",
        f"file: {report['file']}",
        f"rows: {report['row_count']}",
        f"status: {report['status']}",
        f"errors: {report['error_count']}",
        f"warnings: {report['warning_count']}",
    ]
    for issue in report["issues"]:
        lines.append(
            f"{issue['severity'].upper()} row {issue['row']} {issue['field']} "
            f"[{issue['code']}]: {issue['message']}"
        )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Lint a Google Merchant Center CSV/TSV product feed locally; no network access is used."
    )
    parser.add_argument("feed", type=Path, help="path to a CSV or TSV product feed")
    parser.add_argument("--delimiter", choices=[",", "\\t", ";"], help="override delimiter detection")
    parser.add_argument("--format", choices=["text", "json"], default="text", help="console/output format")
    parser.add_argument("--output", type=Path, help="write the selected report format to this path")
    return parser


def output_path_overlaps_input(input_path: Path, output_path: Path) -> bool:
    try:
        if output_path.exists() and output_path.samefile(input_path):
            return True
    except OSError:
        pass
    try:
        if output_path.resolve(strict=False) == input_path.resolve(strict=False):
            return True
    except OSError:
        pass
    try:
        return (
            output_path.parent.resolve(strict=False) == input_path.parent.resolve(strict=False)
            and output_path.name.casefold() == input_path.name.casefold()
        )
    except OSError:
        return False


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    delimiter = "\t" if args.delimiter == "\\t" else args.delimiter
    try:
        report = lint_feed(args.feed, delimiter=delimiter)
    except FeedInputError as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2

    rendered = (
        json.dumps(report, indent=2, sort_keys=True) + "\n"
        if args.format == "json"
        else render_text(report)
    )
    if args.output and output_path_overlaps_input(args.feed, args.output):
        print("output error: output path must differ from input feed", file=sys.stderr)
        return 2
    if args.output:
        try:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
        except OSError as exc:
            print(f"output error: {exc}", file=sys.stderr)
            return 2
    else:
        print(rendered, end="")
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())
