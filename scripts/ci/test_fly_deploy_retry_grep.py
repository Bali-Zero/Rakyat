"""The Fly deploy retry greps for flyctl's own error text, so flyctl is pinned and the grep must match the depot
failures and stay silent on everything else in a whole flyctl log (the real grep runs over the teed log, banner included).

Samples and where they come from:
- DEPOT_HANDSHAKE: verbatim from run 47923464986, attempt 1.
- DEPOT_RELEASE: the 2026-08-31 depot incidents of the predecessor repository (text recorded in fly-deploy.yml).
- RELEASE_FAILURE_LOG: lines from run 47534054404 (a release-command failure, built through Depot), machine id invented.
- HEALTHY_LOG: lines from run 47944012982 (a successful Depot build).
- BROKEN_DOCKERFILE: synthetic, modelled on BuildKit's "failed to solve" text.

This test checks the pin and the grep against those stored lines. It cannot see a flyctl rewording: when bumping the
pin, read the producer at the new tag (in v0.5.28: internal/build/imgsrc/depot.go, errors.Wrap(buildErr,
"connecting to Depot builder")) and update PINNED here."""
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
