"""Exercise the hosted summary and the proposed editorial scope without contacting GitHub."""

import copy
import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
import compose_editorial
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
COMPOSE_STEP = {
    "name": "Compose the editorial verdict tree",
    "if": "${{ inputs.verdict }}",
    "env": {"HEADS": "${{ inputs.heads }}"},
    "run": "python3 -I scripts/ci/compose_editorial.py",
}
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
        if any(is_checkout(s) for s in job.get("steps", []))
    }


def after_checkout(job):
    """The step right after the job's checkout, or None."""
    flags = [is_checkout(s) for s in job.get("steps", [])]
    assert flags.count(True) == 1
    i = flags.index(True)
    return job["steps"][i + 1] if i + 1 < len(job["steps"]) else None


def editorial_removal_problems(jobs):
    """Every way a job that checks out the tree breaks the removal contract.

    It reads where the files are removed, not whether a later step brings them back:
    no step does today, and one that did would be visible in review."""
    want = commands(step(jobs["backend-shard"], REMOVE)["run"])
    problems = [
        f"{name}: a called workflow hides its checkouts" for name, job in jobs.items() if "uses" in job
    ]
    seen = checkout_jobs(jobs)
    for name in sorted(seen):
        job = seen[name]
        if name == "backend-shard":
            continue
        if name in READER_JOBS:
            if after_checkout(job) != COMPOSE_STEP:
                problems.append(f"{name}: a judge needs the exact compose step right after checkout")
            if sum("compose_editorial" in str(s.get("run", "")) for s in job["steps"]) != 1:
                problems.append(f"{name}: the compose script must run exactly once")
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


def test_a_judge_without_the_compose_step_is_red():
    # (case, name, position, a second copy, and a job that is only `uses:`: every one is red)
    def edit(jobs):
        jobs["e2e-tests"]["steps"] = [
            s for s in jobs["e2e-tests"]["steps"] if s.get("name") != COMPOSE_STEP["name"]
        ]

    assert any("e2e-tests" in p for p in mutated(edit))

    def reworded(jobs):
        for s in jobs["frontend-tests"]["steps"]:
            if s.get("name") == COMPOSE_STEP["name"]:
                s["env"]["HEADS"] = "${{ github.event.inputs.heads }}"

    assert any("frontend-tests" in p for p in mutated(reworded))


# ---- the verdict: what it changes in tests.yml, and what it must leave as it is ----
OLD_IF = {
    "backend-static": "${{ !cancelled() }}",
    "backend-shard": "${{ !cancelled() }}",
    "packages-core-tests": "${{ !cancelled() }}",
    "npm-audit": "${{ !cancelled() && github.event_name != 'merge_group' }}",
    "test-summary": "always()",
}
SKIPPED_IN_VERDICT = {
    "Backend Static (Python)",
    "Backend Shard ",
    "Backend Tests (Python)",
    "npm audit (advisory)",
    "Shared Core Package Tests",
    "Test Summary",
}


def pr_condition(job):
    """The job's `if` as a pull request sees it: `inputs.verdict` is empty, so `!inputs.verdict` is true."""
    return re.sub(r" ?&& ?!inputs\.verdict", "", str(job["if"]).replace("!inputs.verdict &&", "")).strip()


def test_outside_a_verdict_every_blind_condition_is_what_it_was():
    jobs = workflow("tests.yml")
    for name, was in OLD_IF.items():
        assert pr_condition(jobs[name]) == was, name
        assert "!inputs.verdict" in str(jobs[name]["if"]), name
    assert "!inputs.verdict" in str(jobs["backend-tests"]["if"])
    assert " ".join(pr_condition(jobs["backend-tests"]).split()) == (
        "!cancelled() && ( needs.backend-shard.result != 'skipped' || needs.backend-static.result != 'skipped' )"
    )
    # Judges keep their condition untouched: a verdict must run them.
    for name in READER_JOBS:
        assert jobs[name]["if"] == "${{ !cancelled() }}"
    skipped = {j["name"].split("${{")[0] for j in jobs.values() if "!inputs.verdict" in str(j.get("if"))}
    assert skipped == SKIPPED_IN_VERDICT


def legs(job, verdict):
    """The matrix legs (fromJSON of the verdict or the pull request branch of the expression)."""
    raw = job["strategy"]["matrix"]
    first, second = re.findall(r"'(\{.*?\})'", raw)
    return json.loads(first if verdict else second)["include"]


def test_the_required_names_are_unchanged_and_a_verdict_has_its_shards():
    jobs = workflow("tests.yml")
    front, e2e = jobs["frontend-tests"], jobs["e2e-tests"]
    assert legs(front, False) == [{"app": "mouth", "coverage": True}]
    assert [f"{front['name']} ({', '.join(str(v).lower() for v in leg.values())})" for leg in legs(front, False)] == [
        "Frontend Tests (Next.js) (mouth, true)"
    ]
    (leg,) = legs(e2e, False)
    assert e2e["name"].replace("${{ matrix.label }}", leg["label"]) == "E2E Tests (Playwright)"
    assert jobs["test-summary"]["name"] == "Test Summary"
    wanted = yaml.safe_load((ROOT / ".github/required-checks.yml").read_text())["contexts"]
    for need in ("Frontend Tests (Next.js) (mouth, true)", "E2E Tests (Playwright)"):
        assert need in [c["name"] for c in wanted]
    assert [(l["shard"], l["coverage"]) for l in legs(front, True)] == [(i, False) for i in (1, 2, 3, 4)]
    assert [(l["shard"], l["label"]) for l in legs(e2e, True)] == [(i, f" {i}/3") for i in (1, 2, 3)]
    # The shards add up to the whole selection: each command's denominator is its number of legs.
    unit = next(s["run"] for s in front["steps"] if "--shard=" in str(s.get("run")))
    for text, job in ((unit, front), (str(step(e2e, "Run E2E tests")["env"]["E2E_SHARD"]), e2e)):
        assert re.findall(r"--shard=\{0\}/(\d+)', matrix\.shard", text) == [str(len(legs(job, True)))]
    # What a frontend leg runs: coverage on the pull request leg, the plain run on every verdict leg, and the
    # checks that are not sharded once, on the pull request leg and on the first verdict leg.
    once = "matrix.app == 'mouth' && (!matrix.shard || matrix.shard == 1) && steps.decide.outputs.run == 'true'"
    conditions = {s["name"]: s.get("if") for s in front["steps"] if "name" in s}
    for name in ("Check GARUDA generated contract", "Verify AI Search & SSOT guardrails", "Typecheck mouth contract consumers"):
        assert conditions[name] == once
    assert conditions["Run tests (with coverage)"] == "matrix.coverage && steps.decide.outputs.run == 'true'"
    assert conditions["Run tests (no coverage gate)"] == "${{ !matrix.coverage && steps.decide.outputs.run == 'true' }}"
    topology = step(jobs["e2e-tests"], "Start backend topology (API on :8000, RAG on :8081)")
    assert topology["env"]["OPENAI_API_KEY"] == "${{ secrets.OPENAI_API_KEY || 'no-key-in-this-run' }}"
    assert step(front, "Decide whether to run")["run"].startswith('echo "run=true"')
    # The spec selection stays whole: only an extra argument that is empty outside a verdict.
    run = step(e2e, "Run E2E tests")
    assert '--grep "page Page|@offline"' in run["run"] and "E2E_SHARD" in run["env"]
    # No cache is saved in a verdict: each saving step is off, and has a restore twin.
    for job in (e2e, jobs["visa-oracle-fullstack-smoke"], front):
        for s in job["steps"]:
            saves = str(s.get("uses", "")).startswith(("actions/cache@", "actions/cache/save@"))
            assert not saves or "!inputs.verdict" in str(s.get("if")), s.get("name")


# Every workflow is in a verdict, left out of it, or does not start for a pull request (its own triggers say so).
JUDGED = {"tests.yml", "perimeter-check.yml", "detect-secrets.yml"}
OMITTED = {
    "actionlint.yml",
    "catE-sovereignty-lint.yml",
    "lint-garuda-environment-values.yml",
    "lint-migration-numbers.yml",
    "merah-putih-day-contrast.yml",
    "security.yml",
    "indexnow-after-deploy.yml",
}
NOT_FOR_A_PR = {"fly-deploy.yml", "verifikator-live.yml"}

# What a verdict runs or leaves out is pinned by its text: each job, and "top" for all that a workflow says outside its
# jobs (triggers, env, defaults, permissions). Only the versions of actions and the time limits are free. However a
# change is written, it is red here until somebody has read it and decided. Not pinned: the blind jobs of tests.yml,
# whose removal step has its own tests, and the jobs of a workflow that does not start for a pull request.
# Not seen from here: what a script, a local action or a test configuration called by these jobs does.
# The value comes first: a name like detect-secrets followed by a value reads as a password to the secrets scan.
PINS = {
    "actionlint.yml": {"02dc8cff": "top", "0a5dbd01": "lint"},
    "catE-sovereignty-lint.yml": {"f4a4834c": "top", "1c3754f0": "catE-sovereignty-lint"},
    "detect-secrets.yml": {"03f66b7e": "top", "91d0c4fa": "detect-secrets"},
    "editorial-verdict.yml": {
        "b9c05622": "top", "f4d8c573": "compose", "b1160cc7": "verdict",
        "eed6c537": "perimeter", "b9fbba2b": "secrets-scan", "6e84019c": "result",
    },
    "fly-deploy.yml": {"c065ee7c": "top"},
    "indexnow-after-deploy.yml": {"cbc81b7a": "top", "23f6c954": "announce"},
    "lint-garuda-environment-values.yml": {"36c4cb0f": "top", "3ae339cb": "lint"},
    "lint-migration-numbers.yml": {"5700d420": "top", "ee9c7206": "lint"},
    "merah-putih-day-contrast.yml": {"ba2c2add": "top", "3d2d5214": "contrast-guard"},
    "perimeter-check.yml": {"46c4c9ea": "top", "d5740508": "perimeter"},
    "security.yml": {
        "968f4a4d": "top", "ccff091d": "snyk-python", "5bd03a32": "snyk-node",
        "5bd2383f": "snyk-docker", "748ec2c3": "codeql", "60d32e58": "bandit",
        "bf8f5e7c": "safety", "bd8618c6": "detect-secrets", "e0735fcc": "security-summary",
    },
    "tests.yml": {
        "fb45dda1": "top", "5f313e71": "frontend-tests", "e964ade4": "e2e-tests",
        "e022d5df": "visa-oracle-fullstack-smoke", "7eaa4be8": "repo-scanners", "039dd8d1": "test-summary",
    },
    "verifikator-live.yml": {"6349fbb9": "top"},
}


def value(part):
    return hashlib.sha256(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()[:8]


def parts(name, doc):
    """The pinned parts of a workflow, by name, as their values."""
    blind = BLIND_JOBS | {"backend-shard"} if name == "tests.yml" else set()
    jobs = {} if name in NOT_FOR_A_PR else {j: copy.deepcopy(v) for j, v in doc["jobs"].items() if j not in blind}
    for job in jobs.values():
        job.pop("timeout-minutes", None)
        for st in job.get("steps", []):
            st.pop("timeout-minutes", None)
            if "uses" in st:
                st["uses"] = st["uses"].split("@")[0]
    return {"top": value({str(k): v for k, v in doc.items() if k != "jobs"}), **{j: value(v) for j, v in jobs.items()}}


def undecided(docs):
    out = []
    for name in sorted(set(docs) | set(PINS)):
        now = parts(name, docs[name]) if name in docs else {}
        was = {part: v for v, part in PINS.get(name, {}).items()}
        out += [
            f"{name} {part}: {was.get(part)} -> {now.get(part)}. Does an editorial verdict still say what the pull request's "
            f"own run says? Read the change and decide: a judge, left out with its own test, or no reader of articles. "
            f"Then write {now.get(part)!r} in PINS"
            for part in sorted(set(was) | set(now))
            if was.get(part) != now.get(part)
        ]
    return out


def workflow_files(folder=WORKFLOWS):
    return sorted(p for p in folder.iterdir() if p.suffix in (".yml", ".yaml"))


@pytest.fixture(scope="module")
def docs():
    return {p.name: yaml.safe_load(p.read_text()) for p in workflow_files()}


def test_every_workflow_is_decided(docs, tmp_path):
    assert undecided(docs) == []
    assert set(docs) - {"editorial-verdict.yml"} == JUDGED | OMITTED | NOT_FOR_A_PR
    for name in ("a.yml", "b.yaml", "c.md"):
        (tmp_path / name).write_text("on: pull_request\n")
    assert [p.name for p in workflow_files(tmp_path)] == ["a.yml", "b.yaml"]
    verdict = (WORKFLOWS / "editorial-verdict.yml").read_text()
    for token in ("./.github/workflows/tests.yml", "perimeter_check.py", "detect-secrets scan"):
        assert token in verdict


CHECK = "node scripts/check-images.js"
IMAGE_JOB = {"runs-on": "ubuntu-latest", "steps": [{"uses": "actions/checkout@v7"}, {"run": CHECK}]}


def named(docs, job, name, workflow="tests.yml"):
    return next(st for st in docs[workflow]["jobs"][job]["steps"] if st.get("name") == name)


def more(docs, job, name, text):
    named(docs, job, name)["run"] += text


def add(docs, job, workflow="tests.yml", **st):
    docs[workflow]["jobs"][job]["steps"].append({"name": "A new check", "run": CHECK, **st})


CHANGES = {
    "a job in a left-out workflow": ("security.yml image", lambda d: d["security.yml"]["jobs"].update(image=IMAGE_JOB)),
    "a job beside the secrets scan": ("detect-secrets.yml image", lambda d: d["detect-secrets.yml"]["jobs"].update(image=IMAGE_JOB)),
    "a job in tests.yml": ("tests.yml image", lambda d: d["tests.yml"]["jobs"].update(image=IMAGE_JOB)),
    "a step in a left-out job": ("security.yml bandit", lambda d: add(d, "bandit", "security.yml")),
    "a step in the summary": ("tests.yml test-summary", lambda d: add(d, "test-summary")),
    "a step that a verdict skips": ("tests.yml frontend-tests", lambda d: add(d, "frontend-tests", **{"if": "${{ ! inputs.verdict }}"})),
    "the same, spelled otherwise": ("tests.yml frontend-tests", lambda d: add(d, "frontend-tests", **{"if": "${{ inputs.verdict == false }}"})),
    "a command in a skipped step": ("tests.yml frontend-tests", lambda d: more(d, "frontend-tests", "Run tests (with coverage)", f"\n{CHECK}")),
    "a test left out of the shards": ("tests.yml frontend-tests", lambda d: more(d, "frontend-tests", "Run tests (no coverage gate)", " --exclude x")),
    "an env that tells a PR": (
        "tests.yml e2e-tests", lambda d: named(d, "e2e-tests", "Run E2E tests")["env"].update(X="${{ github.event_name == 'pull_request' }}")
    ),
    "a judge that may fail": ("tests.yml repo-scanners", lambda d: d["tests.yml"]["jobs"]["repo-scanners"].update({"continue-on-error": True})),
    "an env over a left-out workflow": ("security.yml top", lambda d: d["security.yml"].update(env={"X": "1"})),
    "a trigger on a deploy": ("fly-deploy.yml top", lambda d: d["fly-deploy.yml"].update({True: {"pull_request_review": None}})),
    "a softer check in the verdict itself": (
        "editorial-verdict.yml perimeter", lambda d: d["editorial-verdict.yml"]["jobs"]["perimeter"].update({"continue-on-error": True})
    ),
    "a workflow on every push": ("image.yaml", lambda d: d.update({"image.yaml": {True: "push", "jobs": {"image": IMAGE_JOB}}})),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_to_what_a_verdict_runs_or_leaves_out_is_undecided(docs, change):
    where, edit = CHANGES[change]
    edited = copy.deepcopy(docs)
    edit(edited)
    problems = [p for p in undecided(edited) if p not in undecided(docs)]
    assert problems and all(p.startswith(where) and "decide" in p for p in problems), problems


def test_a_change_that_no_verdict_can_miss_asks_nothing(docs):
    edited = copy.deepcopy(docs)
    for doc in edited.values():
        for job in doc["jobs"].values():
            job["timeout-minutes"] = 7
            for st in job.get("steps", []):
                if "uses" in st:
                    st["uses"] = re.sub(r"@\S+", "@v99", st["uses"])
    add(edited, "backend-static")
    add(edited, "deploy", "fly-deploy.yml")
    assert undecided(edited) == []


def verdict_workflow():
    return yaml.safe_load((WORKFLOWS / "editorial-verdict.yml").read_text())


def test_the_verdict_workflow_is_shaped_as_specified():
    wf = verdict_workflow()
    assert set(wf.get("on", wf.get(True))) == {"workflow_dispatch"}
    assert wf["permissions"] == {"contents": "read", "packages": "read"}
    call = wf["jobs"]["verdict"]
    assert call["uses"] == "./.github/workflows/tests.yml" and "secrets" not in call
    assert call["with"] == {"verdict": True, "heads": "${{ inputs.heads }}"}
    assert all("needs" not in job for name, job in wf["jobs"].items() if name != "result") and "concurrency" not in wf
    last = wf["jobs"]["result"]
    assert set(last["needs"]) == set(wf["jobs"]) - {"result"} and last["if"] == "${{ always() }}"
    for name, job in wf["jobs"].items():
        for s in job.get("steps", []):
            assert "cache" not in str(s.get("uses", "")), name
        if name != "result" and "uses" not in job:
            compose = after_checkout(job)
            # Here every job is a verdict job: the same step, run unconditionally.
            assert (compose["name"], compose["run"]) == (COMPOSE_STEP["name"], COMPOSE_STEP["run"])
            assert "if" not in compose and compose["env"] == COMPOSE_STEP["env"]


def result_script():
    run = verdict_workflow()["jobs"]["result"]["steps"][0]["run"]
    return run.split("<<'PY'\n", 1)[1].rsplit("\nPY", 1)[0]


GOOD_JOBS = (
    [(f"verdict / Frontend Tests (Next.js) (mouth, false, {i})", "success") for i in (1, 2, 3, 4)]
    + [(f"verdict / E2E Tests (Playwright) {i}/3", "success") for i in (1, 2, 3)]
    + [("verdict / Visa Oracle fullstack smoke", "success"), ("verdict / Repo-wide scanners", "success")]
    + [(f"verdict / {n}", "skipped") for n in ("Backend Static (Python)", "Backend Shard ${{ matrix.shard }}", "Backend Tests (Python)", "npm audit (advisory)", "Shared Core Package Tests", "Test Summary")]
    + [("compose", "success"), ("result", None)]
)


TEST_STEPS = {
    "frontend-tests": "Run tests (no coverage gate)",
    "e2e-tests": "Run E2E tests",
    "visa-oracle-fullstack-smoke": "Run the disposable-DB fullstack smoke",
    "repo-scanners": "Run the repo-wide scanner tests",
}


def verdict_rc(tmp_path, jobs, needs="success success success success", step_done=None):
    path = tmp_path / "jobs.jsonl"
    rows = [
        {"name": n, "conclusion": c, "steps": [{"name": s, "conclusion": (step_done or {}).get(n, "success")} for s in TEST_STEPS.values() if s]}
        for n, c in jobs
    ]
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    env = {"PATH": os.environ["PATH"], "JOBS_FILE": str(path), "NEEDS_RESULTS": needs}
    return subprocess.run([sys.executable, "-I", "-"], input=result_script(), env=env, text=True, capture_output=True).returncode


def test_the_last_job_is_green_only_for_every_judge_and_the_exact_skips(tmp_path):
    assert verdict_rc(tmp_path, GOOD_JOBS) == 0
    assert verdict_rc(tmp_path, GOOD_JOBS, "success failure success success") == 1
    assert verdict_rc(tmp_path, GOOD_JOBS, "success success success") == 1
    for i, (name, _) in enumerate(GOOD_JOBS):
        if not name.startswith("verdict / "):
            continue
        judge = not any(b in name for b in ("Backend", "npm audit", "Shared Core", "Test Summary"))
        for bad in ("skipped", "cancelled", "failure", None, "success"):
            jobs = list(GOOD_JOBS)
            jobs[i] = (name, bad)
            changed = bad != GOOD_JOBS[i][1]
            assert (verdict_rc(tmp_path, jobs) == 1) == changed, (name, bad)
        gone = GOOD_JOBS[:i] + GOOD_JOBS[i + 1 :]
        assert verdict_rc(tmp_path, gone) == (1 if judge else 0), name
    assert verdict_rc(tmp_path, GOOD_JOBS + [("verdict / Surprise", "success")]) == 1
    assert verdict_rc(tmp_path, GOOD_JOBS + [("verdict / Frontend Tests (Next.js) (mouth, false, 5)", "success")]) == 1


def test_a_green_judge_whose_test_step_did_not_run_is_red(tmp_path):
    for name, done in GOOD_JOBS:
        if name.startswith("verdict / ") and done == "success":
            for ran in ("skipped", "cancelled", "failure", None):
                assert verdict_rc(tmp_path, GOOD_JOBS, step_done={name: ran}) == 1, (name, ran)
    jobs = workflow("tests.yml")
    assert set(TEST_STEPS) == READER_JOBS
    for job, name in TEST_STEPS.items():
        assert sum(s.get("name") == name for s in jobs[job]["steps"]) == 1 and f'"{name}"' in result_script()


def test_the_secrets_scan_of_a_verdict_reads_files_with_unusual_names(tmp_path):
    git(tmp_path, "init", "-q")
    base = commit(tmp_path, {"a.txt": "x\n", ".secrets.baseline": "{}\n", "gone.txt": "x\n"})
    names = ["apps/mouth/public/static/news/caff\u00e8 \"uno\".txt", "apps/mouth/public/static/news/two words.txt"]
    names += [f"apps/mouth/public/static/news/{i:04d}-{'long' * 45}.txt" for i in range(900)]  # more than 128 KiB of names
    commit(tmp_path, {**{n: "x\n" for n in names}, "gone.txt": None})
    (tmp_path / "bin").mkdir()
    fake = tmp_path / "bin/detect-secrets"
    fake.write_text('#!/bin/bash\nprintf "%s\\n" "$@" >> "$SEEN"\n')  # a second call would leave its words too
    fake.chmod(0o755)
    (tmp_path / "bin/python3").write_text("#!/bin/bash\nexit 0\n")
    (tmp_path / "bin/python3").chmod(0o755)
    run = step(verdict_workflow()["jobs"]["secrets-scan"], "Scan the files the PRs changed")["run"]
    seen = tmp_path / "seen"
    env = {"PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GITHUB_SHA": base, "SEEN": str(seen), "RUNNER_TEMP": str(tmp_path)}
    subprocess.run(["bash", "-c", run], cwd=tmp_path, env=env, check=True)
    assert sorted(seen.read_text().splitlines()) == sorted(["scan", "--baseline", ".secrets.baseline", *names])
    seen.unlink()
    subprocess.run(["bash", "-c", run], cwd=tmp_path, env={**env, "GITHUB_SHA": "HEAD"}, check=True)
    assert not seen.exists()


# ---- scripts/ci/compose_editorial.py on synthetic repositories ----
LIST = compose_editorial.removal_list(WORKFLOWS / "tests.yml")
OTHER = ARTICLE.replace("guide", "other")
LONG = ARTICLE.replace("guide", "long")
TEST_TS = "apps/mouth/src/content/articles/tax/judge.truth.test.ts"  # a judge that lives among the articles
PLACE_FILE = {
    "apps/mouth/src/content/articles": ARTICLE,
    "apps/mouth/src/content/daily-editorial": "apps/mouth/src/content/daily-editorial/latest.json",
    "apps/mouth/public/data/prime": "apps/mouth/public/data/prime/zones-0123456789abcdef.json",
    "apps/mouth/public/static/news": "apps/mouth/public/static/news/base.jpg",
    "apps/mouth/public/static/editorial": "apps/mouth/public/static/editorial/2026-12-15.jpg",
}
# One editorial file for each listed place: the file itself, or one of the kinds the place holds.
LISTED_FILES = {PLACE_FILE.get(p, p): "x\n" for p in LIST}


@pytest.fixture
def prs(tmp_path, monkeypatch):
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    git(origin, "config", "uploadpack.allowFilter", "true")
    work = tmp_path / "work"
    work.mkdir()
    git(work, "init", "-q", "-b", "main")
    git(work, "remote", "add", "origin", str(origin))
    # A runner has no git identity: the script must bring its own, whatever this machine is set up with.
    git(work, "config", "user.useConfigOnly", "true")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for name in ("NAME", "EMAIL"):
        for who in ("AUTHOR", "COMMITTER"):
            monkeypatch.delenv(f"GIT_{who}_{name}", raising=False)
    monkeypatch.delenv("EMAIL", raising=False)
    lines = "".join(f"line {i} of an article long enough for a rename to be seen\n" for i in range(20))
    base = commit(work, {"service.py": "one\n", **LISTED_FILES, ARTICLE: "a\nb\nc\n", OTHER: "x\n", LONG: lines, TEST_TS: "t\n"})
    monkeypatch.chdir(work)

    def make(number, files):
        git(work, "checkout", "-q", "-b", f"pr{number}", base)
        sha = commit(work, files)
        git(work, "push", "-q", "origin", f"HEAD:refs/pull/{number}/head")
        git(work, "checkout", "-q", "main")
        return f"{number}:{sha[:12]}"

    make.work = work
    return make


def refusal(heads):
    with pytest.raises(compose_editorial.Refused) as caught:
        compose_editorial.compose(heads, LIST)
    return str(caught.value)


def test_compose_a_single_head_and_a_pair(prs, capsys):
    one = prs(1, {ARTICLE: "a\nb\nc\nd\n"})
    two = prs(2, {COVER: "cover", OTHER: "y\n", "apps/mouth/src/data/prime-zones.json": "{}"})
    assert compose_editorial.compose(one, LIST) == 0
    assert (prs.work / ARTICLE).read_text().endswith("d\n")
    assert compose_editorial.compose(two, LIST) == 0
    assert (prs.work / COVER).read_text() == "cover" and (prs.work / OTHER).read_text() == "y\n"
    assert "EDITORIAL-COMPOSE ok merged=1" in capsys.readouterr().out


def test_compose_a_pair_in_the_given_order_and_an_empty_list(prs):
    one = prs(1, {ARTICLE: "a\nb\nc\nd\n"})
    two = prs(2, {COVER: "cover"})
    assert compose_editorial.compose(f"{one} {two}", LIST) == 0
    assert git(prs.work, "log", "--format=%s", "-2") == "verdict: PR 2\nverdict: PR 1"
    assert compose_editorial.compose("", LIST) == 0
    # A filter on a full clone would turn it, and every worktree that shares it, into a partial one.
    assert "promisor" not in git(prs.work, "config", "--list")


def test_compose_a_conflict_is_named_and_leaves_no_half_merge(prs):
    one = prs(1, {ARTICLE: "a\nONE\nc\n"})
    two = prs(2, {ARTICLE: "a\nTWO\nc\n"})
    assert refusal(f"{one} {two}") == "EDITORIAL-COMPOSE refused pr=2 reason=conflict"
    assert git(prs.work, "status", "--porcelain") == ""
    assert (prs.work / ARTICLE).read_text() == "a\nONE\nc\n"


@pytest.mark.parametrize(
    "files",
    [
        {"service.py": "two\n"},
        {ARTICLE: "a\n", "service.py": "two\n"},
        {"apps/mouth/src/content/articles-extra/x.mdx": "x"},
        {"apps/mouth/src/data/other.json": "{}"},
    ],
)
def test_compose_a_path_outside_the_list_is_refused(prs, files):
    assert refusal(prs(7, files)) == "EDITORIAL-COMPOSE refused pr=7 reason=path"


def test_compose_a_rename_is_judged_by_its_old_path_too(prs):
    git(prs.work, "checkout", "-q", "-b", "mv", "main")
    git(prs.work, "mv", "service.py", "apps/mouth/src/content/articles/moved.mdx")
    git(prs.work, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "-qm", "mv")
    sha = git(prs.work, "rev-parse", "HEAD")
    git(prs.work, "push", "-q", "origin", "HEAD:refs/pull/3/head")
    git(prs.work, "checkout", "-q", "main")
    assert refusal(f"3:{sha[:12]}") == "EDITORIAL-COMPOSE refused pr=3 reason=path"


@pytest.mark.parametrize("kind", ["link", "executable"])
def test_compose_a_link_or_an_executable_file_is_refused(prs, kind):
    git(prs.work, "checkout", "-q", "-b", kind, "main")
    path = prs.work / ARTICLE.replace("guide", kind)
    if kind == "link":
        path.symlink_to("/etc/hosts")
    else:
        path.write_text("x\n")
        path.chmod(0o755)
    git(prs.work, "add", "-A")
    git(prs.work, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "-qm", kind)
    sha = git(prs.work, "rev-parse", "HEAD")
    git(prs.work, "push", "-q", "origin", "HEAD:refs/pull/5/head")
    git(prs.work, "checkout", "-q", "main")
    assert refusal(f"5:{sha[:12]}") == "EDITORIAL-COMPOSE refused pr=5 reason=path"


def test_compose_judges_what_the_merge_changed_not_only_what_the_pr_changed(prs):
    text = (prs.work / LONG).read_text()
    item = prs(6, {LONG: text + "one more line\n"})
    moved = "apps/mouth/archived/long.mdx"
    (prs.work / moved).parent.mkdir(parents=True)
    git(prs.work, "mv", LONG, moved)
    git(prs.work, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "-qm", "main moves the article away")
    assert refusal(item) == "EDITORIAL-COMPOSE refused pr=6 reason=path"


def test_compose_a_head_cannot_change_how_the_next_one_merges(prs):
    attributes = str(Path(ARTICLE).parent / ".gitattributes")
    first = prs(1, {attributes: "*.mdx merge=union\n", ARTICLE: "a\nONE\nc\n"})
    second = prs(2, {ARTICLE: "a\nTWO\nc\n"})
    assert refusal(f"{first} {second}") == "EDITORIAL-COMPOSE refused pr=1 reason=path"
    plain = prs(3, {ARTICLE: "a\nONE\nc\n"})
    assert refusal(f"{plain} {second}") == "EDITORIAL-COMPOSE refused pr=2 reason=conflict"


@pytest.mark.parametrize(
    ("shared", "undone"),
    [({OTHER.replace("other", "withdrawn"): "x\n"}, {OTHER.replace("other", "withdrawn"): None}), ({OTHER: "wrong\n"}, {OTHER: "x\n"})],
)
def test_compose_two_prs_that_share_a_commit_give_what_two_squashes_give(prs, shared, undone):
    """PR 1 undoes a commit that PR 2 still carries: on main, squash after squash, the second brings it back."""
    work = prs.work
    git(work, "checkout", "-q", "-b", "shared", "main")
    common = commit(work, shared)
    items = []
    for number, files in ((1, {**undone, COVER: "cover"}), (2, {ARTICLE: "a\nb\nc\nd\n"})):
        git(work, "checkout", "-q", "-b", f"pr{number}", common)
        items.append(f"{number}:{commit(work, files)[:12]}")
        git(work, "push", "-q", "origin", f"HEAD:refs/pull/{number}/head")
    git(work, "checkout", "-q", "main")
    assert compose_editorial.compose(" ".join(items), LIST) == 0
    ((path, value),) = shared.items()
    assert (work / path).read_text() == value
    assert git(work, "rev-list", "--count", "--merges", "HEAD") == "0"


def test_compose_a_name_that_is_not_utf8_is_refused_like_any_other(prs):
    blob = git(prs.work, "rev-parse", f"HEAD:{OTHER}")
    git(prs.work, "checkout", "-q", "-b", "bytes", "main")
    git(prs.work, "update-index", "--add", "--cacheinfo", f"100644,{blob}," + os.fsdecode(b"apps/elsewhere/caf\xe9.txt"))
    git(prs.work, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "-qm", "bytes")
    sha = git(prs.work, "rev-parse", "HEAD")
    git(prs.work, "push", "-q", "origin", "HEAD:refs/pull/7/head")
    git(prs.work, "checkout", "-q", "-f", "main")
    assert refusal(f"7:{sha[:12]}") == "EDITORIAL-COMPOSE refused pr=7 reason=path"


def test_compose_a_git_that_breaks_blames_no_pr(prs, monkeypatch, capsys):
    item, real = prs(1, {OTHER: "y\n"}), compose_editorial.git
    broken = subprocess.CompletedProcess([], 128, "", "fatal: no disk")
    monkeypatch.setattr(compose_editorial, "git", lambda *a: broken if "merge" in a else real(*a))
    with pytest.raises(RuntimeError, match="no disk"):
        compose_editorial.compose(item, LIST)
    assert "refused" not in capsys.readouterr().out


def test_compose_a_listed_path_that_disappears_is_refused(prs):
    gone = PLACE_FILE["apps/mouth/public/static/editorial"]
    assert refusal(prs(1, {gone: None})) == "EDITORIAL-COMPOSE refused pr=1 reason=path"


def test_compose_a_pr_whose_change_is_already_on_main_is_not_refused(prs, capsys):
    item = prs(1, {OTHER: "y\n"})
    commit(prs.work, {OTHER: "y\n", "service.py": "three\n"})
    assert compose_editorial.compose(item, LIST) == 0


def test_compose_a_diff_that_fails_or_is_empty_is_refused(prs, monkeypatch):
    real = compose_editorial.git
    item = prs(8, {"service.py": "two\n"})
    with monkeypatch.context() as m:
        m.setattr(
            compose_editorial, "git",
            lambda *a: subprocess.CompletedProcess(a, 128, "", "fatal") if a[0] == "diff" else real(*a),
        )
        assert refusal(item) == "EDITORIAL-COMPOSE refused pr=8 reason=path"
    good = prs(10, {OTHER: "z\n"})
    with monkeypatch.context() as m:  # the diff of the result cannot be read
        m.setattr(
            compose_editorial, "git",
            lambda *a: subprocess.CompletedProcess(a, 128, "", "fatal") if a[0] == "diff" and a[-1] == "HEAD" else real(*a),
        )
        assert refusal(good) == "EDITORIAL-COMPOSE refused pr=10 reason=path"
    sha = git(prs.work, "rev-parse", "main")
    git(prs.work, "push", "-q", "origin", "main:refs/pull/9/head")
    assert refusal(f"9:{sha[:12]}") == "EDITORIAL-COMPOSE refused pr=9 reason=path"


def test_compose_a_head_that_does_not_match_is_refused(prs):
    good = prs(4, {ARTICLE: "a\nb\nc\nd\n"})
    assert refusal(good[:-1] + ("0" if good[-1] != "0" else "1")) == "EDITORIAL-COMPOSE refused pr=4 reason=bad-head"
    assert refusal("99:" + good.split(":")[1]) == "EDITORIAL-COMPOSE refused pr=99 reason=bad-head"


@pytest.mark.parametrize(
    "heads",
    ["12:abc", "12:ABCDEF012345", "12:abcdef01234g", "x:abcdef012345", "12:abcdef0123456", " 12:abcdef012345",
     "12:abcdef012345 ", "12:abcdef012345  13:abcdef012345", "12:abcdef012345\n", "12:abcdef012345,13:abcdef012345",
     "12:abcdef012345 12:abcdef012345", " ".join(f"{i}:abcdef012345" for i in range(1, 14)), "$(id):abcdef012345"],
)
def test_compose_a_malformed_list_is_refused_before_any_use(prs, heads):
    out = refusal(heads)
    assert re.fullmatch(r"EDITORIAL-COMPOSE refused pr=\d+ reason=bad-head", out), out


def test_compose_twelve_items_are_well_formed():
    assert compose_editorial.HEADS.fullmatch(" ".join(f"{i}:abcdef012345" for i in range(1, 13)))
    assert not compose_editorial.HEADS.fullmatch(" ".join(f"{i}:abcdef012345" for i in range(1, 14)))


def test_compose_script_prints_one_line_and_fails(prs):
    out = subprocess.run(
        [sys.executable, "-I", str(Path(compose_editorial.__file__)), ],
        env={"PATH": os.environ["PATH"], "HEADS": "5:abcdef012345"},
        capture_output=True,
        text=True,
    )
    assert out.returncode == 1 and out.stdout == "EDITORIAL-COMPOSE refused pr=5 reason=bad-head\n"


def test_the_removal_list_is_the_one_every_removal_step_repeats():
    jobs = workflow("tests.yml")
    for name in BLIND_JOBS:
        (line,) = commands(step(jobs[name], BLIND)["run"])
        assert shlex.split(line)[3:] == LIST, name
    assert "apps/mouth/src/data/prime-zones.json" in LIST and len(LIST) == 7


def _judge_edit(edit):
    return lambda jobs: edit(jobs["e2e-tests"]["steps"])


@pytest.mark.parametrize(
    "edit",
    [
        lambda st: st.remove(next(s for s in st if s.get("name") == COMPOSE_STEP["name"])),
        lambda st: next(s for s in st if s.get("name") == COMPOSE_STEP["name"]).update(name="Prepare source"),
        lambda st: next(s for s in st if s.get("name") == COMPOSE_STEP["name"]).update(
            run="python3 -I scripts/ci/compose_editorial.py || true"
        ),
        lambda st: next(s for s in st if s.get("name") == COMPOSE_STEP["name"]).update(
            env={"HEADS": "${{ github.event.inputs.heads }}"}
        ),
        lambda st: next(s for s in st if s.get("name") == COMPOSE_STEP["name"]).update(**{"if": "${{ always() }}"}),
        lambda st: st.insert(
            [is_checkout(s) for s in st].index(True) + 1, {"name": "Cache", "uses": "actions/cache@v6"}
        ),
        lambda st: st.append(dict(COMPOSE_STEP, name="Compose again")),
        lambda st: st.insert(0, st.pop([is_checkout(s) for s in st].index(True))),
    ],
)
def test_a_compose_step_that_is_not_exact_or_not_right_after_checkout_is_red(edit):
    assert any("e2e-tests" in p for p in mutated(_judge_edit(edit)))


def test_the_checkout_in_another_case_still_needs_the_compose_step():
    def edit(jobs):
        for s in jobs["repo-scanners"]["steps"]:
            if is_checkout(s):
                s["uses"] = "Actions/Checkout@v7"
        jobs["repo-scanners"]["steps"].pop(1)

    assert any("repo-scanners" in p for p in mutated(edit))


def test_a_job_that_is_only_a_call_is_red():
    def edit(jobs):
        jobs["hidden"] = {"uses": "./.github/workflows/other.yml"}

    assert any(p.startswith("hidden:") for p in mutated(edit))


def test_compose_the_same_pr_twice_is_refused(prs):
    one = prs(1, {ARTICLE: "a\nb\nc\nd\n"})
    assert refusal(f"{one} {one}") == "EDITORIAL-COMPOSE refused pr=1 reason=bad-head"


def test_the_scanners_have_the_editorial_files_on_disk():
    """This file runs in repo-scanners, a job that judges articles: they must be there."""
    removal = commands(step(workflow("tests.yml")["backend-shard"], REMOVE)["run"])
    paths = [w for line in removal for w in line.split() if w.startswith("apps/")]
    assert len(paths) == 7
    assert [p for p in paths if not (ROOT / p).exists()] == []
    assert any((ROOT / "apps/mouth/src/content/articles").rglob("*.mdx"))


def test_two_rows_with_the_same_name_in_the_result_are_red(tmp_path):
    for i, (name, _) in enumerate(GOOD_JOBS):
        assert verdict_rc(tmp_path, GOOD_JOBS + [GOOD_JOBS[i]]) == 1, name


# ---- what an editorial change is: a place and a kind ----
NEWS, EDITORIAL_DIR = "apps/mouth/public/static/news", "apps/mouth/public/static/editorial"
ARTICLES, DAILY, PRIME = (f"apps/mouth/{p}" for p in ("src/content/articles", "src/content/daily-editorial", "public/data/prime"))
HOMEPAGE, ZONES = "apps/mouth/src/content/homepage-layout.json", "apps/mouth/src/data/prime-zones.json"
EDITORIAL = [
    ARTICLE, f"{ARTICLES}/a/b/c.fr.mdx", f"{NEWS}/a/b.png", f"{NEWS}/c.jpeg", COVER, f"{EDITORIAL_DIR}/2026-12-15.jpg",
    HOMEPAGE, ZONES, f"{DAILY}/latest.json", f"{DAILY}/2026-12-14.json", f"{PRIME}/zones-0123456789abcdef.json",
]
NOT_EDITORIAL = [
    f"{NEWS}/x.py", f"{NEWS}/x.svg", f"{NEWS}/x.html", f"{NEWS}/x.js", f"{NEWS}/x.mdx", f"{NEWS}/x.JPG", f"{NEWS}/.gitattributes",
    TEST_TS, f"{ARTICLES}/x.MDX", f"{ARTICLES}/x.Mdx", f"{ARTICLES}/noext", f"{ARTICLES}/x.json", f"{ARTICLES}/CLAUDE.md",
    f"{ARTICLES}/x.jpg", f"{ARTICLES}/a/.git/x.mdx", f"{ARTICLES}/.gitattributes", "apps/mouth/src/content/articles-x/a.mdx",
    HOMEPAGE + ".mdx", ZONES + ".jpg", ARTICLES, f"{DAILY}/package.json", f"{DAILY}/2026-12-14.jpg", f"{DAILY}/a/latest.json",
    f"{PRIME}/zones-xyz.json", f"{PRIME}/zones-0123456789abcdef.json.py", f"{PRIME}/a/zones-0123456789abcdef.json",
]


def test_a_path_is_editorial_only_as_a_place_and_a_kind():
    assert [p for p in EDITORIAL if not compose_editorial.allowed(p, LIST)] == []
    assert [p for p in NOT_EDITORIAL if compose_editorial.allowed(p, LIST)] == []


def test_the_kinds_and_the_places_are_one_list():
    assert set(compose_editorial.KINDS) == set(LIST)
    assert all(p.startswith("apps/mouth/") for p in LIST)


def test_a_list_and_kinds_that_differ_stop_the_script_without_a_refusal(prs):
    for listed in (LIST + ["apps/mouth/public/static/other"], LIST[:-1]):
        with pytest.raises(RuntimeError, match="places and kinds differ"):
            compose_editorial.compose("", listed)


def test_a_listed_place_missing_from_main_stops_the_script_without_a_refusal(prs):
    commit(prs.work, {PLACE_FILE[EDITORIAL_DIR]: None})
    with pytest.raises(RuntimeError, match="missing from main: " + EDITORIAL_DIR):
        compose_editorial.compose("", LIST)
    out = subprocess.run(
        [sys.executable, "-I", str(Path(compose_editorial.__file__))],
        env={"PATH": os.environ["PATH"], "HEADS": ""}, capture_output=True, text=True, cwd=prs.work, check=False,
    )
    assert out.returncode != 0 and "refused" not in out.stdout and "listed place is missing" in out.stderr


@pytest.mark.parametrize(
    "files",
    [
        {f"{NEWS}/x.py": "x"}, {f"{NEWS}/x.svg": "x"}, {f"{NEWS}/x.html": "x"}, {f"{NEWS}/x.js": "x"}, {f"{NEWS}/x.mdx": "x"},
        {TEST_TS: "changed\n"}, {TEST_TS: None}, {f"{ARTICLES}/tax/new.test.ts": "x"},
        {f"{ARTICLES}/x.MDX": "x"}, {f"{ARTICLES}/noext": "x"}, {f"{ARTICLES}/x.json": "{}"}, {f"{ARTICLES}/CLAUDE.md": "x"},
        {f"{ARTICLES}/x.jpg": "x"}, {f"{DAILY}/package.json": "{}"}, {HOMEPAGE + ".mdx": "x"},
    ],
)
def test_compose_a_wrong_kind_in_a_listed_place_is_refused(prs, files):
    assert refusal(prs(7, files)) == "EDITORIAL-COMPOSE refused pr=7 reason=path"


def test_compose_a_submodule_is_refused(prs):
    git(prs.work, "checkout", "-q", "-b", "sub", "main")
    git(prs.work, "update-index", "--add", "--cacheinfo", f"160000,{git(prs.work, 'rev-parse', 'HEAD')},{ARTICLES}/sub.mdx")
    git(prs.work, "-c", "user.name=f", "-c", "user.email=f@example.invalid", "commit", "-qm", "sub")
    sha = git(prs.work, "rev-parse", "HEAD")
    git(prs.work, "push", "-q", "origin", "HEAD:refs/pull/5/head")
    git(prs.work, "checkout", "-q", "main")
    assert refusal(f"5:{sha[:12]}") == "EDITORIAL-COMPOSE refused pr=5 reason=path"


def test_compose_a_head_with_no_common_ancestor_is_refused(prs):
    git(prs.work, "checkout", "-q", "--orphan", "alone")
    sha = commit(prs.work, {OTHER: "y\n"})
    git(prs.work, "push", "-q", "origin", "HEAD:refs/pull/6/head")
    git(prs.work, "checkout", "-q", "-f", "main")
    assert refusal(f"6:{sha[:12]}") == "EDITORIAL-COMPOSE refused pr=6 reason=bad-head"


@pytest.mark.parametrize(
    "files",
    [
        {ARTICLE: "a\nb\nc\nd\n"},
        {OTHER.replace(".mdx", ".fr.mdx"): "x", OTHER.replace(".mdx", ".id.mdx"): "x", COVER: "cover", f"{NEWS}/n/other.png": "x"},
        {ZONES: "{}", f"{PRIME}/zones-fedcba9876543210.json": "{}", HOMEPAGE: "{}"},
        {f"{DAILY}/2026-12-16.json": "{}", f"{DAILY}/latest.json": "{}", f"{EDITORIAL_DIR}/2026-12-16.jpg": "x"},
        {OTHER: None},
    ],
)
def test_compose_editorial_changes_of_every_place_and_kind_are_merged(prs, files):
    assert compose_editorial.compose(prs(1, files), LIST) == 0
    for path, value in files.items():
        assert (prs.work / path).exists() == (value is not None)


def test_compose_twelve_heads_and_an_untouched_judge_among_the_articles(prs):
    items = " ".join(prs(i, {f"{NEWS}/n{i}.jpg": "x"}) for i in range(1, 13))
    assert compose_editorial.compose(items, LIST) == 0
    assert git(prs.work, "rev-list", "--count", "HEAD") == "13"
    assert (prs.work / TEST_TS).read_text() == "t\n"


# ---- what a verdict leaves out, each row proved ----
def sample_paths(suffix):
    """Paths with this suffix in every place, at the top and one level down."""
    return [f"{p}/{d}x{suffix}" for p in LIST for d in ("", "a/")]


def editorial_with(suffix):
    return any(compose_editorial.allowed(p, LIST) for p in sample_paths(suffix))


def globre(pattern):
    """A GitHub `paths:` pattern as a regular expression: `**` crosses directories, `*` does not."""
    return re.compile(re.sub(r"\\\*\\\*|\\\*", lambda m: ".*" if m.group() == "\\*\\*" else "[^/]*", re.escape(pattern)))


def matches(patterns, path):
    return any(globre(p).fullmatch(path) for p in patterns)


def on(name):
    doc = yaml.safe_load((WORKFLOWS / name).read_text())
    return doc.get("on") or doc.get(True)


@pytest.mark.parametrize(
    ("name", "patterns", "control"),
    [
        ("lint-garuda-environment-values.yml", on("lint-garuda-environment-values.yml")["pull_request"]["paths"], "apps/backend-rag/backend/db/migrations_v2/001_x.sql"),
        ("lint-migration-numbers.yml", on("lint-migration-numbers.yml")["pull_request"]["paths"], "apps/backend-rag/backend/db/migrations_v2/001_x.sql"),
        ("merah-putih-day-contrast.yml", on("merah-putih-day-contrast.yml")["push"]["paths"], "apps/mouth/src/components/Banner.tsx"),
    ],
)
def test_a_path_filter_that_a_verdict_leaves_out_meets_no_editorial_path(name, patterns, control):
    assert patterns and matches(patterns, control)
    assert [p for p in EDITORIAL if matches(patterns, p)] == []
    assert not matches(patterns, "apps/mouth/src/content/articles/x.mdx") and matches(["apps/mouth/src/**"], ARTICLE)


def test_the_contrast_guard_reads_its_push_paths_for_a_pull_request_too():
    assert not (on("merah-putih-day-contrast.yml")["pull_request"] or {}).get("paths")
    steps = yaml.safe_load((WORKFLOWS / "merah-putih-day-contrast.yml").read_text())["jobs"]["contrast-guard"]["steps"]
    assert "push.paths" in step({"steps": steps}, "Did a guarded surface change?")["run"]


def test_actionlint_reads_workflow_files_and_no_place_is_under_dot_github():
    steps = yaml.safe_load((WORKFLOWS / "actionlint.yml").read_text())["jobs"]["lint"]["steps"]
    text = " ".join(str(s.get("run", "")) for s in steps)
    assert "./actionlint" in text and "apps/" not in text
    assert ".github/workflows" in (ROOT / "scripts/lint_workflow_timeout_floor.py").read_text()
    assert "apps/" not in (ROOT / "scripts/lint_workflow_timeout_floor.py").read_text().replace("apps/*/", "")
    assert not any(p.startswith(".github/") for p in LIST)
    assert any(p.startswith(".github/") for p in LIST + [".github/workflows/x.yml"])  # the control: it would be seen


def test_the_perimeter_steps_a_verdict_leaves_out_read_only_code_suffixes():
    import check_mouth_workspace_deps as deps

    assert deps.CODE_SUFFIXES >= {".ts", ".tsx", ".js", ".mjs"}
    assert [s for s in sorted(deps.CODE_SUFFIXES | {".test.ts", ".d.ts"}) if editorial_with(s)] == []
    assert editorial_with(".mdx") and editorial_with(".jpg")
    steps = yaml.safe_load((WORKFLOWS / "perimeter-check.yml").read_text())["jobs"]["perimeter"]["steps"]
    assert [s["run"].strip() for s in steps if re.search(r"scripts/ci/perimeter_check\.py", str(s.get("run")))] == ["python3 scripts/ci/perimeter_check.py"]
    assert sum("check_mouth_workspace_deps.py" in str(s.get("run")) for s in steps) == 1


# catE: the steps are picked by their `run` text, because several of their names are cut to "catE" by YAML readers.
CATE = yaml.safe_load((WORKFLOWS / "catE-sovereignty-lint.yml").read_text())["jobs"]["catE-sovereignty-lint"]["steps"]
GREP = re.compile(r"HITS(?:_ALL)?=\$\((grep -rnE .*?\|\| true)\)", re.S)
FORBIDDEN = "\n".join(
    [
        "Anthropic" + "(api_key='x')",
        "export ANTHROPIC" + "_API_KEY=abc",
        "Anthropic" + "Bedrock(",
        "os.getenv('CLAUDE_CODE" + "_OAUTH_TOKEN')",
    ]
)


COMMENTED = "".join(f"# {line}\n" for line in FORBIDDEN.splitlines())


def cate_greps():
    return [m.group(0) for s in CATE for m in GREP.finditer(s.get("run", ""))]


def run_grep(command, tree):
    script = f'set -uo pipefail; {command}; printf %s "${{HITS:-}}${{HITS_ALL:-}}"'
    return subprocess.run(["bash", "-c", script], cwd=tree, capture_output=True, text=True, check=False).stdout


def grep_reads(command):
    suffixes = re.findall(r"--include='\*(\.\w+)'", command)
    return suffixes, "apps/backend-rag" if "apps/backend-rag" in command else "."


def test_the_catE_greps_read_no_editorial_path(tmp_path):
    greps = cate_greps()
    assert len(greps) == 4
    tree = tmp_path / "tree"
    for path in EDITORIAL:
        (tree / path).parent.mkdir(parents=True, exist_ok=True)
        (tree / path).write_text(FORBIDDEN)
    assert [run_grep(g, tree) for g in greps] == [""] * 4
    for i, command in enumerate(greps):
        suffixes, where = grep_reads(command)
        assert suffixes and {s for s in suffixes} <= {".py", ".sh", ".yml", ".yaml"}
        for suffix in suffixes:  # the control: the same text in the suffix and the directory this grep reads is seen
            control = tmp_path / f"control{i}{suffix}"
            (control / where).mkdir(parents=True)
            (control / where / f"ctl{suffix}").write_text(FORBIDDEN)
            assert run_grep(command, control) != "", (i, suffix)
    assert grep_reads(greps[3]) == ([".py"], "apps/backend-rag")


def test_the_two_catE_lints_of_changed_files_read_no_editorial_path(tmp_path):
    runs = [s.get("run", "") for s in CATE]
    assert sum("python3 scripts/lint_paid_llm_entity.py" in r for r in runs) == 1
    assert sum("python3 scripts/lint/lint_ban_prose.py" in r for r in runs) == 1
    tree = tmp_path / "tree"
    for path in EDITORIAL + [f"{ARTICLES}/ctl.mdx"]:
        (tree / path).parent.mkdir(parents=True, exist_ok=True)
        (tree / path).write_text(COMMENTED)
    (tree / "ctl.py").write_text(COMMENTED)
    env = {"PATH": os.environ["PATH"]}

    def lints(files):
        (tree / "list.txt").write_text("\n".join(files) + "\n")
        a = subprocess.run([sys.executable, str(ROOT / "scripts/lint_paid_llm_entity.py"), *files], cwd=tree, env=env, capture_output=True, text=True)
        b = subprocess.run([sys.executable, str(ROOT / "scripts/lint/lint_ban_prose.py"), "--files-from", "list.txt"], cwd=tree, env=env, capture_output=True, text=True)
        return a.returncode, b.returncode

    assert lints(EDITORIAL) == (0, 0)
    assert lints(["ctl.py"]) == (1, 1)


def test_the_catE_fixed_targets_and_suites_read_no_editorial_path():
    fixed = [s for s in CATE if "grep -rnE" not in s.get("run", "") and "lint_" not in s.get("run", "")]
    code = "\n".join(l for s in CATE for l in s.get("run", "").splitlines() if not l.strip().startswith("#"))
    assert fixed and "apps/mouth" not in code
    law5 = next(s for s in CATE if "wr3_lint_autonomous_publish.py" in s.get("run", ""))
    assert [c for c in commands(law5["run"]) if c.startswith("python3")] == ["python3 scripts/lint/wr3_lint_autonomous_publish.py"]
    env = next(s for s in CATE if "-name '.env'" in s.get("run", ""))
    assert "find apps -maxdepth 2 " in env["run"] and all(len(p.split("/")) - 1 > 2 for p in LIST)
    assert len([s for s in CATE if "scripts/tests/" in s.get("run", "")]) >= 2


def overlaps(target, place):
    target = target.rstrip("/")
    return place == target or place.startswith(target + "/") or target.startswith(place + "/")


def security_targets():
    jobs = yaml.safe_load((WORKFLOWS / "security.yml").read_text())["jobs"]

    def text(job):
        return " ".join(str(s.get("run", "")) + str(s.get("with", "")) for s in jobs[job]["steps"])

    targets = re.findall(r"bandit -r (\S+)", text("bandit")) + re.findall(r"--file=(\S+)", text("snyk-python"))
    targets += re.findall(r"--file (\S+)", text("safety"))
    (dockerfile,) = re.findall(r"-f (\S+)", text("snyk-docker"))
    sources = []
    for line in (ROOT / dockerfile).read_text().splitlines():
        words = line.split()
        if words[:1] == ["COPY"] and not any(w.startswith("--from") for w in words):
            sources += [w for w in words[1:-1] if not w.startswith("--")]
    return targets, sources, jobs


def reads_the_codeql_result(steps):
    return any("run" in s or not str(s.get("uses", "")).startswith("actions/upload-artifact@") for s in steps)


def test_the_security_targets_and_the_image_sources_are_outside_the_places():
    targets, sources, jobs = security_targets()
    assert len(targets) == 3 and len(sources) >= 5
    assert [(t, p) for t in targets + sources for p in LIST if overlaps(t, p)] == []
    assert overlaps("apps/mouth", ARTICLES) and overlaps(f"{ARTICLES}/a", ARTICLES)  # the control: it would be seen
    steps = jobs["codeql"]["steps"]
    after = steps[[str(s.get("uses", "")).startswith("github/codeql-action/analyze@") for s in steps].index(True) + 1 :]
    assert after and not reads_the_codeql_result(after)
    assert reads_the_codeql_result(after + [{"run": "cat codeql-results/python.sarif"}])
