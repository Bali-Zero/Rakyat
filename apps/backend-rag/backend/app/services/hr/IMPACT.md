# Private impact pilot

Kita estimates one member's results. The default simulation creates no ledger entry.
With a separate owner grant, signing a verified monthly result can approve a bonus.
Salary, payment and staff notifications remain separate. The innovation award is excluded.

## Monthly bonus posting

Apply migration 487 and deploy both services before opting in. Set the private
`KITA_IMPACT_BONUS_PILOT` to the current `impact_records.pilot` digest for the authorised
owner, member, plan version, unit and launch. Removing it stops new postings. Existing
signatures keep their original meaning. There is no backfill.

A positive verified monthly result requires the owner's explicit confirmation of its amount
and bonus month. Check for overlap with previous awards, including manual entries. The
server computes the amount and resolves the member's active payroll card. It proposes the
earliest open bonus month from the earned period through today in Bali. If a run closes,
reload and confirm the new month. A stale quote or missing payroll card leaves the period
unsigned. Zero and award-only signatures create no bonus.

The signature records the confirmed month, amount and ledger ID with the evidence.
The signature and approved ledger row commit together. The row identifies its earned
month by `impact_period` and retains the normal run, hold and payment lifecycle. The
member summary, administrative totals and exports use that same row. Never add the
amount separately to salary or post another manual bonus for the same result.

## Availability

Apply migrations 479, 481 and 482 with the feature disabled. The server checks both active human accounts on each request and again inside the write transaction. The first account must also be an existing owner. A different administrator, an assistant or a service account cannot participate.

Keep all settings private. Leave them unset by default.

### Optional observer during an active pilot

The owner can grant one further active human team account read access. Set the private
`KITA_IMPACT_OBSERVER` to the exact owner, member and observer IDs in that order, comma-separated.
Removing that setting revokes access. It does not change the pair, plan or proof history.
The grant does not apply to a different pair or to the pre-pilot view. The observer sees rules,
statuses and amounts. Evidence, team comparisons, review notes and all decisions stay private.

### View access before a pilot

With owner approval, set only `KITA_IMPACT_VIEW_PAIR` (two distinct active team IDs, owner first, comma-separated) and `KITA_IMPACT_UNIT_IDR`. Use a release containing the view-only checks on both services. The existing two-person identity checks apply. A mixed configuration denies access, even when an extra setting is empty.

This opens the current Bali calendar month. The statement reads the actual limits and team activity indicators. Only the owner sees the comparison totals. No start date, individual result, assignment or proof is created. Writes are rejected before parsing the request. Prior proof history blocks this view. Remove the view settings to turn it off. Older servers ignore the view pair.

### Active simulation

This requires separate authorisation, agreed scope and preflight checks. Leave `KITA_IMPACT_VIEW_PAIR` unset.

- `KITA_IMPACT_PAIR` contains two distinct immutable team IDs separated by a comma, owner first.
- `KITA_IMPACT_UNIT_IDR` is the positive integer conversion for one unit, up to seven digits.
- `KITA_IMPACT_START` is the first included Bali date in ISO form. Only the 90 days starting there count. The first and last months may be partial. Review can continue after the last day.
- Optional `KITA_IMPACT_TARGETS` maps each agreed month (`YYYY-MM`) to measures with a two-integer array of baseline and target in basis points (`passports` takes three: baseline, first goal, higher goal). The target must rise for `usage` and `completion` and fall for `contacts` and `replies`. The monthly ceiling is the constant `MONTHLY_CAP` (120 units, IDR 6,000,000 at 50,000) and does not follow the number of rules: the signed total never exceeds it. An omitted measure remains unavailable. Agree these rates before entering evidence for that month.

The first record fixes the pair, start, unit and rules version. The first decision or claim in a month also fixes its agreed targets and cohorts. Changes fail closed. Disable by unsetting the pair and preserve the records. Do not revise historical settings or reuse the table for another pilot.

### Owner preview before assigning portal usage

For an active pilot, the optional private setting `KITA_IMPACT_USAGE_PREVIEW` takes
four comma-separated fields in order. Supply the current pilot digest, the open
month (`YYYY-MM`), the first comparison date (`YYYY-MM-DD`) and a single lower-case
service code. The owner sees distinct clients with retained uploads and all eligible
clients for each window. The earlier window has the full period's duration.
The current window stops at the statement snapshot. Both must have complete,
nonempty samples. These counts cover every upload path and include clients without
portal access. They cannot establish individual attribution.

This read does not reserve a benefit, change the plan or require a decision.
It disappears with the first record in the month, a usage target or assignment,
or the close of the period. Remove the setting when the comparison ends.

## Confirming the first portal observation

An owner may explicitly confirm the opening portal observation and the opening sign-up,
production journey, repeat-contact, reply, invitation and passport observations (`usage`, `completion`,
`workflows`, `contacts`, `replies`, `invitations`, `passports`) on the second Bali day of a partial launch month. Every other
measure keeps the rule that its approval cannot fall after the period starts. Keep the actual approval date. Before
activation check the dated owner decision, the original service and comparison,
both live identities, the agreed rate, the minimum and the absence of any
existing proof in that month. A preview or a target alone cannot assign credit.
Never use this to change signed or submitted terms.

For this exception only, provision the cohort and the private
`KITA_IMPACT_USAGE_CONFIRMATION` setting in the same release after deploying
support. The setting is `impact.digest` of an array containing these values in order.

1. The string `opening-usage-v1` and the current rules version as separate elements
2. The ordered pair of owner and member IDs as one array, the integer unit and the launch ISO date
3. The two usage rates in basis points as one array and the full validated usage cohort from `model_dump()`

Sign-ups use their own `KITA_IMPACT_COMPLETION_CONFIRMATION`, computed the same way with
`opening-completion-v1` as the first string, the agreed `completion` rates and the validated
`completion` cohort. A confirmation that matches no late cohort blocks the pilot, per measure.

Production journeys and repeat contacts use `KITA_IMPACT_WORKFLOWS_CONFIRMATION` and
`KITA_IMPACT_CONTACTS_CONFIRMATION`, with `opening-workflows-v1` and `opening-contacts-v1`.
Contacts bind their agreed baseline and target pair like the rates above. Journeys have no
rate, so the third group is the array `["every-check-passes", <the cohort's minimum>]`: the agreed
number of checks, every one of which has to pass. Each confirmation is consumed only by its own
measure. Replies use `KITA_IMPACT_REPLIES_CONFIRMATION` and `opening-replies-v1`, bind the baseline and
target pair like contacts (a share to stay at or below) and are read from the feed with one boolean
per question, `late`: no human reply within 4 hours. The publisher leaves out questions younger than 4 hours at its watermark, since `late` has no "too early to tell" value, and gives `replies` events codes of their own: a code shared with another measure reads as an overlap and earns neither. Adding a measure never changes the fingerprint of
another; a test pins the usage and completion values.

Invitations (`invitations`, own `KITA_IMPACT_INVITATIONS_CONFIRMATION`, `opening-invitations-v1`, a rate with its baseline and target, no service) is a native read-only query: each active, lead or prospect client with a new case in the period counts once, from their first new case of the period, provided no portal account existed when it opened. A client team member row is not an account: every client with an email gets one with a placeholder PIN. The account at the time of the case is an ACTIVE real row (`team_members.active`), older than the case or with an invitation used by then, and with no invitation used after the case (so a registration after the case, which reactivates the row, never erases the success it earned). A deactivated real account does not work, so that client needs an invitation and a later registration is a true success (6 such accounts in production on 16 December, none in either window). Known limit: the flag is the one of today, so a row deactivated after the case counts as no account from then on. Success is an invitation created from that case until the period ends whose email was sent: an `email_send_log` row of the same client, status `sent`, created from one minute before to one day after the invitation, type `portal_invitation` (type `welcome` only for an invitation created before 16 December 2026 08:53 UTC, when invitations got their own type). A client invited before the case counts when invited again after it; resends are one success. An invitation with no sent email does not count and the page reports how many there are. A client with no email on file cannot be invited and stays in the count.

Passports (`passports`, own `KITA_IMPACT_PASSPORTS_CONFIRMATION`, `opening-passports-v1`, no service, area protection) is a native read-only query with two steps: its target is three integers in basis points, the baseline then a first and a higher goal, and the confirmation binds all three. Reaching the first goal pays 5 units, the second 10 units (IDR 250,000 and 500,000 in all at 50,000). The unit is the client: an active client, not a test or marked one, with at least one passport document (type passport or paspor) uploaded in the period that has a row in the reading queue (`crm_passport_ocr_jobs`). The client counts once however many documents they sent, and deleted and archived documents keep the client in the count, so uploading one readable passport several times does not raise the share and replacing a blurred photo does not lower it. Left out: family documents, documents of inactive clients (their jobs are refused as `passport_ocr_inactive_client`) and team intake documents with no queue row. A client succeeds when any of those documents has a completed job, completed before the window ended, whose extraction equals the client card: passport number in its canonical form, name as a set of words, birth date (`date_of_birth`, else `birth_date`) and expiry (`passport_expiry`). A reading counts only if it was completed before the window ended, so a job repaired later changes neither the baseline nor a closed period; the card is read as it is when the page is read, so a card edited later (a renewed passport, say) can change a reading until the owner has confirmed it. A client who has not succeeded waits while the period is open, so the reading stays incomplete and the page says how many wait, and counts as not read once the period has closed. An extraction with no dates or a card with no date cannot be checked and never succeeds. Reader contract: any reader is accepted, including one the member brings, if it completes the job through the operator receipt with the holder's name, passport number, birth date and expiry, and the MRZ check digits passed; a read without dates cannot be counted. The operator receipt keeps `date_of_birth` and `expiry_date` from the checked MRZ line (birth century by pivot on the whole date, expiry 20xx); a receipt already applied without dates is still reported as applied. Known limits: a passport removed for good takes its queue row with it; a job in review is the member's repair and is not reopened here.

The extra step is computed, never read or recorded: when each of `workflows`, `passports`, `invitations`, `completion`, `usage` and `replies` stands at its highest step (the passports at their higher goal), the month earns 5 more units (IDR 250,000 at 50,000). It is derived by `month_total` from the same verified estimates the signature binds, so the page, the signing estimate and the statement agree; a missing measure or the passports at their first goal only give no extra. It counts toward the monthly ceiling like everything else, sits in no area and has no setting. The statement carries it as `extra` (cap, amount, provisional, the six measures).

This binds the configuration to the recorded agreement. It neither authenticates
an owner nor approves a payment. Keep the setting with the cohort for future
reads. An unmatched confirmation blocks the pilot. Older builds reject this
late date. Before any proof, roll back both settings together before reverting
the code. After a proof, preserve the original plan and use a compatible build.

For `usage`, a complete, fresh sample below the minimum can display its percentage. It cannot
produce an estimate or a verification. Sign-ups below the minimum read as incomplete
instead and show no rate. Check access during the assessment and
the individual's contribution. For `usage` the owner also sees how many eligible clients
have an active portal account now, when available. That advisory count cannot
change the denominator, a review token or the approved amount.

## Automatic evidence

`KITA_IMPACT_COHORTS` is optional private JSON keyed by month, then by metric. It binds an agreed intervention and its eligible population to one member. Do not assign broad team totals. Use an independent private agreement dated before the work begins except for the opening observation above. Keep all configuration outside version control.

- Each entry takes a unique opaque `benefit` code, `approved` date, `minimum` sample count and `max_age_hours` from 1 to 168. Use ISO dates and Bali calendar boundaries. Every comparison takes a fixed earlier `baseline` start with the same duration as the agreed period.
- `speed` compares the server's 75th percentile for the same `workflow`, `engine` and number of `steps`. The timer covers a preparation phase including parallel entity and knowledge work. Client page load remains unmeasured.
- From migration 482, the writer marks serving processes using the production app, environment, API or RAG group and machine presence. It stores a nullable boolean. Exclude a workflow ID only if every matching run across both periods is known to be nonproduction. Matching events with missing or conflicting origin, including older unmarked rows, block the comparison. Never backfill by date. A quiet closed period needs a consistent later production run of the same series with an ID distinct from both periods.
- Before assignment, check the deployment marker, agreement, traffic composition and capture completeness independently in both periods. Requests sent to a serving machine can include tests. The marker alone proves neither organic demand nor attribution. Where the legacy analytics table is absent the migration skips it. Apply the additive column when provisioning that source before using it.
- Verify indexes and cost for the selected series and post-close period. Use a fresh pool connection outside a transaction for the analytics insert during rollout. Older binaries can run with the column in place. If removal is necessary before the first marked write, allow for an exclusive table scan. The lock timeout limits acquisition only.
- For a specific `service`, `usage` counts new visible case clients who uploaded a retained document. `completion` counts first invitation recipients who registered. With a `service` it counts only clients with a visible case of that service at invitation. Without one it covers every active client and service, with no case filter: a client counts when their first ever invitation falls in the period, and succeeds when any invitation of that period is used before it expires and before the period closes. Resends are one start. Check the agreed target for each rate. Exclude inactive, deleted and flagged clients in both samples. Follow the portal visibility rules for cases and vault files. A valid stored client upload can be smaller than a kilobyte. Ignore invitation uses outside the validity interval.
- `leads` requires a service, `article` and entry `journey`. Authenticated conversions must match the server handoff, CRM match and service. Compare a verified exposure census including a control group. Each window closes its own follow-up. The current exposure comparison stops at the instrument watermark.
- For both enquiries and purchases the WhatsApp link must end with the generated intent code in its message. An inbound match independently stamps the linked client's `lead_metadata` with `match_method=lead_id`, the same `lead_intent_id`, `source_app` and `context`. A session claim proves identity only. A lone touch in a time window can produce the same database joins with `phone_window`. That method supplies no evidence of the code.
- The client receipt is mutable. A missing, replaced or conflicting receipt on an otherwise eligible opportunity holds the measure in either period, including controls and open opportunities. Dropping it could improve the comparison. An unsigned decision needs rechecking after a loss of evidence. Signed results keep their snapshot. No message content or client identifiers enter the statement.
- `paid` follows the same matched handoff and configured service to the customer's first completed purchase across all services. A service entry made later can still account for an earlier, dated payment. Check the same lookback for open enquiries in both periods. A clearly earlier purchase in another service counts as zero. An unresolved order between services or a bank day that straddles conversion withholds the estimate.
- Migration 125 gives a practice one invoice. Support several instalments and repeated references to that invoice. The positive standing transition to paid, case state, linked invoice, client and covered balance must agree. A closing from partial needs an earlier standing deposit. Check the last payment date on the bill against that closing. A later zero-value link cannot restart the clock. An inconsistent date or a second invoice withholds the reading. Reversals remove provisional credit. A new standing payment on that invoice can restore it. A financial correction requires fresh review even if the count stays unchanged.
- `stalls` follows an agreed service from full payment. Wait a full day from the latest possible payment time. For undated payments, a case last updated before the window can be ruled out when the payment register also shows no relevant closing. This requires the practice update trigger. Creation and update times never start a payment clock.
- Accounting can start processing when it confirms or links payment. No status alone proves timely work. Check for a matching service delivery at or after full confirmation, followed by or simultaneous with a logged closure from a processing state accepted by the delivery workflow, including historical aliases. The closure must fall between the latest possible payment and 24 hours after the earliest possible payment, inclusive. Require a currently completed case without a conflicting event at or after closure. Delivery proves work by the deadline and earns no separate benefit.
- Otherwise require an independent finding. Supply a `case` digest (SHA-256 of the ASCII prefix `case:` followed by the decimal practice key) and a boolean `system` per unresolved case. Set it to true when the system caused the delay and false when independent evidence rules that out. Date the finding at or after maturity, full confirmation, every observed transition since payment and any matching delivery, even if it does not establish timely work.
- Findings and transitions may arrive after month end. A later change, including reopening or cancellation, can invalidate a finding and requires a fresh review until signature. The register determines which cases need findings, so a quiet month end needs no new publication. A status change alone cannot remove an obligation. A payment reversal, an exact client exclusion or reassignment to another service can remove a case from the group. Withhold results for uncertain service or client identity unless the case can be ruled out independently.
- For timing, inactive and soft-deleted customers still count. Exclude exact status or tag markers for test, sandbox, internal, spam or duplicate records after trimming and case normalization. A possible alias withholds the result. Current service and flag fields cannot establish earlier classifications. Before closing, check any reassignments, changing exclusions and backfilled transitions against independent history. Reject the measure if the group or event times cannot be substantiated.
- Valid findings compete across open periods while they cover the exact unresolved set. A case awaiting its first full day or a sample below the required minimum does not free another case's finding. A reversal releases an unreviewed finding for that case. Previous reservations stay in place. Delivery keeps one receipt per case. After repayment, a receipt from before the new payment cannot prove timely work, even if the service is closed again. Require a new finding and check prior reservations.
- A complete read of a closed business register can cover a quiet month end. A silent timing producer needs evidence of continued recording. A separate instrument needs an explicit coverage watermark through its own close.
- Before assigning a service, check representative volume with the agreed links, prior history and reversals. Each measure has a 700 ms read budget. For first purchases this includes both windows and coverage. A timeout withholds that measure. The 5,000-unit ceiling does not guarantee that a given cohort fits the time budget.
- The page loads on entry and checks every visible minute and on return. A read never records a decision. Confirmations and disputes reference an exact reading. The owner checks the evidence and attribution independently after close, without entering source counts. Changed measurements require a fresh review. Signing rechecks all assigned measures and freezes the results. Historical reads use only the saved snapshots.

### Which clients count

Check customer eligibility in both periods. The same marker rule applies to paid service obligations, which survive inactivity and archival. No tag text reaches the statement.

- Exact test, sandbox, internal, spam and duplicate markers exclude a record. Case and surrounding whitespace do not matter.
- An ordinary word such as `latest-campaign` still counts, including when no document or registration follows.
- A separate marker within a label, a synthetic or QA indicator, a portal pilot or a recognised variant such as `TestUser` or `testing` leaves eligibility unresolved. A missing WhatsApp receipt takes priority for the same candidate. Independent gaps in different periods may surface in a different order. Neither grants credit.
- Before assignment and again after close before verification or signature, review the source tags and statuses in both windows. Check unfamiliar aliases, including labels containing a possible marker that still qualify as ordinary words. The vocabulary is bounded. Leave the measure unassigned or unsigned if the population cannot be confirmed. Never copy the labels into a statement.

The current article signal covers a direct handoff from that article with a prior linked session and a matching service case. A prior home session cannot prove search acquisition. A click from a service page cannot identify an earlier article. Do not assign an end-to-end search or article-to-service journey to either measure without independent evidence of those steps.

## Independent instruments

The server reads portal use, registrations, first purchases, delay evidence and server timings directly where their prerequisites hold. The other nine monthly measures and the annual assessment depend on independent observations. This application has a publication interface and isolated tests for those windows. It currently has no production caller publishing them. Delay investigations may also require a separate finding. Check for a current complete window for the agreed cohort before treating any feed as connected.

For staff time an independent instrument must time comparable completed tasks in both periods and measure extra work and overlap. Apply the earlier time per task to the current volume and subtract actual work, overhead and overlap. Attendance, conversation counts and server latency cannot establish any of those savings. Leave the result unavailable until that evidence arrives.

Trusted server adapters can publish complete versioned windows with `impact_observations.publish`. The only web route that writes to that table is the measuring system's scoped-key feed below; no user session does. Each publication needs a unique increasing watermark, an independent expected census size and records with a stable opaque `code`, an offset-aware `at` and exactly the typed `data` fields in `_FIELDS`. Supply observations of individual units, including failures, with no identity, free text, score or payout. A correction republishes the whole observation window. Windows contain at most 5,000 units. The server normalizes timestamps and stores at most two MiB per window. Partial delivery withholds credit. Do not invent historical observations.

These feeds cover comparable task timings net of extra work and overlap, controlled visits, checked duplicates, incorrect overwrites, recurrences, answered contact cases, production checks, approved reports and adopted initiatives. The separate innovation assessment requires one closed year ending at the exclusive `annual_end` and includes actual delivery and upkeep costs. Sources without an independent producer stay unlinked. The isolated database tests exercise each contract.

### Measuring scripts: the feed

`POST /api/hr/impact/feed/publish` lets our own measuring scripts publish complete windows for `workflows`, `contacts` and `replies`. It is off (503) until the private `HR_IMPACT_FEED_KEY` is set, takes that one key in `X-Impact-Feed-Key` (constant-time comparison) and opens nothing else. Rotate or remove the key to close it. It builds the configured pair as the measuring system, never as a user, the owner or the member, and checks both live accounts like the page does; a view-only pilot has no feed. The body is `month`, `metric`, `watermark`, `expected`, `events` (each an opaque `code` of 10 to 32 letters and digits, an offset-aware `at` and the boolean fields of the metric) and `dry_run`. `dry_run` defaults to true: the window is validated and nothing is stored. Only metrics with an assigned cohort in that month are accepted, with no name, number or free text.

The same window posted twice is stored once (`unchanged`). A changed result needs a later watermark, as in `impact_observations.publish`; an equal or earlier one, or a signed month, answers 409. The series depends on the month's agreed targets and cohorts, so publish only after both are final. The feed never writes `hr_impact_proofs`. Logs carry counts only.

## Exceptions without an automatic source

1. Agree the question, eligible population, comparison, dates, attribution, exclusions, observation period and source query in a private record. Freeze a reproducible snapshot including failures and reversals. Confirm authorisation before claiming an operational change.
2. Issue a unique source reference per measurement and stable codes for all underlying benefits. Use opaque random references of 10–32 ASCII letters or digits, case insensitive. Keep the private register outside the app. Never use a name, account number, client identifier, URL, credential or raw document.
3. Only for a missing source outside the assigned measures, the member may supply counts and codes. A correction supersedes a pending submission and retains its history. After the period closes the owner independently reruns the source and re-enters the measurements and benefit codes without seeing the proposed figures. A mismatch cannot be verified. Reject with a reason if the source, attribution or coverage is uncertain.
4. A member can contest a rejection or verification before signature. A contested amount leaves the estimate until reviewed. Only the owner can sign after all submissions have a decision. Signing locks the month, including the separate award review. An absent result remains unknown even when signed.

Source and benefit fingerprints reserve the same result across months, categories and awards, including after rejection, correction or dispute. The cohort always reserves its own code. Only a ready measurement can reserve additional event references in a review snapshot. A collision or missing coverage conveys no ownership. A later duplicate cannot block the original claimant. A partial publication or a window containing misplaced events cannot claim other periods. A failed source blocks new manual claims and verifications until overlap can be checked. The owner must check for relabelled or partly overlapping benefits against the register. Matching inputs show reproducibility. The reviewer must still establish provenance.

### Correcting the month of a manual exception

An owner can choose **Allow month correction** after rejecting a manual submission as **Outside this period**. The confirmation adds an owner entry to that rejection. The original reservation stays in place. A rejection by itself grants no permission. A signed statement or any previous verification of the codes prevents transfer.

Before either month is signed, the member submits the same source and complete benefit codes for the same measure in another eligible month with no prior submission for that measure. The receiving month must allow manual evidence. Its plan, target, overlap checks and independent verification still apply. Replacing or disputing the returned entry cancels an unused permission. Signing closes it permanently.

The shared transaction lock protects the transfer. The receiving submission cites the original month and owner authorization revision. Both histories show the correction. Only that new pending submission moves the reservation. It cannot approve an amount. Never relabel an effect, split its codes, overwrite an existing review or reopen a signed outcome.

Every further correction needs a new owner decision. Follow the linked authorizations in sequence even if the clock moves backwards. A signature on any earlier statement containing these codes or a new assignment reserving a code blocks any further transfer. An already accepted submission can still receive its independent review.

## Measurement

See `impact_rules.py` for exact calculations. The server uses unrounded fractions for thresholds and applies only the highest eligible step. An empty cohort cannot prove zero errors. Check the complete attribution chain for new customers. Compare like populations and exclude tests, existing customers, duplicate or unsolicited records and reversals. Confirm actual use and costs for any financial benefit.

The owner can compare aggregate handoffs, matches, invoices, portal writers and settlements over equal completed Bali days. The handoff comparison excludes the last day in both samples when a full follow-up day is missing. Missing data stays unavailable. These counts provide context only. No person receives automatic credit from team activity, releases or traffic.

Fixed baseline. For every measure with an agreed target (usage, contacts, completion, replies, invitations, passports) the baseline of the agreement is a fixed number that its confirmation binds, and the result is compared with the agreed goal only. The live recount of the earlier period reads rows that still change (a case is cancelled, a row is corrected), so it is information: when it no longer rounds to the agreed baseline the reading carries a note with both figures, and it never raises an error, changes an amount or blocks a verification or a signature. The minimum sample of the earlier period is not checked again once the target is agreed. A reading verified before the recount moved is shown again with its new token and verified again, without an error. Measures without an agreed target keep their own checks. `VERSION` and every confirmation digest are unchanged.
