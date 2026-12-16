---
date: 2026-12-16
domain: visa
adversarial_review: kimi
---

# Read attestation for the candidate of rule pack 38 (unsigned)

Reader: `session-sonnet-20261216`. Nothing here is signed or active.

## What was read

- The 16 moved `OFFICIAL_PORTAL` records, each on its **new** address, from 2026-12-15T17:19:57Z to 2026-12-15T17:20:08Z, one plain GET each, with the `portal_read_receipt.py` of this change: the reader of `main` after #2563, plus the new heading and body sentences of the change-of-status page (`main` still looks for the old heading there). All 16: HTTP 200, no redirect, key phrase found, body headings found, last sentence of the page at the end, no unreadable piece.
- The two ministerial decrees that replace the country lists: `decrees.json` (address, sha256 of the PDF, retrieval time, country list, how the list was read).

`verified_at` of every portal record is the earliest read of this ledger, 2026-12-15T17:19:57Z. The first of them expires on 2027-01-16T17:19:57Z.

## How it was judged

Four fresh sessions, none of which built the fold, each read four pages whole with the prompt of `portal_judge.build_prompt`. Their answers went through `portal_judge.judge_record`, which checks that each quoted sentence is in the saved text. The raw answers are in the judgement rows.

Result: 10 `none`, 5 `changed`, 1 `unsure`. The conductor read the six and wrote `disposition.json`:

- `5e64ec6b` (D12), `38242587` (E30A), `cb1b7182` (E30B), `beac7609` (C12): the page promises more about extensions than the pack does. The pack keeps its more careful reading. Telling clients more is an open question with the owner.
- `dcf08e19` (change of status): the rule the reader named removes an entry visit visa from the answers to a request for an onshore investor conversion. It does not say the conversion is forbidden.
- `570f2bc4` (E31B, `unsure`): the page contradicts itself on who the sponsor is. Resolved on the classification decree the pack cites for this product.

## The candidate

`rulepack-prod-038.source.json`, built by `fold_pack_seq38.py` from this ledger; `--check` reproduces it byte for byte.

- `rule_pack_id` `5915d2a5-9be1-53c7-a954-437a5a679eae`, version `2026.12.15`, `created_at` 2026-12-15T17:24:29Z
- JCS payload digest `ff91134455fd116cb920e354efaac8947ed08ce6ba8889b0c6dc3824cf385c79`
- chained to signed sequence 37: `previous_payload_sha256` `35929fa3a65522cb5320c8ea2db355ea613bac754825fde252b2a37b3dd7e6ea`

Open before signing: the calling visa decree names Guinea and the pack does not. If the owner wants it in, the digest above changes.

## Adversarial review

Both reviews are on head `88c6c280508b57e66ff6ffc8981929baaa08b26b` of PR #2571, third round of its gate (gear 2), and neither reviewer built the candidate:

- `kimi-code/k3.1-pro`, first instance, 2026-12-15T19:01:03Z: PASS. 96 truncated pages tried, 96 refused; four pages read again live, identical to the saved text.
- `claude-opus-5-5` at xhigh, final signer, 2026-12-15T19:12:36Z: PASS-WITH-CONDITIONS. Sign only the digest above, after a green `--check` at the same moment; any other content is a new file with a new gate; sign and activate before 2026-12-29T09:47:36Z.

## Signature

The question left open above was decided before signing: Guinea is not in this pack, it goes to the next one, so the digest did not change. `rulepack-prod-038.signed.json` carries `kid` `prod-2026-07-1`, `signed_at` 2026-12-15T20:48:48.182498Z and `payload_sha256` `ff91134455fd116cb920e354efaac8947ed08ce6ba8889b0c6dc3824cf385c79`; `--check` exited 0 immediately before.
