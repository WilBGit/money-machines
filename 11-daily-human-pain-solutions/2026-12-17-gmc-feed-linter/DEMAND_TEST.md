# Demand Test Protocol

This is an interest-only validation test using a synthetic sample report. It collects no payment,
customer feed, contact detail, or other personal information.

## Definitions
A qualified respondent must:
1. identify as an ecommerce operator or agency; and
2. confirm recurring feed errors or rejected product listings.
Qualification is independent of willingness to pay.
Measure willingness to pay separately. An explicit `$49 yes` is counted only when a qualified
respondent selects “Yes, I would pay $49.” A qualified respondent may select no.

## Consent and recording
Recording requires explicit consent. Production responses are sent to the local interest server and
counted in shared anonymous aggregate metrics (`visits`, `responses`, `qualified`, `paidYes`).
The browser generates only a random anonymous respondent ID. The server hashes that ID before
duplicate checks and stores no names, email addresses, phone numbers, free text, feeds, IP
addresses, or payment details. Synthetic requests are marked `synthetic:true` and are excluded
from production metrics.

One anonymous ID can record one production response. Anonymous metrics do not prove a distinct
human globally; distinctness requires human review of the evidence. Independent browser sessions
must nevertheless observe the same shared aggregate totals.

## Measurement and stop rule
Track raw page visits separately from submitted responses, qualified respondents, and explicit
`$49 yes` responses. The target is 10 distinct qualified respondents and at least one explicit
`$49 yes`. Stop expansion if those thresholds are not reached, if respondents request payment,
uploads, or advertising, or if any measurement/privacy defect is found.

Synthetic sample data is presentation-only and never counts toward production metrics. Testing may
use synthetic submissions to verify behavior, but production totals must remain unchanged.

## Safety constraints
- no payment collection;
- no customer uploads;
- no advertising spend;
- no unsolicited outreach;
- no personal details or contact fields;
- no unsupported revenue claims.
