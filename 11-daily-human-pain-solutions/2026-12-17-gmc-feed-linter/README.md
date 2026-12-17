# Google Merchant Center feed linter

**Run date:** December 17, 2026 PST

**Result:** Built local prototype. No customer data, credentials, API calls, submissions, purchases, or revenue were used.

## Problem

Small ecommerce merchants and the agencies that manage their catalogs repeatedly export, update, and resubmit product feeds. Missing required fields, malformed prices or URLs, duplicate IDs, invalid availability values, and bad identifiers can create item-level disapprovals or limited performance in Google Merchant Center. The recurring job is to catch deterministic feed defects before upload and isolate the rows that need a human fix.

## Target buyer

Primary buyer: a small ecommerce store operator with a catalog maintained in a spreadsheet, store export, or feed app.

Secondary buyer: a freelancer or small ecommerce agency that checks several client catalogs before a scheduled Merchant Center refresh.

The buyer assumption is not verified by an interview or a paid request in this run.

## Validation evidence

Retrieved December 17, 2026 PST. URLs are public and were checked without a login.

1. **Google Merchant Center product data specification**
   https://support.google.com/merchants/answer/7052112?hl=en
   Google lists `id`, `title`, `description`, `link`, `image_link`, `availability`, and `price` as required or required alternatives, documents limits such as 150 characters for titles and 5,000 for descriptions, and specifies supported availability and price formats. It also says GTINs must be valid when supplied.
2. **Google guidance on product data quality disapprovals**
   https://support.google.com/merchants/answer/13693497?hl=en
   Google says products that do not meet data quality requirements may be disapproved and will not appear on Shopping ads or free listings. The page names missing or invalid identifiers, missing required attributes, price or availability mismatches, and other feed defects as issues to fix before resubmission.
3. **DataFeedWatch public pricing and trial path**
   https://www.datafeedwatch.com/pricing
   The public page lists a Shop plan at $64/month for one store and 1,000 products, a Merchant plan at $84/month, and an Agency plan at $239/month. It exposes a 15-day free-trial signup path and includes feed review, channel feeds, and higher-tier feed error clean-up.
4. **FeedManager public pricing**
   https://www.feedmanager.org/pricing/
   The public page lists a Standard plan at $20/month and a Pro plan at $50/month with product-feed refreshes, Google promotions, landing-page checks, and Merchant Center data. It states that the product is sold to businesses and publishes a checkout payment method.

**Evidence strength:** Strong validation signal. Google documents a recurring operational failure mode, and two independent vendors publish paid product-feed plans with public pricing or checkout paths. This is not proof that this prototype has a paying customer, proof of a buyer interview, or proof of revenue.

## Real payment signal

Public pricing and trial/checkout paths only. No direct paid request was found or submitted. No purchase was made. **Revenue received: $0.**

## Current workaround

A merchant or agency can use the Merchant Center Diagnostics view, export the catalog, inspect rows in a spreadsheet, correct the source system, and upload again. A feed-management vendor can automate channel formatting, scheduled updates, monitoring, and setup support. The public paid plans above show that businesses already pay to reduce this broader feed-management workload.

## Proposed solution

`gmc_feed_linter.py` is a local, read-only first-pass checker for a CSV or TSV feed. It:

- detects CSV/TSV input and normalizes common header spelling;
- checks required columns and row values for IDs, title and description length, absolute HTTP(S) URLs, availability values, conditional availability dates, and positive `price` values with ISO 4217 currency codes;
- checks duplicate IDs, sale-price ordering, supported condition values, placeholder brands, and GTIN length/checksum;
- emits a human-readable report or deterministic JSON with row, field, code, and message for every issue; and
- exits nonzero when errors exist, so it can be placed before a scheduled feed upload.

The tool does not call Google, fetch URLs, validate image dimensions, compare a feed with a live product page, update Merchant Center, rewrite catalog data, or provide policy/legal advice.

## Pricing hypothesis

Assumption only: offer a $49 one-time feed triage for a small catalog, then test a $19/month local or hosted recurring checker for one store and one feed. The hypothesis is intentionally below the public $20 to $64/month entry points because this prototype covers linting, not feed transformation, syncing, monitoring, or managed setup. This price has not been tested and should not be treated as a quote or forecast.

## Scope and exclusions

Included: synthetic or locally supplied CSV/TSV catalog files, deterministic checks, text and JSON reports, and a manual review checkpoint before any upload.

Excluded: Merchant Center credentials, Google API access, file uploads, live URL requests, image fetches, feed rewriting, auto-fix, policy appeals, ad performance claims, tax or legal advice, customer records, and any automatic submission or purchase.

Treat production exports as potentially confidential business data. Keep them outside Git and outside the public repository. The committed tests use only synthetic `example.test` URLs and made-up catalog values.

## Setup and usage

Requires Python 3.9 or later and no third-party packages.

```bash
cd 11-daily-human-pain-solutions/2026-12-17-gmc-feed-linter
python3 gmc_feed_linter.py /path/to/products.csv
python3 gmc_feed_linter.py /path/to/products.tsv --format json --output "$TMPDIR/gmc-feed-report.json"
```

The expected core columns are:

```text
id,title,description,link,image_link,availability,price
```

`structured_title` and `structured_description` can be used as alternatives to the plain title and description columns. Optional checks include `availability_date`, `sale_price`, `condition`, `brand`, and `gtin`.

A pass means this local subset found no errors. It does not mean Google will approve the feed. Recheck Google's live specification before using the linter for a real catalog.

## Reproducible test

```bash
python3 -m unittest -v test_gmc_feed_linter.py
python3 gmc_feed_linter.py --help
```

The tests create synthetic CSV/TSV files in `$TMPDIR`, exercise a clean pass, malformed values, duplicates, conditional availability, sale-price ordering, delimiter detection, missing headers, and missing-file handling. No feed is uploaded or fetched.

## Risks

- Google's requirements vary by country, destination, category, and account. This is a conservative subset, not an approval oracle.
- A valid URL string is not proof that the page exists, is crawlable, or shows the same price and availability.
- GTIN checksum validation cannot prove that an identifier belongs to the submitted brand or product.
- The prototype reads the whole file into memory and has no incremental report storage.
- The current offer has no user interviews, conversion data, or paid pilot. The next version should be driven by real error samples supplied voluntarily by a qualified buyer, with sensitive data removed before any review.

## Next measurable sales test

Create a public, no-login landing page describing the one-store feed triage and its $49 fixed-price hypothesis. Measure 10 qualified store-owner or ecommerce-agency visits and require one paid checkout or one explicitly budgeted request before adding transformations, API access, or managed monitoring. Do not count a page view, demo, or reply as a sale.

## Test result

- `python3 -m unittest -v test_gmc_feed_linter.py`: **6 tests passed**.
- `python3 -m py_compile gmc_feed_linter.py test_gmc_feed_linter.py`: **passed**.
- `python3 gmc_feed_linter.py --help`: **exit 0**.
- Synthetic clean CSV CLI run: **exit 0**, JSON status `pass`, one row, zero errors.
- Synthetic malformed CSV CLI run: **exit 1** as designed, with four deterministic errors for the bad row.
- No revenue was received.
