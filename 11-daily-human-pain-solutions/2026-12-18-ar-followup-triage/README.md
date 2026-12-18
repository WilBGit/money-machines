# Accounts-receivable follow-up triage

**Run date:** December 18, 2026 PST

**Result:** Built a dependency-free, local prototype. It reads a user-supplied CSV or TSV, validates the rows, and produces a deterministic queue for overdue or due-today invoice follow-up. It does not send messages, access accounting systems, collect payments, or claim that an invoice will be paid.

## Problem

Small service businesses and their bookkeepers repeatedly review open invoices, calculate aging, remember when a customer was last contacted, and decide which account needs attention next. Xero describes seeing outstanding invoices, tracking what is owed, and sending reminders before or after the due date. InvoiceSherpa sells automated reminders and follow-ups for open invoices. The narrow problem for this prototype is the local pre-follow-up review, not collections or payment processing.

## Target buyer

Primary buyer: an owner or bookkeeper at a small service business that exports an invoice list to a spreadsheet before a weekly accounts-receivable review.

Secondary buyer: a fractional bookkeeper or small accounting practice that needs a repeatable first-pass queue across client exports.

These buyer assumptions were not confirmed by an interview or a paid request in this run.

## Validation evidence

Retrieved and checked December 18, 2026 PST. The pages were public and did not require a login. Prices and features can change, so confirm them before making a commercial offer.

1. **Xero online invoicing**
   https://www.xero.com/us/accounting-software/invoicing
   Xero says businesses can see outstanding invoices, track what they are owed, and have Xero send payment reminders before or after the due date. The same public page shows Buy now paths and published plan prices, including an Early plan normally listed at $27 per month and a Growing plan normally listed at $59 per month when retrieved. This is evidence that businesses pay for invoicing and follow-up workflow software, not evidence that this prototype has a customer.
2. **InvoiceSherpa pricing**
   https://www.invoicesherpa.com/pricing
   InvoiceSherpa lists $49 per month for up to 100 open invoices, $99 per month for 101 to 500, and $199 per month for unlimited open invoices. Its public page says all plans include unlimited payment reminders and automated follow-ups, and exposes a free-trial path. This is a direct public paid pricing signal for the recurring problem.
3. **QuickBooks guidance on past-due invoices**
   https://quickbooks.intuit.com/global/resources/invoicing/past-due-invoices-guide/
   QuickBooks explains that businesses need to follow up on past-due invoices and describes sorting invoices by customer or due date and using automatic reminders instead of a manual Word or Excel process. The page is official guidance from a major accounting vendor and supports the recurring workflow claim. Its guidance is not a buyer request or proof of demand for this specific tool.

**Evidence strength:** Strong validation signal for the problem category. One official accounting workflow page documents the recurring task, another official vendor page publishes invoicing plan prices, and InvoiceSherpa publishes paid pricing specifically for automated A/R reminders. This is not a paid request, interview, checkout for this prototype, or revenue.

## Real payment signal

Public pricing and trial paths only. No direct buyer request was found or submitted. No account was opened, no purchase was made, and no one was contacted. **Revenue received: $0.**

## Current workaround

A business can export or view open invoices in its accounting system, sort by due date, inspect prior reminder history, and manually decide what to contact. Xero and InvoiceSherpa automate more of that workflow for customers willing to use a connected accounting or payment platform. A spreadsheet review remains a plausible low-cost workaround for a small bookkeeper, but that assumption was not interviewed in this run.

## Proposed solution

`ar_followup_triage.py` is a local, read-only preflight report. It:

- detects comma-separated, tab-separated, and semicolon-separated input;
- normalizes common header spellings;
- validates invoice IDs, required fields, ISO dates, positive amounts, three-letter currencies, supported statuses, duplicate IDs, and issue-date ordering;
- calculates overdue, due-today, and upcoming buckets from an explicit `--as-of` date;
- marks an open or partial invoice for follow-up when it is due and has no reminder or its last reminder is at least seven days old;
- keeps paid, void, and disputed rows visible with non-contact actions;
- reports totals by currency without combining different currencies; and
- emits text or JSON while returning a nonzero exit code when validation errors exist.

The tool never sends email or SMS, calls an accounting API, fetches customer data, opens payment links, changes invoice status, calculates interest or late fees, or makes a collections or legal recommendation.

## Pricing hypothesis

Assumption only: sell a one-time $29 local export review for up to 200 rows, or test a $19 per month local report for a bookkeeper managing several weekly exports. These prices are deliberately below the public $49 per month InvoiceSherpa entry plan because this prototype does not integrate, send reminders, reconcile payments, or provide a customer portal. No price has been tested and no revenue is projected.

## Scope and exclusions

Included: synthetic or locally supplied invoice CSV/TSV files, deterministic validation, aging buckets, reminder-age triage, text or JSON output, and a manual review checkpoint.

Excluded: accounting credentials, bank or payment data, customer contact details beyond the local `customer` label, email/SMS sending, payment collection, accounting-system writes, late-fee or interest calculations, credit decisions, debt-collection advice, tax advice, legal advice, and automatic follow-up.

Treat production exports as confidential business records. Keep them outside Git and outside the public repository. The committed example uses invented names, IDs, and amounts only.

## Setup and usage

Requires Python 3.9 or later and no third-party packages.

```bash
cd 11-daily-human-pain-solutions/2026-12-18-ar-followup-triage
python3 ar_followup_triage.py examples/sample_invoices.csv --as-of 2026-12-18
python3 ar_followup_triage.py examples/sample_invoices.csv --as-of 2026-12-18 --format json --output "$TMPDIR/ar-report.json"
python3 -m unittest -v test_ar_followup_triage.py
```

Required columns are:

```text
invoice_id,customer,due_date,amount,status
```

Optional columns are `issue_date`, `currency`, and `last_reminder_date`. Dates must use `YYYY-MM-DD`. Supported statuses are `open`, `partial`, `paid`, `void`, and `disputed`. The explicit as-of date is required so a report can be reproduced and reviewed.

For triage totals, `amount` should be the current outstanding balance in the row's currency. The tool does not infer a remaining balance for a partial invoice.

Exit codes are `0` for a clean report, `1` when input validation errors are present, and `2` for a missing or unreadable input file or invalid command-line arguments.

## Test result

The reproducible test suite uses only temporary synthetic CSV/TSV files and does not contact an accounting system or send a message.

- `python3 -m unittest -v test_ar_followup_triage.py`: **6 tests passed**.
- `python3 -m py_compile ar_followup_triage.py test_ar_followup_triage.py`: **passed**.
- Clean committed sample CLI run: **exit 0**, four input rows, two follow-up rows, one overdue row, one due-today row, and zero errors.
- Malformed synthetic CLI run: **exit 1** with seven deterministic validation errors; no queue rows were emitted.
- `git diff --check`: **passed**.
- No customer data, credentials, accounting API calls, messages, payments, or uploads were used.

## Risks

- A due date and reminder date do not prove that an invoice is collectible or that a customer should be contacted.
- The seven-day reminder interval is a product assumption, not an accounting rule or a recommendation for every business.
- The report does not reconcile payments, detect partial-payment amounts, calculate currency conversion, or prove that an export is complete.
- Disputed invoices are held for review, but this is not legal or collections advice.
- Customer labels and invoice amounts can be confidential. Users must not commit production exports.
- The prototype has no integration, user interview, conversion data, paid pilot, or evidence that the proposed $29 or $19 prices will convert.

## Next measurable sales test

Create one public, no-login page for the local A/R export review and its $29 fixed-price hypothesis. Measure 10 qualified visits from small service-business owners or bookkeepers and require one paid checkout or one explicitly budgeted request before adding integrations, outbound messaging, reconciliation, or payment features. Do not count a page view, demo, free trial, or reply alone as a sale.