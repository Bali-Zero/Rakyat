# Private impact simulation

Kita shows an estimate for one member. The simulation cannot grant entitlement, write to payroll or a bonus ledger, send a message or initiate a payment. The separate innovation estimate never uses the monthly limit.

## Availability

Ship migration 479 with the feature disabled. The server checks both active human accounts on each request and again inside the write transaction. The first account must also be an existing owner. A different administrator, an assistant or a service account cannot participate.

Keep all settings private. Leave them unset unless the owner authorises a pilot.

- `KITA_IMPACT_PAIR` contains two distinct immutable team IDs separated by a comma, owner first.
- `KITA_IMPACT_UNIT_IDR` is the positive integer conversion for one unit, up to seven digits.
- `KITA_IMPACT_START` is the first included Bali date in ISO form. Only the 90 days starting there count. The first and last months may be partial. Review can continue after the last day.
- Optional `KITA_IMPACT_TARGETS` maps each agreed month (`YYYY-MM`) to measures with a two-integer array of baseline and target in basis points. The target must rise for `usage` and `completion` and fall for `contacts`. An omitted measure remains unavailable. Agree these rates before entering evidence for that month.

The first record fixes the pair, start, unit and rules version. The first entry in a month also fixes its agreed targets. Changes fail closed. Disable by unsetting the pair and preserve the records. Do not revise historical settings or reuse the table for another pilot.

## Independent evidence

1. Agree the question, eligible population, comparison, dates, attribution, exclusions, observation period and source query in a private record. Freeze a reproducible snapshot including failures and reversals. Confirm authorisation before claiming an operational change.
2. Issue a unique source reference per measurement and stable codes for all underlying benefits. Use opaque random references of 10–32 ASCII letters or digits, case insensitive. Keep the private register outside the app. Never use a name, account number, client identifier, URL, credential or raw document.
3. The member enters counts and codes. A correction supersedes a pending submission and retains its history. After the period closes the owner independently reruns the source and re-enters the measurements and benefit codes without seeing the proposed figures. A mismatch cannot be verified. Reject with a reason if the source, attribution or coverage is uncertain.
4. A member can contest a rejection or verification before signature. A contested amount leaves the estimate until reviewed. Only the owner can sign after all submissions have a decision. Signing locks the month, including the separate award review. An absent result remains unknown even when signed.

Source and benefit fingerprints reserve the same result across months, categories and awards while a claim is active. Rejection releases the reservation. The owner must check for relabelled or partly overlapping benefits against the register. Matching inputs show reproducibility. The reviewer must still establish provenance.

## Measurement

See `impact_rules.py` for exact calculations. The server uses unrounded fractions for thresholds and applies only the highest eligible step. An empty cohort cannot prove zero errors. Check the complete attribution chain for new customers. Compare like populations and exclude tests, existing customers, duplicate or unsolicited records and reversals. Confirm actual use and costs for any financial benefit.

The owner can compare aggregate handoffs, matches, invoices, portal writers and settlements over equal completed Bali days. The handoff comparison excludes the last day in both samples when a full follow-up day is missing. Missing data stays unavailable. These counts provide context only. No person receives automatic credit from team activity, releases or traffic.
