---
date: 2026-12-16
domain: visa
adversarial_review: pending
---

# Attestation for the candidate of rule pack 39 (unsigned)

Nothing here is signed or active. No page was read for this candidate: the sources, read dates and
freshness windows (32 days, the first stamp expires on 2027-01-16T17:19:57Z) are those of the
signed pack 38, and the saved pages it quotes are the ledger of
`research/visa/2026-12-16-portal-addresses-seq38/`.

## What changes

Parent: signed sequence 38, payload `ff91134455fd116cb920e354efaac8947ed08ce6ba8889b0c6dc3824cf385c79`, checked by digest through the trust store. `rulepack-prod-039.source.json` is built by `fold_pack_seq39.py`; `--check` reproduces it byte for byte. Sequence 39, version `2026.12.16`, `created_by` `visa-oracle.guinea-extensions`.

1. **Guinea.** `GN` joins the values of `hf.calling-visa-nationality`, now `AF GN IL KP LR NG SO`, the seven countries of decree M.HH-05.GR.01.06 Tahun 2023 (`decrees.json` of the seq-38 folder). The fold refuses any gap, extra, repeat or unsorted list. Effect: a Guinean, alone or with another passport, gets no path and the reason `CALLING_VISA_NATIONALITY_NOT_ASSESSED`, as a Nigerian does; before, a Guinean with a visa-on-arrival passport lost only B1. `hf.b1.voa-dual-nationality` and the VoA lists are untouched.
2. **Three extension policies.** C12, E30A and E30B go from UNKNOWN to VERIFIED, allowed, `maximum_extensions` 0, `days_per_extension` null: «the source says it can be extended and states neither how many times nor how long». The engine accepts this shape from this change on (`ExtensionPolicy`, `models.py`); one number without the other is still refused. Sources: the C12 page, «Anda dapat memperpanjang izin tinggal ini beberapa kali hingga maksimal 12 bulan»; the E30A and E30B pages, «Izin Tinggal ini dapat diperpanjang dan dapat dialihkan menjadi izin tinggal lainnya». The fold checks both the parent's values and that the saved page holds the sentence and is the text the parent pinned in `content_sha256`. Product version ids do not change (as D12 in sequence 36).
3. **C12 bound: a change of rule decided by the General of the campaign on 2026-12-16.** In `el.c12.single-entry-preinvestment` the bound of `intent.stay_days` goes from 180 to 360 days, on the strength of the page sentence above (extensions up to 12 months in all). The first stay of the product stays 60 to 180 days (`stay_policy` untouched); a visit of 181 to 360 days is the first stay of at most 180 days plus extensions, never one stay of 360. At 361 days and more C12 is still not offered. The fold changes exactly that one value and refuses any other (a fold that writes 365, or leaves 180, does not reproduce the pinned source).

## What the client reads

The tagline of the result page (en and id), driven by the policy shape and not by the code alone: C12 adds «It can be extended several times, up to 12 months in all.» after its initial-stays sentence (not next to the «without an extension» sentence of 61 to 180 days, which already answers the client and would overrun the 256 characters a text may hold); for a visit of 181 to 360 days it says «the first stay is at most 180 days. A longer visit needs extensions, up to 12 months in all.» in place of the initial-stays sentence; E30A and E30B say «This permit can be extended.». With pack 38 every text stays as it is. A product of another code in the same shape gets no sentence until a source is read for it. C12 has no duration options, so no price or length changes at any stay.

Outside the pack: `services/visa_check/match_tree.py` (legacy match) holds `GIN` in `CALLING_VISA_ISO3`, so a Guinean gets the answer of a Nigerian there too; `apps/mouth/src/lib/visa-oracle/nationalities.ts` holds Guinea in `CALLING_VISA_COUNTRIES` and no longer in `GUARANTOR_REQUIRED_COUNTRIES` (none of the other six is in both). **The site part must be live before pack 39 is activated**; until then the site is only more prudent than the engine.

## What does NOT change

D12 (180 days, once), the VoA lists, the sources, read dates and freshness, every other rule and product: `assert_only_expected_changes` compares parent and child field by field and refuses any other difference. The engine's decisions on the 100+ interview walks are identical on 38 and 39 (no walk names Guinea or asks for more than 180 days of C12).

## Limits

- The engine with the new `ExtensionPolicy` must be in production before pack 39 is activated: an older engine refuses the three products. Pack 38 loads on the new engine, so going back is possible.
- The extension is said, not counted: nothing in the answer tells how many times or how long each, only «up to 12 months in all» on C12.
- The mouth result page draws no extension line of its own for C12 or E30 (it needs both numbers); the client reads the tagline.

## Review and signature

Not reviewed or signed. Payload digest of the candidate (JCS): see the PR body and `--check`.
