"""Observe a narrow PR cohort while the entire suite still runs.

Only new or edited non-executable articles and covers qualify. A shadow label
never authorizes skipping a test, merging content or publishing an article.
A future selector must retain backend consumers of article content and compare
its proposed coverage with the full run before any change to job execution.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path

ENTITY = re.compile(
    rb"apps/mouth/(?:src/content/articles/[a-z0-9_-]+/[a-z0-9_-]+(?:\.[a-z]{2})?\.mdx"
    rb"|public/static/news/[a-z0-9_-]+\.(?:jpg|jpeg|webp|png))"
)


def classify(pr: dict) -> str:
    """Use the PR merge base and retain both sides of any rename."""
    try:
        base, head = pr["base"], pr["head"]
        if (
            base["ref"] != "main"
            or not base["repo"]["id"]
            or base["repo"]["id"] != head["repo"]["id"]
        ):
            return "full"
        if not all(re.fullmatch("[0-9a-f]{40}", end["sha"]) for end in (base, head)):
            return "full"
        bases = subprocess.check_output(
            ["git", "merge-base", "--all", base["sha"], head["sha"]], timeout=10
        ).splitlines()
        if len(bases) != 1:
            return "full"
        raw = subprocess.check_output(
            [
                "git",
                "diff",
                "--raw",
                "-z",
                "--no-renames",
                "--no-ext-diff",
                "--ignore-submodules=none",
                bases[0].decode("ascii"),
                head["sha"],
                "--",
            ],
            timeout=10,
        )
        fields = raw.split(b"\0")
        if not raw or fields.pop() or len(fields) != 2 * pr["changed_files"]:
            return "full"
        for meta, path in zip(fields[::2], fields[1::2], strict=True):
            old, new, _, _, status = meta.split()
            if new != b"100644" or (old, status) not in (
                (b":000000", b"A"),
                (b":100644", b"M"),
            ):
                return "full"
            if not ENTITY.fullmatch(path):
                return "full"
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        return "full"
    return "editorial-candidate"


if __name__ == "__main__":
    scope = "full"
    if os.environ.get("GITHUB_EVENT_NAME") == "pull_request":
        try:
            event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
            scope = classify(event["pull_request"])
        except (KeyError, TypeError, ValueError, OSError):
            pass
    print(f"scope={scope}")
