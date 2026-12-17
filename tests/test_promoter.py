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

    def test_cli_promotes_only_approved_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            for case, expected in [("approved", 0), ("unexpected", 1)]:
                output = Path(directory) / case
                args = ["promote", *self.args(case), "--approval", str(EXAMPLES / "approval.json"),
                        "--output", str(output)]
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main(args), expected)
                self.assertEqual(output.exists(), expected == 0)
                self.assertEqual(json.loads(out.getvalue())["status"], "blocked" if expected else "promoted")

    def test_draft_and_revision_validation(self):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(["draft", *self.args("approved")]), 0)
        approval = json.loads(out.getvalue())
        self.assertEqual(approval["reviewer"], "")
        with self.assertRaisesRegex(ValueError, "reviewer"):
            assess_approval(approval, approval["baseline_sha256"], "candidate", {})
        approval["reviewer"] = "Reviewer"
        actual = differences_by_value(approval["differences"])
        stale = assess_approval(approval, "new baseline hash", "candidate", actual)
        self.assertEqual(stale["status"], "blocked")
        self.assertTrue(stale["stale_baseline"])

    def test_file_level_approval_and_no_value_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline, candidate = root / "original", root / "candidate"
            shutil.copytree(EXAMPLES / "baseline", baseline)
            shutil.copytree(baseline, candidate)
            (candidate / "guide.md").write_text("ignored")
            before = snapshot(baseline, root / "before")
            after = snapshot(candidate, root / "after")
            self.assertEqual(before, after)
            for index, changes in enumerate([[], [{"file": "new.json", "kind": "added_report"}]]):
                with self.subTest(changes=changes):
                    approval = {"reviewer": "Reviewer", "baseline_sha256": before, "differences": changes}
                    report = assess_approval(approval, before, after, differences_by_value(changes))
                    output = root / f"export-{index}"
                    write_promotion(root / "after", output, report)
                    self.assertFalse((output / "baseline" / "guide.md").exists())
                    text = (output / "receipt.md").read_text()
                    self.assertIn("added report" if changes else "No value changes.", text)

    def test_invalid_report_directories_and_output(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for source, label in [(root / "missing", "does not exist"), (root, "no JSON reports")]:
                with self.assertRaisesRegex(ValueError, label):
                    snapshot(source, root / "unused")
            (root / "link.json").symlink_to(EXAMPLES / "baseline/summary.json")
            with self.assertRaisesRegex(ValueError, "regular JSON report"):
                snapshot(root, root / "unused")
            for output in (root, EXAMPLES / "approved/new-output"):
                args = ["promote", *self.args("approved"), "--approval", str(EXAMPLES / "approval.json"),
                        "--output", str(output)]
                with contextlib.redirect_stderr(io.StringIO()) as error, contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(main(args), 2)
                self.assertIn("output must be new", error.getvalue())
                self.assertEqual(out.getvalue(), "")

    def test_invalid_approvals_and_comparator_results(self):
        with self.assertRaisesRegex(ValueError, "array of objects"):
            differences_by_value({})
        with self.assertRaisesRegex(ValueError, "array of objects"):
            differences_by_value([None])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            differences_by_value([{}, {}])
        for code, text, error in [
            (2, "", "rejected"),
            (0, '{"status":"pass","differences":[{}]}', "inconsistent"),
            (1, '{"status":"pass","differences":[{}]}', "inconsistent"),
        ]:
            with self.subTest(code=code, text=text), patch("promoter.subprocess.run", return_value=
                 subprocess.CompletedProcess([], code, text, "invalid reports")):
                with self.assertRaisesRegex(ValueError, error):
                    compare(COMPARATOR, EXAMPLES / "baseline", EXAMPLES / "approved")
        with tempfile.TemporaryDirectory() as directory:
            invalid = Path(directory) / "approval.json"
            invalid.write_text('{"reviewer":1,"reviewer":2}')
            output = Path(directory) / "new"
            with contextlib.redirect_stderr(io.StringIO()) as error:
                self.assertEqual(main(["promote", *self.args("approved"), "--approval", str(invalid),
                                       "--output", str(output)]), 2)
            self.assertIn("duplicate JSON key", error.getvalue())
            self.assertFalse(output.exists())

    def test_partial_export_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "new"
            with patch("promoter.shutil.copytree", side_effect=OSError("failed write")):
                with self.assertRaisesRegex(OSError, "failed write"):
                    write_promotion(EXAMPLES / "approved", output, {})
            self.assertFalse(output.exists())
