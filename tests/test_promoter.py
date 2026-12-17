import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from promoter import assess_approval, compare, differences_by_value, main, read_json, snapshot, write_promotion

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
COMPARATOR = Path(os.environ.get(
    "CUTOVER_COMPARATOR", ROOT.parent / "network-cutover-regression-comparator/comparator.py"
))


class PromoterTests(unittest.TestCase):
    def args(self, case):
        return ["--baseline", str(EXAMPLES / "baseline"), "--candidate", str(EXAMPLES / case),
                "--comparator", str(COMPARATOR)]

    def test_approved_unexpected_and_stale_cases(self):
        for case, code, status in [("approved", 0, "promoted"),
                                   ("unexpected", 1, "blocked"), ("stale", 1, "blocked")]:
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                output = Path(directory) / "promotion"
                args = ["promote", *self.args(case), "--approval", str(EXAMPLES / "approval.json"),
                        "--output", str(output)]
                result = subprocess.run([sys.executable, str(ROOT / "promoter.py"), *args],
                                        capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, code, result.stderr)
                verdict = json.loads(result.stdout)
                self.assertEqual(verdict["status"], status)
                if case == "approved":
                    for baseline in (EXAMPLES / case).glob("*.json"):
                        self.assertEqual((output / "baseline" / baseline.name).read_bytes(), baseline.read_bytes())
                    receipt = (output / "receipt.md").read_text()
                    self.assertIn("**PROMOTED**", receipt)
                    self.assertIn("Two-site retry", receipt)
                    self.assertIn(verdict["baseline_sha256"], receipt)
                    self.assertIn(verdict["candidate_sha256"], receipt)
                else:
                    self.assertFalse(output.exists())
                    unexpected, = verdict["unexpected_differences"]
                    if case == "unexpected":
                        self.assertEqual((unexpected["before"], unexpected["after"]), (0, -60))
                        self.assertEqual(verdict["unused_approvals"], [])
                    else:
                        self.assertEqual(unexpected["after"], "Two-site migration")
                        self.assertEqual(verdict["unused_approvals"][0]["after"], "Two-site retry")
