"""The Fly deploy retry greps for flyctl's own error text, so flyctl is pinned and the grep must match the depot
failures and stay silent on everything else in a whole flyctl log (the real grep runs over the teed log, banner included).

Samples and where they come from:
- DEPOT_HANDSHAKE: verbatim from run 47923464986, attempt 1.
- DEPOT_RELEASE: the 2026-08-31 depot incidents of the predecessor repository (text recorded in fly-deploy.yml).
- RELEASE_FAILURE_LOG: lines from run 47534054404 (a release-command failure, built through Depot), machine id invented.
- HEALTHY_LOG: lines from run 47944012982 (a successful Depot build).
- BROKEN_DOCKERFILE: synthetic, modelled on BuildKit's "failed to solve" text.
- PUSH_502 and PUSH_502_RECOVERED: verbatim from run 51926048643, attempt 1, with the digests and ids shortened.

This test checks the pin and the grep against those stored lines. It cannot see a flyctl rewording: when bumping the
pin, read the producer at the new tag (in v0.5.28: internal/build/imgsrc/depot.go, errors.Wrap(buildErr,
"connecting to Depot builder")) and update PINNED here."""
import os
import re
import subprocess
from pathlib import Path

import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "fly-deploy.yml"
PINNED = "0.5.28"
SETUP = "superfly/flyctl-actions/setup-flyctl@"
RETRY_GREP = re.compile(r'if grep -Eiq "([^"]+)" fly-deploy\.log && \[ "\$attempt" -lt 3 \]; then\n\s+echo "::warning::Fly depot')

DEPOT_HANDSHAKE = (
    "Error: failed to fetch an image or build from source: error building: connecting to Depot builder: "
    "timed out connecting to machine: context deadline exceeded: failed to list workers: Unavailable: "
    'connection error: desc = "transport: authentication handshake failed: EOF"'
)
DEPOT_RELEASE = "error releasing builder: deadline_exceeded"
BROKEN_DOCKERFILE = "Error: failed to fetch an image or build from source: error building: failed to solve: process did not complete"
BANNER = "Waiting for depot builder..."
HEALTHY_LOG = "\n".join(
    ["Fly deploy attempt 1/3", "==> Verifying app config", "--> Verified app config", "==> Building image", BANNER,
     "==> Building image with Depot", "--> build:  ()", "#1 [internal] load build definition from Dockerfile", "#1 DONE 1.1s"]
)
RELEASE_FAILURE_LOG = "\n".join(
    [HEALTHY_LOG, "Starting init (commit: 66451545)...", "apply-all failed: MigrationError reason=duplicate_migration_numbers",
     "Failed: machine e8207e3b37e758 exited with non-zero status of 1",
     "Error: release command failed - aborting deployment. machine e8207e3b37e758 exited with non-zero status of 1"]
)

PUSH_URL = "http://_api.internal:5000/v2/nuzantara-rag/blobs/uploads/4670e9af?digest=sha256%3A6faf1d1b&ns=registry.fly.io"
PUSH_502_RECOVERED = (
    f'#40 80.60 error: failed commit on ref "layer-sha256:6faf1d1b": unexpected status from PUT request to {PUSH_URL}: '
    "502 Bad Gateway\n#40 80.60 retrying in 1s"
)
PUSH_502 = (
    "Error: failed to fetch an image or build from source: error building: failed to solve: failed to push "
    'registry.fly.io/nuzantara-rag:deployment-01MART1M: failed commit on ref "layer-sha256:6faf1d1b": '
    f"unexpected status from PUT request to {PUSH_URL}: 502 Bad Gateway"
)


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def retry_pattern() -> str:
    m = RETRY_GREP.search(WORKFLOW.read_text())
    assert m, "the depot retry grep moved or changed shape: update this test with it"
    return m.group(1)


def grep_matches(pattern: str, text: str) -> bool:
    return subprocess.run(["grep", "-Eiq", pattern], input=text, text=True).returncode == 0


def test_every_setup_flyctl_step_is_pinned():
    steps = [s for j in workflow()["jobs"].values() for s in j["steps"] if str(s.get("uses", "")).startswith(SETUP)]
    assert len(steps) == 4
    assert [str(s.get("with", {}).get("version")) for s in steps] == [PINNED] * 4


def test_retry_grep_matches_the_depot_failures():
    pattern = retry_pattern()
    assert grep_matches(pattern, DEPOT_HANDSHAKE)
    assert grep_matches(pattern, DEPOT_RELEASE)
    assert grep_matches(pattern, HEALTHY_LOG + "\n" + DEPOT_HANDSHAKE)


def test_retry_grep_is_silent_on_the_routine_banner_and_non_depot_failures():
    pattern = retry_pattern()
    for text in (BANNER, "==> Building image with Depot", HEALTHY_LOG, RELEASE_FAILURE_LOG,
                 HEALTHY_LOG + "\n" + BROKEN_DOCKERFILE):
        assert not grep_matches(pattern, text), text


def run_deploy_step(tmp_path: Path, *logs: str) -> tuple[int, list[str], list[str]]:
    """Run the real step with a flyctl that fails once with each text of `logs` and then succeeds."""
    step = next(s for s in workflow()["jobs"]["deploy"]["steps"] if str(s.get("name", "")).startswith("Deploy (rolling"))
    for i, text in enumerate(logs, 1):
        (tmp_path / f"log{i}").write_text(text + "\n")
    stubs = {
        "flyctl": 'echo "$*" >> calls; n=$(wc -l < calls | tr -d " "); [ -f "log$n" ] || exit 0; cat "log$n"; exit 1',
        "sleep": 'echo "$1" >> sleeps',
    }
    for name, body in stubs.items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{body}\n")
        (tmp_path / name).chmod(0o755)
    script = step["run"].replace("${{ github.sha }}", "0" * 40)
    done = subprocess.run(["bash", "-e", "-o", "pipefail", "-c", script], cwd=tmp_path, capture_output=True, text=True, check=False,
                          env={**os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}"}, timeout=30)
    slept = (tmp_path / "sleeps").read_text().split() if (tmp_path / "sleeps").exists() else []
    return done.returncode, (tmp_path / "calls").read_text().splitlines(), slept


def test_a_502_on_the_image_push_is_tried_again_with_the_same_builder(tmp_path):
    code, calls, slept = run_deploy_step(tmp_path, HEALTHY_LOG + "\n" + PUSH_502_RECOVERED + "\n" + PUSH_502)
    assert (code, len(calls), slept) == (0, 2, ["60"])
    assert "--depot=false" not in calls[1]


def test_a_502_that_never_ends_stops_at_the_third_attempt(tmp_path):
    code, calls, slept = run_deploy_step(tmp_path, *[PUSH_502] * 3)
    assert (code, len(calls), slept) == (1, 3, ["60", "60"])


def test_other_failures_still_end_at_the_first_attempt(tmp_path):
    refused = PUSH_502.replace("502 Bad Gateway", "401 Unauthorized")
    for i, text in enumerate((HEALTHY_LOG + "\n" + BROKEN_DOCKERFILE, RELEASE_FAILURE_LOG + "\n" + PUSH_502_RECOVERED,
                              PUSH_502_RECOVERED + "\n" + refused)):
        (tmp_path / str(i)).mkdir()
        code, calls, slept = run_deploy_step(tmp_path / str(i), text)
        assert (code, len(calls), slept) == (1, 1, []), text


def test_a_depot_failure_still_moves_to_the_other_builder(tmp_path):
    code, calls, slept = run_deploy_step(tmp_path, DEPOT_HANDSHAKE)
    assert (code, len(calls), slept) == (0, 2, [])
    assert "--depot=false" in calls[1]
