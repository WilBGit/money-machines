# Demand Test Protocol

This is an interest-only validation test using a synthetic sample report. It collects no payment,
customer feed, contact detail, or other personal information.

## Definitions

A **qualified respondent** must:

1. identify as an ecommerce operator or agency; and
2. confirm recurring feed errors or rejected product listings.

Qualification is independent of willingness to pay.

Measure **willingness to pay** separately. An explicit `$49 yes` is counted only when a qualified
respondent selects “Yes, I would pay $49.” A qualified respondent may select no.

## Consent and recording

Recording requires explicit **consent**. The page stores only **anonymous aggregate** counters in
local browser storage. It does not store names, email addresses, phone numbers, free text, feeds,
IP addresses, or payment details. One browser can record one response to limit duplicate local
submissions; this does not verify ten distinct people globally, so distinctness requires human
review of the aggregate evidence.

## Measurement and stop rule

Track raw page visits separately from submitted responses, qualified respondents, and explicit
`$49 yes` responses. The target is 10 distinct qualified respondents and at least one explicit
`$49 yes`. Do not treat a qualified respondent as a purchase commitment unless they separately
select the explicit willingness-to-pay option.

Proceed only if the target is met and a human reviewer confirms the evidence. Otherwise report the
observed counts without extrapolation. This test does not collect payment or create an order.

## Safety limits

- Synthetic examples only; no customer uploads or production feed access.
- No advertising spend, unsolicited outreach, or automatic messages.
- No payment collection, self-purchases, transfers, or revenue claims.
- Metrics are local aggregate counters and remain zero until real, consented respondents submit.
