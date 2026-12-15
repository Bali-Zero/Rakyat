#!/usr/bin/env python3
"""Compose the editorial verdict tree: the checked-out commit plus the heads of up to 12 editorial PRs.

Reads HEADS from the environment (never from the command line or an expression): empty, or up to 12 items
`<pr>:<12 hex>` separated by one space. Every item is validated before any use; each PR head is fetched from
`refs/pull/<pr>/head` and must start with the given hex; every path its diff touches must be under the removal
list (the one in the backend shard's step of tests.yml) or be that list's prime-zones file; the heads are merged
in the given order, and what each merge really changed is judged by the same rule, because a rename on main can
carry a PR's edit elsewhere. Every listed path must still be there: the blind jobs remove them all by name.
On a refusal it prints one line `EDITORIAL-COMPOSE refused pr=<n> reason=<why>` and exits 1.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

ITEM = r"[0-9]{1,7}:[0-9a-f]{12}"
HEADS = re.compile(rf"(?:{ITEM}(?: {ITEM}){{0,11}})?")
STEP = "- name: Remove the editorial files from the backend shard"
IDENT = ["-c", "user.name=editorial-verdict", "-c", "user.email=editorial-verdict@example.invalid", "-c", "commit.gpgsign=false"]


class Refused(Exception):
    def __init__(self, pr, reason):
        super().__init__(f"EDITORIAL-COMPOSE refused pr={pr} reason={reason}")


def removal_list(workflow: Path) -> list[str]:
    """The paths of the one `rm -r --` list, read from the shard's step (the list every removal step repeats)."""
    lines = workflow.read_text().splitlines()
    words: list[str] = []
    inside = False
    for line in lines[next(i for i, l in enumerate(lines) if l.strip() == STEP) :]:
        if inside and not line.strip():
            break
        if "rm -r --" in line:
            inside = True
        if inside:
            words += line.replace("rm -r --", "").replace("\\", "").split()
    assert words, "removal list not found"
    return words


def allowed(path: str, listed: list[str]) -> bool:
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in listed)


def git(*args: str) -> subprocess.CompletedProcess:
    # surrogateescape: a file name that is not UTF-8 is judged like any other, not a traceback
    return subprocess.run(["git", *args], capture_output=True, encoding="utf-8", errors="surrogateescape", check=False)


def editorial_only(old: str, new: str, listed: list[str]) -> int | None:
    """How many files differ between two commits, or None when one of them is not editorial content: outside the
    list, a link, a submodule or an executable file (any new mode but a plain file or a deletion), or a .git*
    file, which could change how the next head merges. A diff that cannot be read is None too."""
    diff = git("diff", "--no-renames", "--raw", "-z", old, new)
    if diff.returncode:
        return None
    fields = diff.stdout.split("\0")[:-1]
    modes, paths = {f.split()[1] for f in fields[::2]}, fields[1::2]
    if modes - {"100644", "000000"} or not all(allowed(p, listed) and "/.git" not in p for p in paths):
        return None
    return len(paths)


def compose(heads: str, listed: list[str], remote: str = "origin") -> int:
    if not HEADS.fullmatch(heads):
        number = re.match(r"[0-9]{1,7}(?=[: ]|$)", heads)
        raise Refused(number.group() if number else 0, "bad-head")
    items = [item.split(":") for item in heads.split()]
    if len({pr for pr, _ in items}) != len(items):
        raise Refused(items[0][0], "bad-head")
    if items and git("rev-parse", "--is-shallow-repository").stdout.strip() == "true":
        git("fetch", "--no-tags", "--unshallow", "--filter=blob:none", remote)
    for pr, hexa in items:
        if git("fetch", "--no-tags", "--filter=blob:none", remote, f"refs/pull/{pr}/head").returncode:
            raise Refused(pr, "bad-head")
        head = git("rev-parse", "FETCH_HEAD").stdout.strip()
        if not head.startswith(hexa):
            raise Refused(pr, "bad-head")
        base = git("merge-base", "HEAD", head).stdout.strip()
        if not base:
            raise Refused(pr, "bad-head")
        if not editorial_only(base, head, listed):  # an empty diff proves nothing
            raise Refused(pr, "path")
        before = git("rev-parse", "HEAD").stdout.strip()
        # A squash, like the real merge on GitHub: a commit that two PRs share must not become an ancestor here.
        # It asks for an identity although it writes no commit. Exit 1 is a conflict; anything else is git in
        # trouble, which says nothing about the PR.
        squash = git(*IDENT, "merge", "--squash", "-q", head)
        if squash.returncode == 1:
            git("reset", "--merge")
            raise Refused(pr, "conflict")
        if squash.returncode:
            raise RuntimeError(f"git merge failed: {squash.stderr.strip()}")
        if git(*IDENT, "commit", "--allow-empty", "-q", "-m", f"verdict: PR {pr}").returncode:
            raise RuntimeError("git commit failed")
        if editorial_only(before, "HEAD", listed) is None or git("ls-tree", "HEAD", "--", *listed).stdout.count("\n") != len(listed):
            raise Refused(pr, "path")
    print(f"EDITORIAL-COMPOSE ok merged={len(items)}")
    return 0


def main() -> int:
    root = Path(__file__).resolve().parents[2]
    try:
        return compose(os.environ.get("HEADS", ""), removal_list(root / ".github/workflows/tests.yml"))
    except Refused as refusal:
        print(refusal)
        return 1


if __name__ == "__main__":
    sys.exit(main())
