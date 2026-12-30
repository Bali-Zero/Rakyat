---
date: 2026-12-29
domain: visa
client_case: none — scheduled organ run, source-ledger attestation
sources:
  - research/visa/2026-12-29-organ-reattest-seq40/ (read ledger: receipts, judgements, saved visible text)
  - apps/backend-rag/backend/scripts/visa_engine/portal_read_receipt.py
  - apps/backend-rag/backend/scripts/visa_engine/portal_judge.py
  - apps/backend-rag/backend/scripts/visa_engine/fold_pack_generic.py
adversarial_review: claude-opus-5-6 (signing session)
---

# Organ re-attestation 2026-12-29 — candidate seq-40

The organ read the OFFICIAL_PORTAL pages of the signed seq-39 pack as reader `organ-gpt-6-1-sol-20261229`
(judge `codex`) and folded `rulepack-prod-040.source.json` from that ledger. The candidate was signed offline on 2026-12-29T18:57:45Z
(`rulepack-prod-040.signed.json`); it is active only after its activation. `verified_at` of the candidate is the earliest successful read in the ledger.

## Attested reads used as the fingerprint baseline

- none provable

## Baseline disagreements

- none

## Disposition and hand fold

The organ's own fold refused this ledger: six pages judged `changed`, none accepted. A session
wrote `disposition.json` and ran the same fold by hand, offline, on a copy of the ledger.

All 16 page texts equal the texts read for signed pack 38 on 2026-12-15, less one repeated title line each.

- payload digest `e27c3e93a1fa89951cf276970595ca8f383d40024c36180d3be036446d0f8052`, `created_at` 2026-12-29T02:51:29Z, chained to `1537d8d58cfcfbded1b351982be11cb624675a9ddf574b3bcae55c1c47491f21`
- rules and products are identical to pack 39; only identity fields and the 16 portal stamps differ
- first portal expiry: 2027-01-30T01:17:51Z

Attestation only: `570f2bc4`, `5e64ec6b`, `beac7609`. Accepted as no worse than pack 39, correction OPEN: `ca5a2ce8` (D1), `d3ad622e` (D2), `dcf08e19` (bridging, latent):

- BRIDGING, who may ask and for what: Not cured by this fold, latent. The origin filter should admit only a VoA stay, an ITAS or an ITAP, instead of excluding a list of visit codes that misses C12, D1, D2, D12 and no permit. Whether to add the purposes the page names (social, cultural, family visit, tourism, medical, preparing an ITAS) goes with the owner question already open on how the interview reaches BRIDGING.
- D1 and D2, guarantor countries: Not cured by this fold. The pack needs the official list behind the words 'daftar ini' (not saved in this ledger) and a rule or notice for its nationals: a sponsor is required for D1 and D2. A list of 11 countries exists in apps/mouth/src/lib/visa-oracle/nationalities.ts (GUARANTOR_REQUIRED_COUNTRIES) but nothing in the interview uses it, and it was not checked against the official list.

## Adversarial review

The signing session recomputed the payload digest and the chain, walked the full diff against pack 39
(6 header fields, 16 `verified_at`, 16 `verified_by`, nothing else), and compared each of the 16 saved page
texts line by line with the text read for signed pack 38 on 2026-12-15: the only difference in each is one
repeated title line that is absent now. The three open corrections stay open and are the work of the next pack.
