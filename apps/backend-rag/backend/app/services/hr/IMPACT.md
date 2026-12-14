# Private impact simulation

Kita shows an estimate for one member. The simulation cannot grant entitlement, write to payroll or a bonus ledger, send a message or initiate a payment. The separate innovation estimate never uses the monthly limit.

## Availability

Apply migrations 479 and 481 with the feature disabled. The server checks both active human accounts on each request and again inside the write transaction. The first account must also be an existing owner. A different administrator, an assistant or a service account cannot participate.

Keep all settings private. Leave them unset unless the owner authorises a pilot.

- `KITA_IMPACT_PAIR` contains two distinct immutable team IDs separated by a comma, owner first.
- `KITA_IMPACT_UNIT_IDR` is the positive integer conversion for one unit, up to seven digits.
- `KITA_IMPACT_START` is the first included Bali date in ISO form. Only the 90 days starting there count. The first and last months may be partial. Review can continue after the last day.
- Optional `KITA_IMPACT_TARGETS` maps each agreed month (`YYYY-MM`) to measures with a two-integer array of baseline and target in basis points. The target must rise for `usage` and `completion` and fall for `contacts`. An omitted measure remains unavailable. Agree these rates before entering evidence for that month.

The first record fixes the pair, start, unit and rules version. The first decision or claim in a month also fixes its agreed targets and cohorts. Changes fail closed. Disable by unsetting the pair and preserve the records. Do not revise historical settings or reuse the table for another pilot.

## Automatic evidence

`KITA_IMPACT_COHORTS` is optional private JSON keyed by month, then by metric. It binds an agreed intervention and its eligible population to one member. Do not assign broad team totals. Use an independent private agreement dated before the work begins. Keep all configuration outside version control.

- Each entry takes a unique opaque `benefit` code, `approved` date, `minimum` sample count and `max_age_hours` from 1 to 168. Use ISO dates and Bali calendar boundaries. Every comparison takes a fixed earlier `baseline` start with the same duration as the agreed period.
- `speed` compares the server's 75th percentile for the same `workflow`, `engine` and number of `steps`. For a specific `service`, `usage` counts new visible case clients who uploaded a retained document. `completion` counts first invitation recipients who registered. Check the agreed target for each rate. Exclude inactive, deleted and flagged clients in both samples. Follow the portal visibility rules for cases and vault files. A valid stored client upload can be smaller than a kilobyte. Ignore invitation uses outside the validity interval.
- `leads` requires a service, `article` and entry `journey`. Authenticated conversions must match the server handoff, CRM match and service. Compare a verified exposure census including a control group. Each window closes its own follow-up. The current exposure comparison stops at the instrument watermark.
- `paid` uses the same handoff, service and article selectors as `leads`. A customer counts once, on their first complete purchase across services, only when that first purchase belongs to the agreed service and follows the handoff and conversion. The comparison has the same lookback for open enquiries. Ambiguous first services withhold the measurement. A bank day that straddles the handoff or conversion cannot prove the required order. Keep it pending even if the invoice was issued that day.
- `stalls` checks a service from its first full settlement to the first recorded processing start for each eligible case. The full day must elapse even for an early start. A late, uncertain or missing start needs an independent finding. Supply a `case` digest (SHA-256 of the ASCII string `case:` followed by the decimal practice key) and a boolean `system` for each unresolved case. Date the finding after maturity and the latest known start and confirmation. Investigation can continue after the month ends. The current register determines which cases need findings. A finding covers that case and does not need republication at month end. Unreviewed findings compete across periods only while they still cover the exact outstanding cases and pass the timing checks. A reversed case releases an unreviewed finding. Prior reservations stay in place.
- A positive transition to fully paid must stand unreversed. Check every linked invoice and place the receipt at the last payment in that set. Include earlier unreversed partial postings. A deposit cannot start the clock and a paid-to-paid addition cannot reset it. A zero-value link never establishes a payment. If it moves the only recorded payment date beyond the original confirmation, withhold the measurement until accounting can establish the date. Use the earliest and latest possible times for bank dates. A duplicate receipt or repeated link adds no credit. A missing or inconsistent link blocks the result, including when the confirmation arrived after month end. A later reversal changes an unsigned estimate. Signed history never changes.
- A complete read of a closed business register can cover a quiet month end. A silent timing producer needs evidence of continued recording. A separate instrument needs an explicit coverage watermark through its own close.
- The page loads on entry and checks every visible minute and on return. A read never records a decision. Confirmations and disputes reference an exact reading. The owner checks the evidence and attribution independently after close, without entering source counts. Changed measurements require a fresh review. Signing rechecks all assigned measures and freezes the results. Historical reads use only the saved snapshots.

## Independent instruments

Trusted server adapters can publish complete versioned windows with `impact_observations.publish`. No web route accepts writes to that table. Each publication needs a unique increasing watermark, an independent expected census size and records with a stable opaque `code`, an offset-aware `at` and exactly the typed `data` fields in `_FIELDS`. Supply observations of individual units, including failures, with no identity, free text, score or payout. A correction republishes the whole observation window. Windows contain at most 5,000 units. The server normalizes timestamps and stores at most two MiB per window. Partial delivery withholds credit. Do not invent historical observations.

These feeds cover comparable task timings net of extra work and overlap, controlled visits, checked duplicates, incorrect overwrites, recurrences, answered contact cases, production checks, approved reports and adopted initiatives. The separate innovation assessment requires one closed year ending at the exclusive `annual_end` and includes actual delivery and upkeep costs. Sources without an independent producer stay unlinked. The isolated database tests exercise each contract.

## Exceptions without an automatic source

1. Agree the question, eligible population, comparison, dates, attribution, exclusions, observation period and source query in a private record. Freeze a reproducible snapshot including failures and reversals. Confirm authorisation before claiming an operational change.
2. Issue a unique source reference per measurement and stable codes for all underlying benefits. Use opaque random references of 10–32 ASCII letters or digits, case insensitive. Keep the private register outside the app. Never use a name, account number, client identifier, URL, credential or raw document.
3. Only for a missing source outside the assigned measures, the member may supply counts and codes. A correction supersedes a pending submission and retains its history. After the period closes the owner independently reruns the source and re-enters the measurements and benefit codes without seeing the proposed figures. A mismatch cannot be verified. Reject with a reason if the source, attribution or coverage is uncertain.
4. A member can contest a rejection or verification before signature. A contested amount leaves the estimate until reviewed. Only the owner can sign after all submissions have a decision. Signing locks the month, including the separate award review. An absent result remains unknown even when signed.

Source and benefit fingerprints reserve the same result across months, categories and awards, including after rejection, correction or dispute. The cohort always reserves its own code. Only a ready measurement can reserve additional event references in a review snapshot. A collision or missing coverage conveys no ownership. A later duplicate cannot block the original claimant. A partial publication or a window containing misplaced events cannot claim other periods. A failed source blocks new manual claims and verifications until overlap can be checked. The owner must check for relabelled or partly overlapping benefits against the register. Matching inputs show reproducibility. The reviewer must still establish provenance.

## Measurement

See `impact_rules.py` for exact calculations. The server uses unrounded fractions for thresholds and applies only the highest eligible step. An empty cohort cannot prove zero errors. Check the complete attribution chain for new customers. Compare like populations and exclude tests, existing customers, duplicate or unsolicited records and reversals. Confirm actual use and costs for any financial benefit.

The owner can compare aggregate handoffs, matches, invoices, portal writers and settlements over equal completed Bali days. The handoff comparison excludes the last day in both samples when a full follow-up day is missing. Missing data stays unavailable. These counts provide context only. No person receives automatic credit from team activity, releases or traffic.
