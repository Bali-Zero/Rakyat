# Monthly impact pilot

The private HR page estimates individual impact. No payment, entitlement, pay run, HR export, notification or ledger entry is created. Keep the pilot off until a pair and measurement protocol have been confirmed.

## Enablement

Apply migration 479 after checking the production schema. Set KITA_IMPACT_PAIR server-side to exactly two different immutable team IDs separated by a comma, owner first. Set KITA_IMPACT_UNIT_IDR to a positive whole number of at most seven digits, kept fixed for the pilot. Identity, amounts and exports stay out of the repository. Omitting either setting disables the feature. Changing the unit causes prior statements to fail closed. Preserve the rule and conversion version for historical statements before any change.

Verify in staging with the two human sessions, an unrelated administrator, an inactive login and an assistant. Only the two active identities may see the link and load the data. Verify direct reads and writes, no caching, and the absence of body logging and session replay. Check desktop and mobile in both themes. To stop the pilot unset the pair and retain the history.

## Measurement

Before launch register the deployed PR, attributable owner, release date, primary outcome, matching control, eligibility, observation horizon, expected volumes, exclusion rules and fixed source query in the private work record. Only use a change released at a month boundary with comparable uninterrupted exposure and no competing changes. Review pre-trends, missing events, refunds, workload mix and attribution before accepting. Skip partial rollouts, unmatched cohorts or ambiguous ownership. An adjusted lift estimates a difference. It cannot establish causality on its own.

Export one CSV with header `day,metric,pr,group,event_hash,value`. Use civil dates in Asia/Makassar, one metric key, one release number and either exposed or control. Derive each unique event hash in the trusted source with a consistent keyed SHA-256 pseudonym of its immutable event ID. Never export identifying fields, keys or source IDs. Include all eligible observations, including failures, for the previous and selected calendar months. Never truncate an oversized sample to fit. The limit is 12,000 observations. Freeze the source snapshot after each observation window matures. The owner reruns the query independently. A matching SHA-256 checks row equality after sorting. It cannot establish provenance. The database stores only summaries, file-level hashes and decision metadata. Identical cohorts and PRs cannot be reused while active. Check partial overlap and related work manually.

Each of four samples needs at least 30 eligible observations. For duplicates the starting exposed sample needs at least ten duplicates. These are eligibility floors, not significance tests. Compare means or success rates in the desired direction. Subtract positive control improvement and never add a control decline. Apply the result to current exposed volume for hours, first payments, qualified leads and incremental net contribution. Express duplicate reduction relative to starting exposed rate and portal and latency changes in percentage points. Use exact fractions and the highest achieved tier for each metric. Only owner-verified results count toward the simulated monthly total.

The three business counts are separate context. A logged paid case may not be a first payment. Compare whole closed months or equal completed days for an open month. Missing sources stay unavailable. Never award the team delta to one person.
