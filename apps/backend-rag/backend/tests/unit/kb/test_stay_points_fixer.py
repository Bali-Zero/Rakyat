"""The stay-row payload fixer and the footer-safe stay block replacement (no network).

1. ``replace_stay_block`` keeps a ``---`` footer on every pass (be-visa-h4).
2. ``scripts/fix_visa_oracle_stay_points.py`` against a FAKE Qdrant (httpx MockTransport).
"""

from __future__ import annotations

import copy
import importlib.util
import json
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

CODES = ("E33", "E33A", "E33B", "E33C", "E33E", "E33G", "E32D", "D12", "C22")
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
            "text": f"# {code}\n\nIntro line.\n\n## Stay Permit & Extensions (old)\n\n- old claim\n{FOOTER}",
            "metadata": {
                "code": code,
                "stay_max_total_days": old_max,
                "stay_extension_days": 0,
                "unrelated": "kept",
            },
        },
    }


class FakeQdrant:
    def __init__(self, extra=(), skip=()):
        self.points = [_old_point(c, i + 1) for i, c in enumerate(CODES) if c not in skip]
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
    assert set(by) == set(CODES)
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
    assert "stay_max_total_days" not in e32d
    e33g = by["E33G"]["metadata"]
    assert e33g["stay_max_total_days"] == 2190
    assert "stay_max_extensions" not in e33g
    assert by["D12"]["metadata"]["stay_max_total_days"] == 360
    for payload in by.values():
        assert "- old claim" not in payload["text"]
        assert payload["text"].endswith(FOOTER)


def test_e33g_old_cap_block_plans_one_replacement_without_the_old_cap(fx, src):
    fake = FakeQdrant()
    for point in fake.points:
        code = point["payload"]["metadata"]["code"]
        if code != "E33G":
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
        next(p for p in fake.points if p["id"] == c.point_id)["payload"] = c.payload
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
    assert code == 0 and f"{len(CODES)} change(s) planned (dry-run)" in out and fake.writes() == []
    code, _, err = _run(fx, fake, ["--apply"], capsys)
    assert code == 2 and "requires --backup" in err and len(fake.log) == len(CODES)  # no new request


def test_apply_writes_payload_only_with_a_0600_backup_then_verifies_and_is_idempotent(fx, capsys, tmp_path):
    fake = FakeQdrant()
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)
    assert code == 0 and "verified: re-read shows 0 pending changes" in out
    assert SECRET not in out + err
    assert stat.S_IMODE(bk.stat().st_mode) == 0o600
    saved = json.loads(bk.read_text())["points"]
    assert len(saved) == len(CODES) and all("vector" in p for p in saved)
    writes = fake.writes()
    assert len(writes) == len(CODES) and all(m == "POST" and set(b) == {"payload", "points"} for m, _, b in writes)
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
    fake.scrolls_before_failure = len(CODES)  # the planning scrolls are fine, the verify sees a duplicate
    bk = tmp_path / "bk.json"
    code, out, err = _run(fx, fake, ["--backup", str(bk), "--apply"], capsys)
    assert code == 4 and "Traceback" not in err
    assert f"Restore with: python3 scripts/fix_visa_oracle_stay_points.py --restore {bk} --apply" in err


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


@pytest.mark.parametrize(
    "code,cap",
    [("E33", 1825), ("E33C", 1825), ("E33E", 1825), ("E33G", 730), ("E32D", 1825), ("D12", 365), ("C22", 365)],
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
    assert {c.label for c in fx.plan_changes(src, _found(FakeQdrant()))} == set(CODES)
