"""Exercise the hosted summary and the proposed editorial scope without contacting GitHub."""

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
STILL_GONE = """do
  if [ -e "$GITHUB_WORKSPACE/$path" ]; then
    echo "::error::$path is back in the shard: no article may be an input of this run"
    exit 1
  fi
done

"""


def step(job, name):
    found = [s for s in job["steps"] if s.get("name") == name]
    assert len(found) == 1, name
    return found[0]


def commands(run):
    """The lines of a script, with the continued ones joined (shlex keeps the newline)."""
    return [line.strip() for line in run.replace("\\\n", " ").splitlines()]


def pytest_args(run):
    """(deselected nodes, other arguments) of the one pytest command of a step."""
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
    # Whatever runs in between, the shard looks again right before pytest starts.
    run = step(shard, "Run unit tests (sharded)")["run"]
    before, _, _ = run.partition("PYTHONPATH=.:../crm-cell pytest ")
    look = "for path in \\\n  " + " \\\n  ".join(removed) + "\n" + STILL_GONE
    assert before.endswith(look)


def test_the_shard_stops_when_an_editorial_file_is_back(tmp_path):
    def look(path):
        return subprocess.run(
            ["bash", "-e", "-c", f"for path in {path}\n{STILL_GONE}echo pytest"],
            env={"PATH": os.environ["PATH"], "GITHUB_WORKSPACE": str(tmp_path)},
            capture_output=True,
            text=True,
            check=False,
        )

    assert look("content/articles").stdout == "pytest\n"
    (tmp_path / "content/articles").mkdir(parents=True)
    back = look("content/articles")
    assert back.returncode == 1 and "content/articles is back" in back.stdout
    assert "pytest" not in back.stdout


def test_the_scanners_run_what_the_shards_deselect():
    jobs = workflow("tests.yml")
    shard = step(jobs["backend-shard"], "Run unit tests (sharded)")
    deselected, _ = pytest_args(shard["run"])
    scanners = jobs["repo-scanners"]
    assert REMOVE not in [s.get("name") for s in scanners["steps"]]
    # The only reader of what the shards leave out: one plain command, whose failure
    # fails the job, and nothing on it but the nodes.
    scan = step(scanners, "Run the repo-wide scanner tests")
    assert set(scan) == {"name", "working-directory", "run"}
    assert set(scanners) == {"name", "if", "runs-on", "timeout-minutes", "steps"}
    assert scanners["if"] == "${{ !cancelled() }}"
    assert len(commands(scan["run"])) == 1
    skipped, scanned = pytest_args(scan["run"])
    assert not skipped and scanned[:3] == ["--noconftest", "-p", "no:cacheprovider"]
    assert all(re.fullmatch(r"backend/tests/\S+\.py::\w+", n) for n in scanned[3:])
    assert deselected and set(deselected) <= set(scanned)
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


BLIND = "Remove the editorial files"
# Jobs of tests.yml that check out the tree and that no editorial PR can change the
# result of: each has the removal step as the step right after its checkout.
BLIND_JOBS = {"backend-static", "backend-tests", "npm-audit", "packages-core-tests"}
# Jobs that read the articles or build the site (next.config.ts imports prime-zones.json
# for the smoke): they keep the files. Nothing here reads their scripts to find out
# whether one removes them: without the files their own run is red (the mouth suite and
# E2E open named articles, the site does not start), and the scanners look at the disk below.
READER_JOBS = {
    "frontend-tests",
    "e2e-tests",
    "visa-oracle-fullstack-smoke",
    "repo-scanners",
}


def is_checkout(s):
    # GitHub resolves an action's owner and name without regard to case.
    return str(s.get("uses", "")).lower().startswith("actions/checkout@")


def checkout_jobs(jobs):
    return {
        name: job
        for name, job in jobs.items()
        if any(is_checkout(s) for s in job["steps"])
    }


def after_checkout(job):
    """The step right after the job's checkout, or None."""
    flags = [is_checkout(s) for s in job["steps"]]
    assert flags.count(True) == 1
    i = flags.index(True)
    return job["steps"][i + 1] if i + 1 < len(job["steps"]) else None


def editorial_removal_problems(jobs):
    """Every way a job that checks out the tree breaks the removal contract.

    It reads where the files are removed, not whether a later step brings them back:
    no step does today, and one that did would be visible in review."""
    want = commands(step(jobs["backend-shard"], REMOVE)["run"])
    problems = []
    seen = checkout_jobs(jobs)
    for name in sorted(seen):
        job = seen[name]
        if name == "backend-shard":
            continue
        if name in READER_JOBS:
            continue
        if name in BLIND_JOBS:
            if {"defaults", "container"} & set(job):
                problems.append(f"{name}: the removal must run in the checkout's own directory")
            following = after_checkout(job)
            if (
                following is None
                or following.get("name") != BLIND
                or set(following) != {"name", "run"}
                or commands(following["run"]) != want
            ):
                problems.append(f"{name}: no exact removal step right after checkout")
            if sum(s.get("name") == BLIND for s in job["steps"]) != 1:
                problems.append(f"{name}: the removal step must appear once")
        else:
            problems.append(f"{name}: neither blind nor a reader of articles")
    for name in (BLIND_JOBS | READER_JOBS) - set(seen):
        problems.append(f"{name}: expected job with a checkout is gone")
    return problems


def test_every_job_with_a_checkout_removes_the_editorial_files_or_reads_them():
    assert editorial_removal_problems(workflow("tests.yml")) == []
    assert "defaults" not in yaml.safe_load((WORKFLOWS / "tests.yml").read_text())
    assert BLIND_JOBS.isdisjoint(READER_JOBS)


def mutated(edit):
    jobs = workflow("tests.yml")
    edit(jobs)
    return editorial_removal_problems(jobs)


def test_a_missing_path_in_one_list_is_red():
    def edit(jobs):
        removal = step(jobs["npm-audit"], BLIND)
        assert "  apps/mouth/public/static/news \\\n" in removal["run"]
        removal["run"] = removal["run"].replace(
            "  apps/mouth/public/static/news \\\n", ""
        )

    assert any("npm-audit" in p for p in mutated(edit))


def test_the_removal_moved_after_another_step_is_red():
    def edit(jobs):
        steps = jobs["backend-tests"]["steps"]
        i = [s.get("name") for s in steps].index(BLIND)
        steps.insert(i + 1, steps.pop(i))

    assert any("backend-tests" in p for p in mutated(edit))


def test_a_forced_removal_is_red():
    def edit(jobs):
        removal = step(jobs["packages-core-tests"], BLIND)
        removal["run"] = removal["run"].replace("rm -r --", "rm -rf --")

    assert any("packages-core-tests" in p for p in mutated(edit))


def test_a_new_job_with_a_checkout_is_red():
    def edit(jobs):
        jobs["fifth"] = {
            "runs-on": "ubuntu-latest",
            "steps": [{"uses": "actions/checkout@v7"}, {"run": "true"}],
        }

    assert any(p.startswith("fifth:") for p in mutated(edit))


def test_a_checkout_in_another_case_is_still_a_checkout():
    def edit(jobs):
        jobs["fifth"] = {"steps": [{"uses": "actions/Checkout@v7"}]}

    assert any(p.startswith("fifth:") for p in mutated(edit))


def test_job_defaults_that_move_the_removal_are_red():
    def edit(jobs):
        jobs["npm-audit"]["defaults"] = {"run": {"working-directory": "apps/mouth"}}

    assert any("npm-audit" in p for p in mutated(edit))


def test_the_scanners_have_the_editorial_files_on_disk():
    """This file runs in repo-scanners, a job that judges articles: they must be there."""
    removal = commands(step(workflow("tests.yml")["backend-shard"], REMOVE)["run"])
    paths = [w for line in removal for w in line.split() if w.startswith("apps/")]
    assert len(paths) == 7
    assert [p for p in paths if not (ROOT / p).exists()] == []
    assert any((ROOT / "apps/mouth/src/content/articles").rglob("*.mdx"))
