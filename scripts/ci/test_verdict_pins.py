"""A change to the CI asks: does an editorial verdict still say what the pull request's own run says?"""

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"

# Every workflow is in a verdict, left out of it, or does not start for a pull request (its own triggers say so: off_prs).
# IndexNow does start for one: the Vercel preview of a pull request is a deployment, and its job shows on that head, skipped.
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
NOT_FOR_A_PR = {"ci-image-mirror.yml", "fly-deploy.yml", "verifikator-live.yml"}

# An editorial verdict (editorial-verdict.yml) runs some checks again and leaves out the ones that read no article. That
# was proved for the CI of the day it was written. So the text of the CI is pinned: each job of a workflow that can start
# for a pull request, whether a verdict runs it, skips it or calls it blind, and "top" for all that a workflow says
# outside its jobs (triggers, env, defaults, permissions). Only the versions of actions and the time limits are free.
# However a change is written, it is red here until somebody has read it, answered the question and written the new value.
# Not seen from here: what a script, a local action or a test configuration called by these jobs does.
# The value comes first: a name like detect-secrets followed by a value reads as a password to the secrets scan.
PINS = {
    "actionlint.yml": {"02dc8cff": "top", "0a5dbd01": "lint"},
    "catE-sovereignty-lint.yml": {"f4a4834c": "top", "1c3754f0": "catE-sovereignty-lint"},
    "ci-image-mirror.yml": {"2f6a26c8": "top"},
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
        "fb45dda1": "top", "298afe95": "backend-static", "b0ee1548": "backend-shard",
        "d9ec553a": "backend-tests", "5f313e71": "frontend-tests", "1f3824b1": "npm-audit",
        "e71ba536": "packages-core-tests", "a7eebe68": "e2e-tests", "b3220e4c": "visa-oracle-fullstack-smoke",
        "185719d3": "repo-scanners", "039dd8d1": "test-summary",
    },
    "verifikator-live.yml": {"6349fbb9": "top"},
}


def value(part):
    return hashlib.sha256(json.dumps(part, sort_keys=True, default=str).encode()).hexdigest()[:8]


def parts(name, doc):
    """The pinned parts of a workflow, by name, as their values."""
    jobs = {} if name in NOT_FOR_A_PR else copy.deepcopy(doc["jobs"])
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


def off_prs(on):
    """Nothing that a pull request does can start it: not its pushes, not its preview deployment, not another workflow."""
    on = {on: None} if isinstance(on, str) else dict.fromkeys(on) if isinstance(on, list) else on
    return set(on) <= {"push", "schedule", "workflow_dispatch"} and ("push" not in on or (on["push"] or {}).get("branches") == ["main"])


@pytest.mark.parametrize("on", [{"push": {"branches": ["main"]}}, "schedule", ["workflow_dispatch", "schedule"]])
def test_a_workflow_of_main_is_off_pull_requests(on):
    assert off_prs(on)


@pytest.mark.parametrize("on", ["pull_request", ["push"], {"push": None}, {"push": {"branches": ["**"]}}, "workflow_call",
                                {"schedule": [], "merge_group": None}, {"deployment_status": None}])
def test_a_workflow_that_a_pull_request_can_start_is_not(on):
    assert not off_prs(on)


def test_every_workflow_is_decided(docs, tmp_path):
    assert undecided(docs) == []
    assert set(docs) - {"editorial-verdict.yml"} == JUDGED | OMITTED | NOT_FOR_A_PR
    for name in NOT_FOR_A_PR:
        assert off_prs(docs[name].get("on", docs[name].get(True))), name
    for name in ("a.yml", "b.yaml", "c.md"):
        (tmp_path / name).write_text("on: pull_request\n")
    assert [p.name for p in workflow_files(tmp_path)] == ["a.yml", "b.yaml"]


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
    "a blind job that reads articles in git": (
        "tests.yml backend-static", lambda d: add(d, "backend-static", run="git grep -q BROKEN HEAD -- apps/mouth/src/content/articles")
    ),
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
    "a job taken away": ("security.yml bandit", lambda d: d["security.yml"]["jobs"].pop("bandit")),
    "a workflow taken away": ("actionlint.yml", lambda d: d.pop("actionlint.yml")),
    "a workflow on every push": ("image.yaml", lambda d: d.update({"image.yaml": {True: "push", "jobs": {"image": IMAGE_JOB}}})),
}


@pytest.mark.parametrize("change", CHANGES)
def test_a_change_to_what_a_verdict_runs_or_leaves_out_is_undecided(docs, change):
    where, edit = CHANGES[change]
    edited = copy.deepcopy(docs)
    edit(edited)
    problems = [p for p in undecided(edited) if p not in undecided(docs)]
    assert problems and all(p.startswith(where) and "decide" in p for p in problems), problems


def test_action_versions_time_limits_and_deploy_jobs_ask_nothing(docs):
    edited = copy.deepcopy(docs)
    for doc in edited.values():
        for job in doc["jobs"].values():
            job["timeout-minutes"] = 7
            for st in job.get("steps", []):
                if "uses" in st:
                    st["uses"] = re.sub(r"@\S+", "@v99", st["uses"])
    add(edited, "deploy", "fly-deploy.yml")
    assert undecided(edited) == []
