"""Exercise the hosted summary and the proposed editorial scope without contacting GitHub."""

import configparser
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from editorial_shadow import classify

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github/workflows"
ARTICLE = "apps/mouth/src/content/articles/business/guide.it.mdx"
COVER = "apps/mouth/public/static/news/guide_card.webp"


def git(root, *args):
    return subprocess.check_output(["git", *args], cwd=root, text=True).strip()


def commit(root, files):
    for name, value in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if value is None:
            path.unlink()
        else:
            path.write_text(value)
    git(root, "add", "-A")
    git(
        root,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=test@example.invalid",
        "-c",
        "commit.gpgsign=false",
        "commit",
        "-qm",
        "fixture",
    )
    return git(root, "rev-parse", "HEAD")


@pytest.fixture
def change(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    git(tmp_path, "init", "-q")
    base = commit(tmp_path, {"service.py": "example", ARTICLE: "first"})
    head = commit(tmp_path, {ARTICLE: "updated", COVER: "cover"})
    return {
        "base": {"sha": base, "ref": "main", "repo": {"id": 1}},
        "head": {"sha": head, "repo": {"id": 1}},
        "changed_files": 2,
    }


def test_event_output_is_only_an_observation(change, tmp_path):
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": change}))

    def label(kind):
        return subprocess.check_output(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("editorial_shadow.py")),
            ],
            env={
                **os.environ,
                "GITHUB_EVENT_NAME": kind,
                "GITHUB_EVENT_PATH": str(event),
            },
            text=True,
        )

    assert label("pull_request") == "scope=editorial-candidate\n"
    assert label("schedule") == "scope=full\n"
    event.write_text("{")
    assert label("pull_request") == "scope=full\n"


def test_candidate_and_untrusted_inputs(change):
    assert classify(change) == "editorial-candidate"
    assert classify({}) == "full"
    assert classify({**change, "changed_files": 1}) == "full"
    change["head"]["repo"]["id"] = 2
    assert classify(change) == "full"
    change["head"]["repo"]["id"] = 1
    change["head"]["sha"] = "0" * 40
    assert classify(change) == "full"


@pytest.mark.parametrize(
    "paths",
    [
        {"service.py": "updated"},
        {"apps/mouth/src/content/articles/business/index.ts": "editable"},
        {"apps/mouth/public/static/news/guide.webp.js": "editable"},
        {"apps/mouth/public/static/news/guide\nnew.webp": "editable"},
        {"apps/backend-rag/training-data/guide.md": "runtime"},
        {
            "service.py": None,
            "apps/mouth/src/content/articles/business/new.mdx": "example",
        },
        {ARTICLE: None},
        {".github/workflows/tests.yml": "workflow"},
    ],
)
def test_mixed_executable_deleted_or_ambiguous_changes_stay_full(
    tmp_path, change, paths
):
    change["head"]["sha"] = commit(tmp_path, paths)
    change["changed_files"] = len(
        git(
            tmp_path,
            "diff",
            "--no-renames",
            "--name-only",
            change["base"]["sha"],
            change["head"]["sha"],
        ).splitlines()
    )
    assert classify(change) == "full"


def test_mode_changes_stay_full(tmp_path, change):
    (tmp_path / COVER).unlink()
    (tmp_path / COVER).symlink_to("example")
    change["head"]["sha"] = commit(tmp_path, {})
    assert classify(change) == "full"


def workflow(name):
    return yaml.safe_load((WORKFLOWS / name).read_text())["jobs"]


def test_only_one_required_secrets_name_and_one_core_run():
    jobs = workflow("tests.yml")
    assert "cd packages/core" not in str(jobs["frontend-tests"]["steps"])
    assert "npm run test:coverage -w packages/core" in str(
        jobs["packages-core-tests"]["steps"]
    )
    assert "packages-core-tests" in jobs["test-summary"]["needs"]
    secret = workflow("detect-secrets.yml")["detect-secrets"]
    backstop = workflow("security.yml")["detect-secrets"]
    assert secret["name"] == "Detect Secrets" and "if" not in secret
    assert backstop["name"] != secret["name"]
    assert "hotzone_changed_files.sh" in str(secret["steps"])
    assert "event_name != 'schedule'" not in backstop["if"]
    assert "event_name != 'workflow_dispatch'" not in backstop["if"]
    assert "github.event_name != 'pull_request'" in backstop["if"]
    for job in (secret, backstop):
        assert "scripts/detect_secrets_check_unaudited.py" in str(job["steps"])
        assert "detect-secrets scan" in str(job["steps"])


REMOVE = "Remove the editorial files from the backend shard"
# Everything that decides which backend tests a shard runs, besides --deselect. The list
# is closed: a new option, array value, variable or pytest.ini line fails here until it
# is added on purpose, because it could leave out a test that no other job runs.
SHARD_PYTEST = """"${CHUNK[@]}" -n auto --dist loadfile -ra --no-header --durations=50
    --ignore=backend/tests/e2e "${COV_ARGS[@]}"
    "--junit-xml=$RUNNER_TEMP/shard-receipts/test-results-unit-${SHARD_INDEX}.xml"
    --tb=short -x 2>&1 | tee pytest-output.log || PYTEST_RC=$?"""
SHARD_ARRAYS = {
    "COV_ARGS=()",
    "COV_ARGS=(--cov=backend --cov-branch --cov-report=)",
    "CHUNK=()",
    '[ -n "$test_module" ] && CHUNK+=("$test_module")',
}
PYTEST_INI = """--strict-markers --strict-config --import-mode=importlib -q -ra --no-header
    --tb=short --color=yes --continue-on-collection-errors -W ignore::UserWarning
    -W ignore::DeprecationWarning --durations=10 -p no:xonsh"""
COLLECTED = {
    "norecursedirs": "_obsolete obsolete node_modules __pycache__ .git",
    "python_files": "test_*.py *_test.py",
    "python_classes": "Test*",
    "python_functions": "test_*",
}


def step(job, name):
    found = [s for s in job["steps"] if s.get("name") == name]
    assert len(found) == 1, name
    return found[0]


def commands(run):
    """The lines of a script, with the continued ones joined (shlex keeps the newline)."""
    return [line.strip() for line in run.replace("\\\n", " ").splitlines()]


def pytest_args(run):
    """(nodes left out, other arguments) of the one pytest command of a step."""
    lines = [
        c for c in commands(run) if re.match(r"(\S+=\S* +|python -m +)*pytest ", c)
    ]
    assert len(lines) == 1
    words = shlex.split(lines[0])
    rest, nodes, other = iter(words[words.index("pytest") + 1 :]), [], []
    for word in rest:
        flag, equals, value = word.partition("=")
        if flag == "--deselect":
            nodes.append(value if equals else next(rest))
        else:
            other.append(word)
    return nodes, other


def test_backend_shards_run_without_the_editorial_files():
    tests = yaml.safe_load((WORKFLOWS / "tests.yml").read_text())
    shard = tests["jobs"]["backend-shard"]
    assert [s.get("name") for s in shard["steps"]][:2] == ["Checkout code", REMOVE]
    # The paths start at the repository root: nothing may move the directory.
    assert set(step(shard, REMOVE)) == {"name", "run"}
    assert "defaults" not in tests and "defaults" not in shard
    (line,) = commands(step(shard, REMOVE)["run"])
    assert line.split()[:3] == ["rm", "-r", "--"]
    removed = shlex.split(line)[3:]
    for path in (
        ARTICLE,
        COVER,
        "apps/mouth/src/content/homepage-layout.json",
        "apps/mouth/src/content/daily-editorial/latest.json",
        "apps/mouth/public/static/editorial/2026-12-15.jpg",
        "apps/mouth/src/data/prime-zones.json",
        "apps/mouth/public/data/prime/zones-0123456789abcdef.json",
    ):
        assert any(path == r or path.startswith(r + "/") for r in removed), path
    assert all((ROOT / r).exists() for r in removed)
    # Nothing brings them back: one checkout, and no git command after it.
    actions = [s["uses"].split("@")[0] for s in shard["steps"] if "uses" in s]
    assert actions == [
        "actions/checkout",
        "actions/setup-python",
        "actions/cache",
        "actions/upload-artifact",
    ]
    assert not any(re.search(r"\bgit\b", s.get("run", "")) for s in shard["steps"])


def test_the_scanners_run_every_test_the_shards_leave_out():
    text = (WORKFLOWS / "tests.yml").read_text()
    jobs = yaml.safe_load(text)["jobs"]
    run = step(jobs["backend-shard"], "Run unit tests (sharded)")["run"]
    left_out, other = pytest_args(run)
    assert other == shlex.split(SHARD_PYTEST)
    arrays = {c for c in commands(run) if re.search(r"\b(COV_ARGS|CHUNK)\+?=", c)}
    assert arrays == SHARD_ARRAYS
    assert "PYTEST_ADDOPTS" not in text and "PYTEST_PLUGINS" not in text
    ini = configparser.ConfigParser(interpolation=None)
    ini.read(ROOT / "apps/backend-rag/pytest.ini")
    assert shlex.split(ini["pytest"]["addopts"]) == shlex.split(PYTEST_INI)
    assert {key: ini["pytest"][key] for key in COLLECTED} == COLLECTED
    scanners = jobs["repo-scanners"]
    assert REMOVE not in [s.get("name") for s in scanners["steps"]]
    scan = step(scanners, "Run the repo-wide scanner tests")
    skipped, scanned = pytest_args(scan["run"])
    assert not skipped and scanned[:3] == ["--noconftest", "-p", "no:cacheprovider"]
    assert all("::" in node for node in scanned[3:])
    assert left_out and set(left_out) <= set(scanned)
    assert "repo-scanners" in jobs["test-summary"]["needs"]


@pytest.mark.parametrize(
    "option",
    [
        "--deselect 'a.py::T'",
        '--deselect "a.py::T"',
        "--deselect a.py::T",
        "--deselect=a.py::T",
        "--deselect='a.py::T'",
    ],
)
def test_a_deselected_node_is_read_in_every_spelling(option):
    run = f"PYTHONPATH=. pytest \\\n  x.py \\\n  {option} \\\n  -ra"
    assert pytest_args(run) == (["a.py::T"], ["x.py", "-ra"])


def test_summary_rejects_every_unapproved_skip_and_missing_input():
    jobs = workflow("tests.yml")
    summary = jobs["test-summary"]
    step = summary["steps"][-1]
    needs = summary["needs"]
    assert len(needs) == 6
    assert all(
        "${{ needs." + name + ".result }}" in step["env"].values() for name in needs
    )
    assert "editorial_shadow.py" in str(jobs["backend-tests"]["steps"])
    assert (
        "steps.shadow.outputs.scope" in jobs["backend-tests"]["outputs"]["shadow_scope"]
    )
    assert "needs.backend-tests.outputs.shadow_scope" in step["env"]["SHADOW_SCOPE"]
    assert all("shadow" not in str(job.get("if", "")) for job in jobs.values())
    # Execute the exact hosted JavaScript, including how it reports a failed check.
    js = """
    const assert = require("node:assert/strict");
    async function check(scope, results) {
      let failed = false, summary = "";
      const core = {
        setFailed: () => { failed = true },
        summary: { addRaw: text => ({ write: () => { summary = text } }) }
      };
      const process = {env: {...results, SHADOW_SCOPE: scope}};
      await (async () => { SCRIPT })();
      assert.match(summary, /shadow/i);
      return failed;
    }
    (async () => {
      const green = Object.fromEntries(KEYS.map(k => [k, 'success']));
      for (const scope of ["editorial-candidate", "full", ""]) {
        assert.equal(await check(scope, green), false);
        for (const key of Object.keys(green)) {
          for (const result of ["skipped", "cancelled", "failure", undefined]) {
            assert.equal(await check(scope, {...green, [key]:result}), true);
          }
        }
      }
    })().catch(err => { console.error(err); process.exit(1); });
    """
    keys = [key for key in step["env"] if key.endswith("_RESULT")]
    assert len(keys) == 6
    subprocess.run(
        [
            "node",
            "-e",
            js.replace("KEYS", json.dumps(keys)).replace(
                "SCRIPT", step["with"]["script"]
            ),
        ],
        env={"PATH": os.environ["PATH"]},
        check=True,
    )
