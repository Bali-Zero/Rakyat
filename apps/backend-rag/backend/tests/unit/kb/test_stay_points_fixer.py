"""The stay-row payload fixer and the footer-safe stay block replacement (no network).

1. ``replace_stay_block`` keeps a ``---`` footer on every pass (be-visa-h4).
2. ``scripts/fix_visa_oracle_stay_points.py`` against a FAKE Qdrant (httpx MockTransport).
"""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import shlex
import stat
import sys
from pathlib import Path

import httpx
import pytest


def _repo_root() -> Path:
    p = Path(__file__).resolve()
    while p != p.parent:
        if (p / "apps").is_dir() and (p / "scripts").is_dir():
            return p
        p = p.parent
    raise AssertionError("repo root not found")


ROOT = _repo_root()
ENRICH_PATH = ROOT / "scripts/enrich_visa_oracle_stay_rules.py"
FIXER_PATH = ROOT / "scripts/fix_visa_oracle_stay_points.py"


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def src():
    return _load(ENRICH_PATH, "_enrich_under_test_stay_points")


def test_a_second_pass_keeps_the_footer_and_changes_nothing(src):
    text = "# C1 Visa\n\nDescription line.\n\n---\nSource: imigrasi.go.id\nContact: kanim\n"
    rule = src.RULES["C22"]
    one = src.build_full_enriched_text(text, rule)
    two = src.build_full_enriched_text(one, rule)
    assert "Source: imigrasi.go.id\nContact: kanim" in one
    assert "Source: imigrasi.go.id\nContact: kanim" in two
    assert two == one


# ---- the payload-only fixer against a fake Qdrant ----------------------------------

CODES = (
    "E31A",
    "E31B",
    "E31C",
    "E31D",
    "E31E",
    "E31F",
    "E31G",
    "E31H",
    "E31J",
    "E32A",
    "E32B",
    "E32C",
    "E33",
    "E33A",
    "E33B",
    "E33C",
    "E33E",
    "E33F",
    "E33G",
    "E29",
    "E30A",
    "E30B",
    "E35",
    "E32D",
    "D12",
    "C22",
)
POINTS = len(CODES) + 1  # the stay points and the KITAP-conversion concept note
CONCEPT_CODE = "NB2-KITAP-CONVERSION"
CONCEPT_ID = "b50440ec-a48a-54b5-95b4-2ffe9695dbf5"
# The concept text PROD served before the cure (read back from the live point, 2026-12-16; byte-identical
# to the note of Rakyat main at 5f6650e01..95a722fac^). The fixer accepts it by its sha256 only.
OLD_CONCEPT_TEXT = """[CONTEXT: Indonesia Immigration 2024-2026 — Concept: KITAS to KITAP Alih Status]

# KITAS → KITAP Conversion (Permanent Residence)

## Who is eligible (Permenkumham 11/2024 Pasal 173)
- Workers (E23)
- Religious figures (rohaniwan)
- Investors (E28 series): KITAP eligibility is NOT stated on the official visa pages; confirm before advising
- Family reunification (E31 series, all variants)
- Repatriation / ex-WNI (E32 series)
- Second Home / Special Skills / World Figure / Retirees age 60+ (E33, E33A, E33B, E33C, E33E)
- Standard Retirees (E33F)

## Who is NOT eligible
- E29 Research — research does not qualify for permanent residence
- E30A/E30B Students — education does not qualify
- E33G Remote Worker — max 2-year cumulative cap prevents reaching 3-year requirement
- E35 Working Holiday — not a permanent residence category

## Standard requirement
3 consecutive years on the same KITAS. Application submitted max 30 days before KITAS expiry (Pasal 174(2)).

## Special exceptions
- **E31A spouse of WNI**: 3 years KITAS PLUS marriage must be ≥2 years officially registered (Pasal 179(3))
- **Ex-WNI direct KITAP without KITAS**: only if citizenship was lost WHILE physically in Indonesia (Pasal 120(2)+(4))

## Document checklist (Pasal 176)
- Valid KITAS (current, not expired)
- Passport — NO 6-month minimum residual required (exception for alih status)
- Pernyataan Integrasi (integration declaration, mandatory)
- Sponsor declaration (Jaminan Keimigrasian) if applicable
- Marriage certificate for E31A spouse cases
- NO biaya hidup (living funds) proof required (exception)

## SKK / SKLD / SKTT at Bali
These police/anagraphic documents (Surat Keterangan Kepolisian, Surat Lapor Diri, Surat Keterangan Tempat Tinggal) are NOT listed in Permen 11/2024 or Permen 29/2021 as central-law requirements. Where requested at Bali Kanim, they are LOCAL PRACTICE ("surat pengantar") and not derived from national immigration regulation.

## Processing timeline (~14 working days)
1. Kanim receives: 3 working days
2. Kanwil regional review: 3 working days
3. Dirjen Imigrasi approval: 5 working days
4. Kanim issues e-KITAP: 3 working days

## PNBP fees (PP 45/2024)
- KITAP 5 years: Rp 7,000,000
- KITAP 10 years: Rp 12,000,000
- KITAP unlimited (tidak terbatas): Rp 15,000,000

## Language and integration test
- Bahasa Indonesia at B1 level + Pancasila/UUD 1945 knowledge REQUIRED
- NB-2 has no documented age-based exemption (e.g., no special rule for age 60+/65+)

## KITAP duration and maintenance
- First KITAP: 5 years validity
- Subsequent renewals: unlimited (tidak terbatas)
- Lapor Diri obligation: every 5 years (FREE, Permen 29/2021 Pasal 144(1))

## KITAP revocation (Pasal 141)
- Crime against state or security
- Violation of Pernyataan Integrasi
- Hiring illegal foreign workers
- False data in application
- Divorce from WNI spouse — UNLESS marriage is already ≥10 years old (then KITAP protected)
- Absence from Indonesia >12 months continuously (automatic expiry)

## Path to citizenship
After 5 consecutive years on KITAP (or 10 years total legal residence including KITAS). Requirements:
- Bahasa Indonesia + Pancasila + UUD 1945 knowledge test
- Must renounce original citizenship (Indonesia does NOT allow dual citizenship for adults)"""
SECRET = "sk-test-qdrant-key-DO-NOT-PRINT"  # pragma: allowlist secret
URL = "https://qdrant.invalid:6333"
FOOTER = "\n---\nSource: imigrasi.go.id\nContact: kanim\n"


@pytest.fixture(scope="module")
def fx():
    return _load(FIXER_PATH, "_stay_fixer_under_test")


def _old_point(code, n):
    old_max = 730 if code == "E33G" else 365 if code == "D12" else 1825
    return {
        "id": f"00000000-0000-0000-0000-{n:012d}",
        "vector": {"dense": [0.1 * n]},
        "payload": {
            "text": f"# {code}\n\nIntro line.\n\n## Stay Permit & Extensions (Izin Tinggal Kunjungan)\n\n- **Initial stay**: old claim\n{FOOTER}",
            "metadata": {
                "code": code,
                "stay_max_total_days": old_max,
                "stay_extension_days": 0,
                "kitap_eligible": True,
                "unrelated": "kept",
            },
        },
    }


def _new_concept(src) -> str:
    return next(
        d["text"] for d in src.CONCEPT_DOCS if d["concept_id"] == "nb2-kitap-conversion"
    ).strip()


def _concept_point(text: str, pid: str = CONCEPT_ID) -> dict:
    return {
        "id": pid,
        "vector": {"dense": [0.5]},
        "payload": {"text": text, "metadata": {"code": CONCEPT_CODE, "keep": "me"}},
    }


class FakeQdrant:
    def __init__(self, extra=(), skip=(), concept_text="old"):
        self.points = [_old_point(c, i + 1) for i, c in enumerate(CODES) if c not in skip]
        if concept_text == "old":
            concept_text = OLD_CONCEPT_TEXT
        if concept_text is not None:  # None: the concept point is absent
            self.points.append(_concept_point(concept_text))
        self.points += list(extra)
        self.log: list[tuple[str, str, dict]] = []
        self.scrolls_before_failure: int | None = None  # after this many scrolls, scroll returns 2 points
        self._scrolls = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        path = request.url.path
        self.log.append((request.method, path, body))
        assert request.headers["api-key"] == SECRET
        assert request.url.host == "qdrant.invalid"
        if path == "/collections/visa_oracle/points/scroll":
            self._scrolls += 1
            code = body["filter"]["must"][0]["match"]["value"]
            hits = [p for p in self.points if p["payload"]["metadata"].get("code") == code]
            if self.scrolls_before_failure is not None and self._scrolls > self.scrolls_before_failure:
                hits = hits + hits  # a duplicate appears: the verify must refuse
            res = []
            for p in hits:
                item = {"id": p["id"], "payload": json.loads(json.dumps(p["payload"]))}
                if body.get("with_vector"):
                    item["vector"] = p["vector"]
                res.append(item)
            return httpx.Response(200, json={"result": {"points": res}})
        if path == "/collections/visa_oracle/points/payload":
            for pid in body["points"]:
                p = next(q for q in self.points if q["id"] == pid)
                if request.method == "PUT":
                    p["payload"] = json.loads(json.dumps(body["payload"]))
                else:
                    p["payload"].update(json.loads(json.dumps(body["payload"])))
            return httpx.Response(200, json={"result": {"status": "completed"}})
        if path == "/collections/visa_oracle/points":
            res = [
                {"id": p["id"], "payload": p["payload"]}
                for p in self.points
                if p["id"] in body["ids"]
            ]
            return httpx.Response(200, json={"result": res})
        raise AssertionError(f"unexpected request {request.method} {request.url}")

    def writes(self):
        return [(m, p, b) for m, p, b in self.log if p.endswith("/payload")]


def _run(fx, fake, argv, capsys):
    def factory(u, k):
        return httpx.Client(base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(fake.handler))

    code = fx.main(argv, client_factory=factory, env={"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET})
    out = capsys.readouterr()
    return code, out.out, out.err


def _found(fake):
    return {p["payload"]["metadata"]["code"]: {"id": p["id"], "payload": p["payload"]} for p in fake.points}


def test_the_plan_lifts_the_old_caps_and_keeps_the_footer(fx, src):
    changes = fx.plan_changes(src, _found(FakeQdrant()))
    by = {c.label: c.payload for c in changes}
    assert set(by) == {*CODES, "concept"}
    e33 = by["E33"]["metadata"]
    assert e33["stay_max_total_days"] == 3650 and "stay_extension_days" not in e33
    assert e33["unrelated"] == "kept"
    e33e = by["E33E"]["metadata"]
    assert e33e["stay_initial_days"] == 1825
    assert e33e["stay_max_total_days"] == 3650
    assert e33e["visa_validity"] == "90 days from issuance"
    assert "stay_extension_days" not in e33e
    e32d = by["E32D"]["metadata"]
    assert e32d["stay_initial_days"] == 365
    assert e32d["visa_validity"] == "90 days from issuance"
    assert "stay_extension_days" not in e32d
    assert e32d["stay_max_total_days"] == 2190  # Permenkumham 22/2023 Pasal 113(1)
    e33f = by["E33F"]["metadata"]
    assert e33f["stay_max_total_days"] == 2190 and e33f["stay_initial_days"] == 365
    assert "stay_extension_days" not in e33f and "stay_max_extensions" not in e33f
    for code in ("E29", "E30A", "E30B", "E35"):
        assert "kitap_eligible" not in by[code]["metadata"], (
            code
        )  # the stale True of the point is dropped
    assert (
        by["E33G"]["metadata"]["kitap_eligible"] is False
    )  # E33G.json itap_eligibility_as_stated_boolean
    assert (
        by["E33F"]["metadata"]["kitap_eligible"] is True
    )  # E33F.json itap_eligibility_as_stated_boolean
    e33g = by["E33G"]["metadata"]
    assert e33g["stay_max_total_days"] == 2190
    assert "stay_max_extensions" not in e33g
    assert by["D12"]["metadata"]["stay_max_total_days"] == 360
    for label, payload in by.items():
        if label == "concept":
            continue
        assert "old claim" not in payload["text"]
        assert payload["text"].endswith(FOOTER)
    assert set(by["concept"]) == {"text"}  # the concept: text only, no metadata, no vector


def test_e33g_old_cap_block_plans_one_replacement_without_the_old_cap(fx, src):
    fake = FakeQdrant()
    for point in fake.points:
        code = point["payload"]["metadata"]["code"]
        if code == CONCEPT_CODE:
            point["payload"]["text"] = _new_concept(src)
        elif code != "E33G":
            rule = src.RULES[code]
            point["payload"]["text"] = src.replace_stay_block(point["payload"]["text"], rule)
            point["payload"]["metadata"] = src.build_metadata(point["payload"]["metadata"], rule)

    changes = fx.plan_changes(src, _found(fake))

    assert len(changes) == 1
    assert changes[0].label == "E33G"
    assert "Max total stay (cumulative)**: 730 days" not in changes[0].payload["text"]


def test_a_second_plan_on_the_planned_payloads_is_empty(fx, src):
    fake = FakeQdrant()
    for c in fx.plan_changes(src, _found(fake)):
        target = next(p for p in fake.points if p["id"] == c.point_id)
        target["payload"] = {
            **target["payload"],
            **c.payload,
        }  # set_payload merges the keys it carries
    assert fx.plan_changes(src, _found(fake)) == []


@pytest.mark.parametrize("which", ["missing", "duplicate"])
def test_zero_or_two_points_for_a_code_refuse(fx, capsys, which):
    fake = FakeQdrant(skip=("D12",)) if which == "missing" else FakeQdrant(extra=[_old_point("D12", 99)])
    code, out, err = _run(fx, fake, [], capsys)
    assert code == 3 and "REFUSED: code D12" in err and "Traceback" not in err
    assert fake.writes() == []


def test_a_payload_whose_code_differs_refuses(fx, src):
    found = _found(FakeQdrant())
    found["C22"] = copy.deepcopy(found["D12"])
    with pytest.raises(fx.RefusedError, match="metadata.code is 'D12', expected 'C22'"):
        fx.plan_changes(src, found)


def test_dry_run_writes_nothing_and_apply_without_backup_refuses(fx, capsys):
    fake = FakeQdrant()
    code, out, _ = _run(fx, fake, [], capsys)
    assert code == 0 and f"{POINTS} change(s) planned (dry-run)" in out and fake.writes() == []
    code, _, err = _run(fx, fake, ["--apply"], capsys)
    assert code == 2 and "requires --backup" in err and len(fake.log) == POINTS  # no new request


def test_apply_writes_payload_only_with_a_0600_backup_then_verifies_and_is_idempotent(fx, capsys, tmp_path):
    fake = FakeQdrant()
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)
    assert code == 0 and "verified: re-read shows 0 pending changes" in out
    assert SECRET not in out + err
    assert stat.S_IMODE(bk.stat().st_mode) == 0o600
    saved = json.loads(bk.read_text())["points"]
    assert len(saved) == POINTS and all("vector" in p for p in saved)
    writes = fake.writes()
    assert len(writes) == POINTS and all(
        m == "POST" and set(b) == {"payload", "points"} for m, _, b in writes
    )
    assert all("vector" not in b["payload"] for _, _, b in writes)
    code, out, _ = _run(fx, fake, [], capsys)
    assert code == 0 and "0 change(s) planned" in out


def test_an_existing_backup_is_never_overwritten(fx, capsys, tmp_path):
    bk = tmp_path / "bk.json"
    bk.write_text("precious")
    with pytest.raises(FileExistsError):
        _run(fx, FakeQdrant(), ["--backup", str(bk), "--apply"], capsys)
    assert bk.read_text() == "precious"


def test_a_refusal_during_the_verify_prints_the_restore_command_and_exits_non_zero(fx, capsys, tmp_path):
    fake = FakeQdrant()
    fake.scrolls_before_failure = (
        POINTS  # the planning scrolls are fine, the verify sees a duplicate
    )
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)
    assert code == 4 and "Traceback" not in err
    undo = shlex.join([sys.executable, "scripts/fix_visa_oracle_stay_points.py", "--restore", str(bk), "--apply"])
    assert f"Restore with: {undo}\n" in err


def test_restore_puts_the_saved_payloads_back_exactly(fx, capsys, tmp_path):
    fake = FakeQdrant()
    before = {p["id"]: copy.deepcopy(p["payload"]) for p in fake.points}
    bk = tmp_path / "bk.json"
    assert _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)[0] == 0
    code, out, _ = _run(fx, fake, ["--restore", str(bk), "--apply"], capsys)
    assert code == 0 and {p["id"]: p["payload"] for p in fake.points} == before


def test_missing_credentials_refuse_without_a_request(fx, capsys):
    fake = FakeQdrant()
    assert fx.main([], client_factory=lambda u, k: pytest.fail("no client"), env={}) == 2
    assert fake.log == []
    err = capsys.readouterr().err
    assert "QDRANT_URL and QDRANT_API_KEY missing or not usable" in err
    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET + " x"}
    assert fx.main([], client_factory=lambda u, k: pytest.fail("no client"), env=env) == 2
    err = capsys.readouterr().err
    assert "REFUSED: QDRANT_API_KEY missing or not usable" in err and SECRET not in err


def test_the_dry_run_takes_its_two_keys_from_the_file_and_asks_for_no_other(
    fx, capsys, monkeypatch, tmp_path
):
    """Nobody loads a key by hand; the OpenAI key, which the enrichment script needs, is not even looked up."""
    canary = "other-" + "c" * 20
    path = tmp_path / ".env"
    path.write_text(f"OPENAI_API_KEY={canary}\nQDRANT_URL={URL}\nQDRANT_API_KEY='{SECRET}'\n")
    for name in ("QDRANT_URL", "QDRANT_API_KEY", "OPENAI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(fx._KEYS, "DEFAULT_ENV_PATH", path)
    asked, opened, real = [], [], open
    real_load = fx._KEYS.load_keys
    monkeypatch.setattr(
        fx._KEYS, "load_keys", lambda names, **k: (asked.extend(names), real_load(names, **k))[1]
    )
    monkeypatch.setattr(
        "builtins.open", lambda f, *a, **k: (opened.append(str(f)), real(f, *a, **k))[1]
    )
    fake, given = FakeQdrant(), []

    def factory(u, k):
        given.append((u, k))
        return httpx.Client(
            base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(fake.handler)
        )

    assert fx.main([], client_factory=factory) == 0
    out = "".join(capsys.readouterr())
    assert given == [(URL, SECRET)] and asked == ["QDRANT_URL", "QDRANT_API_KEY"]
    assert [p for p in opened if p.endswith(".env")] == [str(path)]
    assert "planned (dry-run)" in out and fake.writes() == []
    assert SECRET not in out and canary not in out


@pytest.mark.parametrize("where", ["read", "write", "verify", "restore"])
def test_an_error_that_quotes_the_key_is_printed_without_it(fx, capsys, tmp_path, where):
    fake, bk = FakeQdrant(), tmp_path / "bk.json"
    argv = ["--backup", str(bk), "--apply"]
    if where == "restore":
        assert _run(fx, FakeQdrant(), ["--backup", str(bk)], capsys)[0] == 0
        argv = ["--restore", str(bk), "--apply"]
    plain = fake.handler

    def handler(request):
        writing = request.url.path.endswith("/payload")
        if (
            where == "read"
            or (where in ("write", "restore") and writing)
            or (where == "verify" and fake.writes() and not writing)
        ):
            raise httpx.ConnectError(f"no answer to a request with {request.headers['api-key']}")
        return plain(request)

    fake.handler = handler
    code, out, err = _run(fx, fake, argv, capsys)
    assert code == {"read": 3, "write": 5, "verify": 4, "restore": 5}[where]
    assert "ConnectError: no answer to a request with <QDRANT_API_KEY>" in err
    assert SECRET not in out + err and "Traceback" not in err


@pytest.mark.parametrize(
    "code,cap",
    [
        ("E33", 1825),
        ("E33C", 1825),
        ("E33E", 1825),
        ("E33F", 1825),
        ("E33G", 730),
        ("E35", 365),
        ("E32D", 1825),
        ("D12", 365),
        ("C22", 365),
    ],
)
def test_an_old_cap_surviving_outside_the_stay_block_refuses(fx, src, code, cap):
    found = _found(FakeQdrant())
    found[code]["payload"]["text"] += f"\n- Max total stay (cumulative)**: {cap} days\n"
    with pytest.raises(fx.RefusedError, match=rf"{code}.*old cap.*survives"):
        fx.plan_changes(src, found)


def test_a_second_stay_heading_refuses(fx, src):
    found = _found(FakeQdrant())
    found["E33"]["payload"]["text"] += "\n## Stay Permit per Entry\n\n- another block\n"
    with pytest.raises(fx.RefusedError, match="E33.*more than one stay heading"):
        fx.plan_changes(src, found)


def test_the_normal_case_still_plans_every_change(fx, src):
    assert {c.label for c in fx.plan_changes(src, _found(FakeQdrant()))} == {*CODES, "concept"}


# ---- E33F, the KITAP line and the concept note: refusals, scope, idempotence ----------------


@pytest.mark.parametrize(
    ("code", "claim"),
    [
        ("E33F", "~USD 1,500/month"),
    ("E33F", "USD 1,500 per month"),
    ("E33F", "renewable up to 5 years"),
        ("E33F", "up to 5 years total"),
        ("E33G", "cannot lead to permanent residence"),
        ("E29", "cannot lead to permanent residence"),
        ("E30A", "cannot lead to permanent residence"),
        ("E30B", "cannot lead to permanent residence"),
        ("E35", "cannot lead to permanent residence"),
    ],
)
def test_an_old_claim_surviving_outside_the_stay_block_refuses(fx, src, code, claim):
    found = _found(FakeQdrant())
    found[code]["payload"]["text"] += f"\n- {claim}\n"
    with pytest.raises(fx.RefusedError, match=rf"{code}.*old claim.*survives"):
        fx.plan_changes(src, found)


def test_a_concept_with_one_foreign_line_is_refused_and_nothing_is_written(fx, capsys):
    fake = FakeQdrant(concept_text=OLD_CONCEPT_TEXT + "\n- a line nobody planned\n")
    code, out, err = _run(fx, fake, [], capsys)
    assert code == 3 and "unexpected drift" in err and "Traceback" not in err
    code, _, err = _run(fx, fake, ["--backup", "/nonexistent-dir/bk.json", "--apply"], capsys)
    assert code == 3 and fake.writes() == []


def test_a_concept_with_one_word_changed_is_refused(fx, src):
    drifted = OLD_CONCEPT_TEXT.replace(
        "research does not qualify", "research does qualify"
    )  # one word dropped
    assert drifted != OLD_CONCEPT_TEXT
    with pytest.raises(fx.RefusedError, match="unexpected drift"):
        fx.plan_changes(src, _found(FakeQdrant(concept_text=drifted)))


def test_the_live_old_text_is_the_pinned_text_and_plans_exactly_one_concept_change(fx, src):
    assert (
        hashlib.sha256(OLD_CONCEPT_TEXT.encode()).hexdigest() in fx.OLD_CONCEPT_SHA256
    )  # the fixer recognises the text PROD serves today, and nothing else
    changes = [
        c
        for c in fx.plan_changes(src, _found(FakeQdrant(concept_text=OLD_CONCEPT_TEXT)))
        if c.label == "concept"
    ]
    assert len(changes) == 1 and set(changes[0].payload) == {"text"}
    assert changes[0].payload["text"] == _new_concept(src)


def test_concept_only_writes_the_concept_point_and_leaves_e33g_alone(fx, capsys, tmp_path):
    fake = FakeQdrant()  # every point holds an old payload, E33G included
    before = {p["id"]: copy.deepcopy(p["payload"]) for p in fake.points}
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--concept-only", "--backup", str(bk), "--apply"], capsys)
    assert code == 0 and "1 change(s) planned" in out and "verified" in out
    writes = fake.writes()
    assert len(writes) == 1 and writes[0][2]["points"] == [CONCEPT_ID]
    after = {p["id"]: p["payload"] for p in fake.points}
    assert [pid for pid in before if after[pid] != before[pid]] == [CONCEPT_ID]
    assert len(json.loads(bk.read_text())["points"]) == 1  # the backup holds the concept point only
    code, out, _ = _run(fx, fake, ["--concept-only"], capsys)
    assert code == 0 and "0 change(s) planned" in out


def test_concept_only_with_restore_is_refused_and_writes_nothing(fx, capsys, tmp_path):
    fake = FakeQdrant()
    bk = tmp_path / "full.json"
    code, _, _ = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)  # a backup of every point
    assert code == 0
    done = len(fake.writes())
    code, _, err = _run(fx, fake, ["--concept-only", "--restore", str(bk), "--apply"], capsys)
    assert code == 2 and "--concept-only does not limit --restore" in err
    assert len(fake.writes()) == done


def test_a_missing_concept_point_refuses(fx, src, capsys):
    code, _, err = _run(fx, FakeQdrant(concept_text=None), [], capsys)
    assert code == 3 and "code NB2-KITAP-CONVERSION: 0 point(s)" in err


def test_a_concept_under_another_id_refuses(fx, src):
    found = _found(FakeQdrant())
    found[CONCEPT_CODE]["id"] = "00000000-0000-0000-0000-00000000dead"
    with pytest.raises(fx.RefusedError, match="deterministic uuid5"):
        fx.plan_changes(src, found)


def test_a_concept_whose_code_differs_refuses(fx, src):
    found = _found(FakeQdrant())
    found[CONCEPT_CODE]["payload"]["metadata"]["code"] = "NB2-ALIH-STATUS"
    with pytest.raises(fx.RefusedError, match="metadata.code is 'NB2-ALIH-STATUS'"):
        fx.plan_changes(src, found)


def test_a_concept_that_already_holds_the_new_text_plans_nothing(fx, src):
    found = _found(FakeQdrant(concept_text=_new_concept(src)))
    assert "concept" not in {c.label for c in fx.plan_changes(src, found)}


def test_an_old_e33f_point_plans_exactly_one_change_for_it(fx, src):
    changes = [c for c in fx.plan_changes(src, _found(FakeQdrant())) if c.label == "E33F"]
    assert len(changes) == 1
    assert "Max total stay (cumulative)**: 1825 days" not in changes[0].payload["text"]
    assert "2190 days (6 years)" in changes[0].payload["text"]


def test_apply_writes_the_concept_text_only_and_never_deletes_and_a_second_run_plans_nothing(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    code, out, err = _run(fx, fake, ["--backup", str(tmp_path / "bk.json"), "--apply"], capsys)
    assert code == 0 and "verified: re-read shows 0 pending changes" in out
    concept_writes = [b for _, _, b in fake.writes() if b["points"] == [CONCEPT_ID]]
    assert len(concept_writes) == 1 and set(concept_writes[0]["payload"]) == {"text"}
    assert all(m != "DELETE" and "delete" not in p for m, p, _ in fake.log)
    point = next(p for p in fake.points if p["id"] == CONCEPT_ID)
    assert point["vector"] == {"dense": [0.5]} and point["payload"]["metadata"]["keep"] == "me"
    code, out, _ = _run(fx, fake, [], capsys)
    assert code == 0 and "0 change(s) planned" in out


def test_a_plan_without_the_concept_point_refuses(fx, src):
    found = _found(FakeQdrant())
    del found[CONCEPT_CODE]
    with pytest.raises(fx.RefusedError, match="concept point NB2-KITAP-CONVERSION not found"):
        fx.plan_changes(src, found)


# ---- the whole list of clauses the enrich script dropped, outside the stay block ------------

OLD_CLAUSES = (
    ("E31A", "eligible after 3 consecutive years on this KITAS"),
    ("E31A", "KITAP requires 3y KITAS + marriage min 2 years registered"),
    ("E31B", "eligible after 3 consecutive years on this KITAS"),
    ("E31C", "eligible after 3 consecutive years on this KITAS"),
    ("E31D", "eligible after 3 consecutive years on this KITAS"),
    ("E31E", "eligible after 3 consecutive years on this KITAS"),
    ("E31F", "eligible after 3 consecutive years on this KITAS"),
    ("E31G", "eligible after 3 consecutive years on this KITAS"),
    ("E31H", "eligible after 3 consecutive years on this KITAS"),
    ("E31J", "eligible after 3 consecutive years on this KITAS"),
    ("E32A", "eligible after 3 consecutive years on this KITAS"),
    ("E32B", "eligible after 3 consecutive years on this KITAS"),
    ("E32C", "eligible after 3 consecutive years on this KITAS"),
    ("E32D", "eligible after 3 consecutive years on this KITAS"),
    ("E33G", "no direct conversion: this activity is not in the list of Permenkumham 22/2023 Pasal 173"),
    ("E33G", "Pasal 173 as amended by Permenkumham 11/2024 (no direct ITAP)"),
    ("E33G", "No direct KITAP: remote worker is not listed in Pasal 173"),
    ("E31A", "NO penjamin required"),
    ("E31D", "limited by age 18"),
    ("E31D", "Expires at age 18"),
    ("E32A", "spouse KITAS"),
    ("E32A", "KITAS pasangan"),
    ("E32A", "dependent visa"),
    ("E32B", "paling sedikit US$2.500.000"),
    ("E32B", "at least US$ 2,500,000"),
    ("E33F", "1 year renewable up to 5 years cumulative"),
    ("E33F", "up to 5 years total"),
    ("E33F", "Permenkumham 11/2024 Pasal 33"),
    ("E33F", "Standard Retiree"),
    ("E33F", "Licensed Indonesian sponsor agency REQUIRED"),
    ("E33F", "Monthly income/pension proof"),
    ("E33F", "~USD 1,500/month"),
    ("E33F", "USD 1,500 per month"),
    ("E33F", "renewable up to 5 years"),
    ("E33F", "NO work allowed"),
    ("E29", "NOT eligible for KITAP conversion"),
    ("E29", "Pasal 173 does not include research"),
    ("E29", "this category cannot lead to permanent residence"),
    ("E29", "max 1 year per cycle"),
    ("E29", "renewable annually for project duration"),
    ("E30A", "NOT eligible for KITAP"),
    ("E30A", "this category cannot lead to permanent residence"),
    ("E30A", "1, 2, or 4 years based on program"),
    ("E30A", "until graduation"),
    ("E30B", "NOT eligible for KITAP"),
    ("E30B", "this category cannot lead to permanent residence"),
    ("E30B", "1, 2, or 4 years"),
    ("E30B", "until graduation"),
    ("E33G", "this category cannot lead to permanent residence"),
    ("E35", "NOT eligible for KITAP"),
    ("E35", "this category cannot lead to permanent residence"),
    ("E35", "0 (not renewable beyond 1 year)"),
    ("E35", "Age 18-30"),
    ("E35", "ages 18 to 30"),
    ("E35", "Visa validity (entry window): max 1 year"),
    ("E35", "bilateral Working Holiday agreement"),
    ("E35", "(e.g., Australia E35A)"),
)


def _forms(clause):
    wrapped = clause.replace(" ", "\n  ", 1) if " " in clause else clause
    return {
        "original": clause,
        "upper": clause.upper(),
        "wrapped": wrapped,
        "wrapped lower": wrapped.lower(),
    }


@pytest.mark.parametrize("form", ["original", "upper", "wrapped", "wrapped lower"])
@pytest.mark.parametrize(("code", "clause"), OLD_CLAUSES)
def test_every_dropped_clause_left_outside_the_block_is_refused(fx, src, code, clause, form):
    found = _found(FakeQdrant())
    found[code]["payload"]["text"] += f"\n- {_forms(clause)[form]}\n"
    with pytest.raises(fx.RefusedError, match=rf"{code}.*old claim.*survives"):
        fx.plan_changes(src, found)


def test_the_clause_list_and_the_fixer_list_are_the_same_list(fx):
    for code, patterns in fx.OLD_CLAIMS.items():
        for pattern in patterns:
            assert any(fx.surviving_claims(code, c) for c2, c in OLD_CLAUSES if c2 == code), (
                code,
                pattern,
            )
            assert any(
                __import__("re").search(pattern, c, __import__("re").I)
                for c2, c in OLD_CLAUSES
                if c2 == code
            ), (code, pattern)
    assert {c for c, _ in OLD_CLAUSES} == set(fx.OLD_CLAIMS)


@pytest.mark.parametrize(
    "legit", ["Pasal 33 ayat (2) huruf j", "Pasal 331", "Permenkumham 11/2024 Pasal 33 ayat (2)"]
)
def test_a_legitimate_pasal_33_text_outside_the_block_is_kept_not_refused(fx, src, legit):
    found = _found(FakeQdrant())
    found["E33F"]["payload"]["text"] += (
        f"\n- Permenkumham 11/2024 {legit}\n" if legit.startswith("Pasal") else f"\n- {legit}\n"
    )
    changes = fx.plan_changes(src, found)
    assert legit in next(c for c in changes if c.label == "E33F").payload["text"]


def test_no_row_of_the_source_holds_an_old_claim_in_its_own_new_text(fx, src):
    for code, rule in src.RULES.items():
        assert fx.surviving_claims(code, src.build_stay_section(rule)) == [], code


def test_a_cap_in_another_case_or_wrapped_is_refused_too(fx, src):
    found = _found(FakeQdrant())
    found["E33F"]["payload"]["text"] += "\n- MAX TOTAL STAY (CUMULATIVE)**:\n 1825 DAYS\n"
    with pytest.raises(fx.RefusedError, match=r"E33F.*old cap.*survives"):
        fx.plan_changes(src, found)


def test_a_claim_that_is_in_the_read_back_after_the_write_fails_the_verify(fx, capsys, tmp_path):
    fake = FakeQdrant()
    real = fake.handler

    def handler(request):
        resp = real(request)
        e29 = next(p for p in fake.points if p["payload"]["metadata"]["code"] == "E29")
        if request.url.path.endswith("/payload") and json.loads(request.content)["points"] == [
            e29["id"]
        ]:
            e29["payload"]["text"] += (
                "\n- NOT eligible for KITAP\n"  # a stale copy comes back
            )
        return resp

    fake.handler = handler
    code, out, err = _run(fx, fake, ["--backup", str(tmp_path / "bk.json"), "--apply"], capsys)
    assert code == 4 and "verified" not in out and "0 pending" not in out
    assert (
        "VERIFY STOPPED" in err
        and "survives outside the stay block" in err
        and "Restore with:" in err
    )


def test_a_second_plan_with_an_old_claim_present_refuses_instead_of_saying_nothing_pending(fx, src):
    found = _found(FakeQdrant())
    for c in fx.plan_changes(src, found):
        target = found[c.label] if c.label in found else found[CONCEPT_CODE]
        target["payload"] = {**target["payload"], **c.payload}
    assert fx.plan_changes(src, found) == []
    found["E35"]["payload"]["text"] += "\n- NOT eligible for KITAP\n"
    with pytest.raises(fx.RefusedError, match="E35.*old claim"):
        fx.plan_changes(src, found)


# ---- the other refusals of the tool -----------------------------------------------------------


def test_a_point_without_text_or_with_a_bad_metadata_refuses(fx, src):
    found = _found(FakeQdrant())
    found["D12"]["payload"]["text"] = 5
    with pytest.raises(fx.RefusedError, match="payload.text is missing or not a string"):
        fx.plan_changes(src, found)
    found = _found(FakeQdrant())
    found["D12"]["payload"]["metadata"] = "x"
    with pytest.raises(fx.RefusedError, match="payload.metadata is missing or not an object"):
        fx.plan_changes(src, found)


def test_a_concept_missing_from_the_source_module_refuses(fx, src, monkeypatch):
    monkeypatch.setattr(
        src,
        "CONCEPT_DOCS",
        [d for d in src.CONCEPT_DOCS if d["concept_id"] != "nb2-kitap-conversion"],
    )
    with pytest.raises(fx.RefusedError, match="missing from the enrichment source"):
        fx.plan_changes(src, _found(FakeQdrant()))


def test_a_write_error_stops_at_the_first_write_and_prints_the_restore_command(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    real = fake.handler

    def handler(request):
        if request.method == "POST" and request.url.path.endswith("/payload"):
            return httpx.Response(500, json={"error": "boom"})
        return real(request)

    fake.handler = handler
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)
    assert code == 5 and "STOPPED at set_payload" in err and f"--restore {bk} --apply" in err


def test_a_restore_that_does_not_read_back_the_backup_exactly_fails(fx, capsys, tmp_path):
    fake = FakeQdrant()
    bk = tmp_path / "bk.json"
    assert _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)[0] == 0
    real = fake.handler

    def handler(request):
        resp = real(request)
        if request.method == "PUT":
            fake.points[0]["payload"]["text"] += "x"  # the write did not take
        return resp

    fake.handler = handler
    code, _, err = _run(fx, fake, ["--restore", str(bk), "--apply"], capsys)
    assert code == 4 and "RESTORE VERIFY FAILED" in err


BAD_BODIES = {
    "not json": lambda: httpx.Response(200, text="<html>busy</html>"),
    "no result": lambda: httpx.Response(200, json={"status": "ok"}),
    "no points": lambda: httpx.Response(200, json={"result": {}}),
    "a list": lambda: httpx.Response(200, json=[]),
    "empty": lambda: httpx.Response(200),
    "a status": lambda: httpx.Response(503),
}


@pytest.mark.parametrize("body", BAD_BODIES)
def test_an_answer_that_cannot_be_read_stops_with_a_message_and_exit_3(fx, capsys, body):
    fake = FakeQdrant()
    fake.handler = lambda _request: BAD_BODIES[body]()
    code, out, err = _run(fx, fake, [], capsys)
    assert code == 3 and err.startswith("READ STOPPED, nothing written: ") and "Traceback" not in err
    assert SECRET not in out + err and URL not in err


def test_a_client_that_cannot_be_made_is_one_line_that_does_not_quote_the_key(fx, capsys, tmp_path):
    def factory(url, key):
        raise ValueError(f"cannot use {url} with {key}")

    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    for argv, code, start in (([], 3, "READ STOPPED"), (["--restore", str(tmp_path / "b.json")], 5, "RESTORE STOPPED")):
        assert fx.main(argv, client_factory=factory, env=env) == code
        err = capsys.readouterr().err
        assert err.startswith(start) and err.count("\n") == 1
        assert "<QDRANT_API_KEY>" in err and SECRET not in err and URL not in err


def test_it_says_where_the_two_values_come_from_and_refuses_two_places(fx, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(fx._KEYS, "DEFAULT_ENV_PATH", tmp_path / ".env")
    (tmp_path / ".env").write_text(f"QDRANT_URL={URL}\nQDRANT_API_KEY={SECRET}\n")
    fake = FakeQdrant()

    def factory(u, k):
        assert (u, k) == (URL, SECRET)
        return httpx.Client(base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(fake.handler))

    for name in ("QDRANT_URL", "QDRANT_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert fx.main([], client_factory=factory) == 0
    assert capsys.readouterr().out.splitlines()[0] == "QDRANT_URL from the file, QDRANT_API_KEY from the file"
    monkeypatch.setenv("QDRANT_URL", "http://left-in-a-shell")
    assert fx.main([], client_factory=lambda u, k: pytest.fail("the key would leave")) == 2
    err = capsys.readouterr().err
    assert "QDRANT_URL from the environment, QDRANT_API_KEY from the file" in err
    assert SECRET not in err and "left-in-a-shell" not in err
    # the other direction: the key of a shell never goes to the address of the file
    monkeypatch.delenv("QDRANT_URL")
    monkeypatch.setenv("QDRANT_API_KEY", "left-in-a-shell")
    assert fx.main([], client_factory=lambda u, k: pytest.fail("the key would leave")) == 2
    err = capsys.readouterr().err
    assert "QDRANT_URL from the file, QDRANT_API_KEY from the environment" in err
    assert URL not in err and "left-in-a-shell" not in err


@pytest.mark.parametrize("held", (("QDRANT_URL",), ("QDRANT_API_KEY",), ("QDRANT_URL", "QDRANT_API_KEY")))
def test_a_file_named_by_hand_is_refused_when_the_shell_holds_a_key_too(fx, capsys, monkeypatch, tmp_path, held):
    # The environment would win in silence: a write to one service, and an undo from a clean shell to another.
    given = tmp_path / "given.env"
    given.write_text(f"QDRANT_URL={URL}\nQDRANT_API_KEY={SECRET}\n")
    for name in ("QDRANT_URL", "QDRANT_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name in held:
        monkeypatch.setenv(name, "left-in-a-shell")
    for more in ([], ["--restore", str(tmp_path / "bk.json"), "--apply"]):
        argv = ["--env-file", str(given), *more]
        assert fx.main(argv, client_factory=lambda u, k: pytest.fail("no client")) == 2
        out, err = capsys.readouterr()
        assert out == "" and err == (
            f"REFUSED: {' and '.join(held)} set in the environment too: unset them, or leave --env-file out\n"
        )


def test_an_empty_path_never_means_the_default_file(fx, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(fx._KEYS, "DEFAULT_ENV_PATH", tmp_path / "default.env")
    (tmp_path / "default.env").write_text(f"QDRANT_URL={URL}\nQDRANT_API_KEY={SECRET}\n")
    for name in ("QDRANT_URL", "QDRANT_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert fx.main(["--env-file", ""], client_factory=lambda u, k: pytest.fail("no client")) == 2
    assert capsys.readouterr().err == "REFUSED: --env-file needs a path\n"


def test_an_undo_with_an_empty_path_never_becomes_a_write(fx, capsys, monkeypatch, tmp_path):
    backup = tmp_path / "bk.json"
    argv = ["--restore", "", "--apply", "--backup", str(backup)]
    env = {"QDRANT_URL": URL, "QDRANT_API_KEY": SECRET}
    assert fx.main(argv, client_factory=lambda u, k: pytest.fail("no client"), env=env) == 2
    assert capsys.readouterr().err == "REFUSED: --restore needs a path\n"
    assert not backup.exists()


def test_the_keys_come_from_the_file_it_is_given_and_the_undo_command_names_it(fx, capsys, monkeypatch, tmp_path):
    monkeypatch.setattr(fx._KEYS, "DEFAULT_ENV_PATH", tmp_path / "default.env")
    (tmp_path / "default.env").write_text("QDRANT_URL=http://another\nQDRANT_API_KEY=another\n")
    (tmp_path / "a folder").mkdir()
    given = tmp_path / "a folder" / "given.env"
    given.write_text(f"QDRANT_URL={URL}\nQDRANT_API_KEY={SECRET}\n")
    for name in ("QDRANT_URL", "QDRANT_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    fake = FakeQdrant()
    real = fake.handler

    def handler(request):
        if request.url.path.endswith("/payload"):
            return httpx.Response(500)
        return real(request)

    def factory(u, k):
        assert (u, k) == (URL, SECRET)
        return httpx.Client(base_url=u, headers={"api-key": k}, transport=httpx.MockTransport(handler))

    argv = ["--env-file", str(given)]
    assert fx.main(argv, client_factory=factory) == 0
    bk = tmp_path / "a folder" / "bk.json"
    assert fx.main([*argv, "--backup", str(bk), "--apply"], client_factory=factory) == 5
    command = capsys.readouterr().err.split("Restore with: ")[1].strip()
    # pasted in a shell it is the same list of words, blanks in a path included
    assert shlex.split(command) == [
        sys.executable, "scripts/fix_visa_oracle_stay_points.py", "--restore", str(bk), "--apply", *argv
    ]
    gone = ["--env-file", str(tmp_path / "gone.env")]  # never back to the default file
    assert fx.main(gone, client_factory=lambda u, k: pytest.fail("no client")) == 2
    assert str(tmp_path / "gone.env") in capsys.readouterr().err


def test_a_restore_that_cannot_be_read_stops_with_a_message(fx, capsys, tmp_path):
    code, _, err = _run(
        fx, FakeQdrant(), ["--restore", str(tmp_path / "missing.json"), "--apply"], capsys
    )
    assert code == 5 and "RESTORE STOPPED" in err


def test_changes_still_pending_after_the_write_fail_the_verify_with_the_restore_command(
    fx, capsys, tmp_path
):
    fake = FakeQdrant()
    real = fake.handler

    def handler(request):
        if request.method == "POST" and request.url.path.endswith("/payload"):
            return httpx.Response(
                200, json={"result": {"status": "completed"}}
            )  # accepted, but not stored
        return real(request)

    fake.handler = handler
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)
    assert code == 4 and "verified" not in out
    assert (
        f"VERIFY FAILED: {POINTS} change(s) still pending after apply" in err
        and f"--restore {bk} --apply" in err
    )


# ---- the old block must be the one the script wrote ------------------------------------------


def _with_old_block_line(found, code, line):
    text = found[code]["payload"]["text"]
    found[code]["payload"]["text"] = text.replace(
        "- **Initial stay**: old claim", f"- **Initial stay**: old claim\n{line}"
    )


@pytest.mark.parametrize(
    "line", ["- operator note: call the client first", "### Sub part", "free text line"]
)
def test_a_line_in_the_old_stay_block_that_the_script_did_not_write_is_refused_and_printed(
    fx, src, line
):
    found = _found(FakeQdrant())
    _with_old_block_line(found, "E33F", line)
    with pytest.raises(
        fx.RefusedError, match=r"E33F.*old stay block holds a line the script did not write"
    ) as exc:
        fx.plan_changes(src, found)
    assert repr(line) in str(exc.value)


def test_label_lines_of_the_script_with_old_values_and_blank_lines_are_not_foreign(fx, src):
    found = _found(FakeQdrant())
    _with_old_block_line(
        found,
        "E33F",
        "\n   \n- **Max total stay (cumulative)**: 1825 days (5 years)\n**Legal basis**: x",
    )
    assert any(c.label == "E33F" for c in fx.plan_changes(src, found))


def test_a_foreign_line_outside_the_block_is_still_kept_not_refused(fx, src):
    found = _found(FakeQdrant())
    found["E33F"]["payload"]["text"] += "\nan operator line\n"
    assert (
        "an operator line"
        in next(c for c in fx.plan_changes(src, found) if c.label == "E33F").payload["text"]
    )


def test_the_dry_run_of_a_refused_block_writes_nothing(fx, capsys):
    fake = FakeQdrant()
    for p in fake.points:
        if p["payload"]["metadata"]["code"] == "E29":
            p["payload"]["text"] = p["payload"]["text"].replace(
                "- **Initial stay**: old claim",
                "- **Initial stay**: old claim\n- a line of the operator",
            )
    code, _, err = _run(fx, fake, [], capsys)
    assert code == 3 and "a line of the operator" in err and fake.writes() == []


@pytest.mark.parametrize(
    "claim", ["**NOT** eligible for KITAP", "_NOT_ eligible for KITAP", "NOT *eligible* for\nKITAP"]
)
def test_an_old_claim_reworded_by_markdown_emphasis_is_still_refused(fx, src, claim):
    found = _found(FakeQdrant())
    found["E35"]["payload"]["text"] += f"\n- {claim}\n"
    with pytest.raises(fx.RefusedError, match="E35.*old claim"):
        fx.plan_changes(src, found)


def test_a_restore_without_apply_writes_nothing(fx, capsys, tmp_path):
    fake = FakeQdrant()
    bk = tmp_path / "bk.json"
    assert _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)[0] == 0
    after_apply = {p["id"]: copy.deepcopy(p["payload"]) for p in fake.points}
    writes_before = len(fake.writes())
    code, out, _ = _run(fx, fake, ["--restore", str(bk)], capsys)
    assert code == 0 and "dry-run; add --apply" in out
    assert (
        len(fake.writes()) == writes_before
        and {p["id"]: p["payload"] for p in fake.points} == after_apply
    )


# ---- the heading line, and a point without a stay block ---------------------------------------


@pytest.mark.parametrize("suffix", [" - operator note", "!"])
def test_text_added_by_an_operator_on_the_heading_line_is_refused(fx, src, suffix):
    found = _found(FakeQdrant())
    heading = "## Stay Permit & Extensions (Izin Tinggal Kunjungan)"
    found["E33F"]["payload"]["text"] = found["E33F"]["payload"]["text"].replace(
        heading, heading + suffix
    )
    with pytest.raises(
        fx.RefusedError, match=r"E33F.*old stay block holds a line the script did not write"
    ):
        fx.plan_changes(src, found)


def test_text_before_the_heading_on_the_same_line_is_kept_not_refused(fx, src):
    found = _found(FakeQdrant())
    heading = "## Stay Permit & Extensions (Izin Tinggal Kunjungan)"
    found["E33F"]["payload"]["text"] = found["E33F"]["payload"]["text"].replace(
        heading, "NOTE " + heading
    )
    assert (
        "NOTE" in next(c for c in fx.plan_changes(src, found) if c.label == "E33F").payload["text"]
    )


@pytest.mark.parametrize(
    "tail", ["\n---\nSource: imigrasi.go.id\n", "\n## Base Legale\n\n- law\n", ""]
)
def test_a_point_without_a_stay_block_gets_one_inserted_once_and_keeps_the_rest(fx, src, tail):
    # replace_stay_block: no heading -> insert before "## Base Legale" or the "---" footer, else append.
    found = _found(FakeQdrant())
    body = "# E33F\n\nIntro line.\n"
    found["E33F"]["payload"]["text"] = body + tail
    change = next(c for c in fx.plan_changes(src, found) if c.label == "E33F")
    new = change.payload["text"]
    assert new.startswith(body.rstrip()) and "Intro line." in new
    assert new.count("## KITAS Duration, Renewal & KITAP Path") == 1
    assert tail.strip() == "" or new.rstrip().endswith(tail.strip())
    found["E33F"]["payload"]["text"] = new
    found["E33F"]["payload"]["metadata"] = change.payload["metadata"]
    assert all(c.label != "E33F" for c in fx.plan_changes(src, found))


# ---- finding 4 of the #2524 receipt: the tool names every clause it dropped, and refuses no true sentence ----


def test_no_current_card_triggers_an_old_claim_refusal(fx, src):
    for code, rule in src.RULES.items():
        text = src.replace_stay_block(_old_point(code, 1)["payload"]["text"], rule)
        assert fx.surviving_claims(code, text) == [], code
        assert fx.surviving_claims(code, rule.notes or "") == [], code


def _current_point(src, code, n):
    old = _old_point(code, n)
    rule = src.RULES[code]
    old["payload"]["text"] = src.replace_stay_block(old["payload"]["text"], rule)
    old["payload"]["metadata"] = src.build_metadata(old["payload"]["metadata"], rule)
    return old


SIX = ("E33F", "E33G", "E29", "E30A", "E30B", "E35")


def _store_with(src, changed):
    fake = FakeQdrant()
    fake.points = [
        _old_point(c, i + 1) if c in changed else _current_point(src, c, i + 1)
        for i, c in enumerate(CODES)
    ] + [_concept_point(OLD_CONCEPT_TEXT)]
    return fake


def _write(found, changes):
    for c in changes:
        target = found[c.label] if c.label in found else found[CONCEPT_CODE]
        target["payload"] = {**target["payload"], **c.payload}


def test_the_six_cards_and_the_concept_are_exactly_seven_changes_then_none(fx, src):
    found = _found(_store_with(src, SIX))
    changes = fx.plan_changes(src, found)
    assert sorted(c.label for c in changes) == sorted([*SIX, "concept"]) and len(changes) == 7
    _write(found, changes)
    assert fx.plan_changes(src, found) == []


def test_a_point_written_by_the_2524_version_is_upgraded_in_the_four_stamps_and_the_two_wordings(fx, src):
    fake = _store_with(src, ())
    fake.points[-1] = _concept_point(_new_concept(src))
    found = _found(fake)
    assert fx.plan_changes(src, found) == []
    for code in ("E29", "E30A", "E30B", "E35"):
        payload = found[code]["payload"]
        payload["metadata"]["stay_rules_validated"] = "NB-2 2026-04-17"
        if code in ("E30A", "E30B"):
            new = src.RULES[code].initial_stay_text
            word = new.replace(
                f" (official page {code})", f", as chosen at application (official sheet {code})"
            )
            assert new in payload["text"] and word != new
            payload["text"] = payload["text"].replace(new, word)
    changes = fx.plan_changes(src, found)
    assert sorted(c.label for c in changes) == ["E29", "E30A", "E30B", "E35"]
    _write(found, changes)
    assert fx.plan_changes(src, found) == []
    for code in ("E30A", "E30B"):
        assert "as chosen" not in found[code]["payload"]["text"]
        assert "official sheet" not in found[code]["payload"]["text"]


# ---- the family rows: the 3-year wait is dropped from the live payloads -------------------------

FAMILY_CODES = (
    "E31A",
    "E31B",
    "E31C",
    "E31D",
    "E31E",
    "E31F",
    "E31G",
    "E31H",
    "E31J",
    "E32A",
    "E32B",
    "E32C",
    "E32D",
)


def _old_family_point(code, n):
    point = _old_point(code, n)
    point["payload"]["metadata"]["kitap_years_required"] = 3
    return point


def _family_found(src):
    found = _found(FakeQdrant())
    for i, code in enumerate(FAMILY_CODES):
        found[code] = {
            "id": f"00000000-0000-0000-0000-{100 + i:012d}",
            "payload": _old_family_point(code, 100 + i)["payload"],
        }
    return found


def test_the_thirteen_family_cards_plan_the_new_kitap_line_and_drop_the_three_years(fx, src):
    changes = fx.plan_changes(src, _family_found(src))
    by = {c.label: c for c in changes}
    assert set(by) >= set(FAMILY_CODES)
    for code in FAMILY_CODES:
        change = by[code]
        line = next(x for x in change.payload["text"].splitlines() if "KITAP conversion" in x)
        assert "3 consecutive years" not in change.payload["text"], code
        assert "eligible after" not in line, code
        assert change.payload["metadata"]["kitap_eligible"] is True, code
        assert "kitap_years_required" not in change.payload["metadata"], code
        assert change.before["metadata"]["kitap_years_required"] == 3, code
    e31a = next(x for x in by["E31A"].payload["text"].splitlines() if "KITAP conversion" in x)
    assert "the marriage to the Indonesian must be at least 2 years old (Pasal 179(3))" in e31a
    for code in ("E31B", "E31E", "E31H", "E31J"):
        line = next(x for x in by[code].payload["text"].splitlines() if "KITAP conversion" in x)
        assert "Pasal 120(6)" in line, code
    for code in ("E31A", "E31C", "E31D", "E31F", "E31G", "E32A", "E32B", "E32C", "E32D"):
        line = next(x for x in by[code].payload["text"].splitlines() if "KITAP conversion" in x)
        assert "Pasal 120(6)" not in line, code


def test_a_second_plan_on_the_new_family_payloads_plans_nothing(fx, src):
    found = _family_found(src)
    for c in fx.plan_changes(src, found):
        target = found[c.label] if c.label in found else found[CONCEPT_CODE]
        target["payload"] = {**target["payload"], **c.payload}
    assert fx.plan_changes(src, found) == []


@pytest.mark.parametrize("code", FAMILY_CODES)
def test_an_old_three_year_wait_surviving_outside_the_block_refuses(fx, src, code):
    found = _family_found(src)
    found[code]["payload"]["text"] += "\n- eligible after 3 consecutive years on this KITAS\n"
    with pytest.raises(fx.RefusedError, match=rf"{code}.*old claim.*survives"):
        fx.plan_changes(src, found)


def test_the_spouse_names_leave_the_card_of_a_former_citizen_and_nothing_else_moves(fx, src):
    # The footer as the live point held it on 2026-12-15.
    found = _family_found(src)
    names = "Alternative names: spouse KITAS, KITAS pasangan, dependent visa"
    before = found["E32A"]["payload"]["text"]
    plain = next(c for c in fx.plan_changes(src, found) if c.label == "E32A").payload["text"]
    found["E32A"]["payload"]["text"] = before + f"\n\n{names}\n\n## Procedural Notes\n"
    new = next(c for c in fx.plan_changes(src, found) if c.label == "E32A").payload["text"]
    assert names not in new
    assert new == plain + "\n\n## Procedural Notes\n"


def test_the_company_of_two_and_a_half_million_leaves_the_card_of_the_descendants(fx, src):
    # https://www.imigrasi.go.id/id/detail-visa/e32b-visa-keturunan-ex-wni-5-atau-10-tahun, read 2026-12-16:
    # US$30,000 for 5 years, US$60,000 for 10 years, no company to found.
    found = _family_found(src)
    (line,) = fx.WRONG_LINES["E32B"]
    keep = "- Visa 10 tahun"
    found["E32B"]["payload"]["text"] = f"- Visa 5 tahun\n{line}\n{keep}\n" + found["E32B"]["payload"]["text"]
    new = next(c for c in fx.plan_changes(src, found) if c.label == "E32B").payload["text"]
    assert "2.500.000" not in new
    assert new.startswith(f"- Visa 5 tahun\n{keep}\n")


def test_the_names_of_other_cards_stay(fx):
    text = "x\n\nAlternative names: retirement visa 55+, visa lansia\n\n## Procedural Notes\n"
    assert fx.drop_wrong_lines("E33F", text) == text
    spouse = "Alternative names: spouse KITAS, KITAS pasangan, dependent visa"
    assert fx.drop_wrong_lines("E31A", spouse) == spouse


def test_the_alias_script_does_not_put_the_spouse_names_back():
    source = (ROOT / "apps/backend-rag/scripts/add_visa_aliases.py").read_text(encoding="utf-8")
    assert '"E32A"' not in source


def test_the_docstring_says_two_lines_outside_the_block_are_taken_off(fx):
    # F4: the text of the fixer said the rest was kept as it is; WRONG_LINES takes two whole lines off.
    doc = " ".join((fx.__doc__ or "").split())
    assert "Two whole lines OUTSIDE the block are taken off (``WRONG_LINES``)" in doc
    assert "on E32A the line of the spouse visa names" in doc
    assert "on E32B the line of the company of US$2,500,000" in doc
    assert sorted(fx.WRONG_LINES) == ["E32A", "E32B"]
