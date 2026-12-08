"""The Fly deploy retry greps for flyctl's own error text, so flyctl must be pinned, and the strings it matches must
still match real log lines (copied from run 47923464986, attempt 1) and must not match a broken-Dockerfile failure.
Pinned version and matched strings are asserted together: bump the pin only with this test green."""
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
HEALTHY = "==> Building image with Depot"


def workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text())


def retry_pattern() -> str:
    m = RETRY_GREP.search(WORKFLOW.read_text())
    assert m, "the depot retry grep moved or changed shape: update this test with it"
    return m.group(1)


def grep_matches(pattern: str, line: str) -> bool:
    return subprocess.run(["grep", "-Eiq", pattern], input=line, text=True).returncode == 0


def test_every_setup_flyctl_step_is_pinned():
    steps = [s for j in workflow()["jobs"].values() for s in j["steps"] if str(s.get("uses", "")).startswith(SETUP)]
    assert len(steps) == 4
    assert [str(s.get("with", {}).get("version")) for s in steps] == [PINNED] * 4


def test_retry_grep_matches_the_real_depot_failures_only():
    pattern = retry_pattern()
    assert grep_matches(pattern, DEPOT_HANDSHAKE)
    assert grep_matches(pattern, DEPOT_RELEASE)
    assert not grep_matches(pattern, BROKEN_DOCKERFILE)
    assert not grep_matches(pattern, HEALTHY)
