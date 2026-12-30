"""Exercise the release gate on isolated copies, including the actual Node hook."""

import json
import runpy
import subprocess
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
PROJECT = runpy.run_path(str(HERE / "generate-source-windows.py"))
MOUTH = PROJECT["MOUTH"]
TABLE = PROJECT["TABLE"]
REVIEWED = PROJECT["REVIEWED"]
HOOK = HERE / "assert-source-windows.mjs"


class SourceWindowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def test_half_open_periods_across_inclusive_source_window(self):
        start = datetime(2026, 1, 1, tzinfo=UTC)
        tick = timedelta(microseconds=1)
        through = start + 3 * tick
        for left in range(-2, 6):
            for right in [None, *range(left + 1, 7)]:
                with self.subTest(left=left, right=right):
                    period = SimpleNamespace(
                        from_=start + left * tick,
                        to=None if right is None else start + right * tick,
                    )
                    active = {
                        left <= moment and (right is None or moment < right)
                        for moment in range(4)
                    }
                    self.assertEqual(
                        PROJECT["changes_during"](period, start, through),
                        len(active) > 1,
                    )

    def test_release_history(self):
        rows = json.loads(TABLE.read_bytes())
        self.assertEqual(
            [r["sequence"] for r in rows], list(range(38, max(REVIEWED) + 1))
        )
        for row in rows:
            self.assertLess(row["from"], row["through"])
        self.assertEqual(TABLE.read_bytes(), PROJECT["generate"]())

    def test_new_and_missing_envelopes(self):
        from backend.scripts.visa_engine import gold_replay_driver as driver

        def filename(n):
            return f"rulepack-prod-{n:03}.signed.json"

        for seq in REVIEWED:
            name = filename(seq)
            (self.root / name).write_bytes((driver.PACKS_DIR / name).read_bytes())
        with patch.object(driver, "PACKS_DIR", self.root):
            generate = PROJECT["generate"]
            self.assertEqual(generate(), TABLE.read_bytes())
            new = self.root / filename(max(REVIEWED) + 1)
            new.touch()
            with self.assertRaisesRegex(ValueError, "missing from reviewed"):
                generate()
            new.unlink()
            (self.root / filename(max(REVIEWED))).unlink()
            with self.assertRaisesRegex(ValueError, "Expected a regular"):
                generate()

    def test_web_release(self):
        def copy(path):
            target = self.root / path.relative_to(MOUTH)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
            return target

        table = copy(TABLE)
        script = copy(HOOK)
        package = copy(MOUTH / "package.json")
        copy(MOUTH / "vercel.json")

        def run(*options):
            return subprocess.run(
                ["node", str(script), *options],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )

        for args in ((), ("--ci",)):
            result = run(*args)
            self.assertEqual(result.returncode, 0, result.stderr)
        table.write_bytes(TABLE.read_bytes() + b"\n")
        for args in ((), ("--ci",)):
            result = run(*args)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unreviewed Visa Oracle source windows", result.stderr)
        copy(TABLE)
        config = json.loads(package.read_bytes())
        config["scripts"]["build"] = "next build"
        package.write_text(json.dumps(config), encoding="utf-8")
        result = run("--ci")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Verify the Visa Oracle source windows", result.stderr)


if __name__ == "__main__":
    unittest.main()
