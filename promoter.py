"""Promote cutover JSON reports only when their exact differences are approved."""

import argparse
import hashlib
from html import escape
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)


def snapshot(source, target):
    if not source.is_dir():
        raise ValueError(f"report directory does not exist: {source}")
    entries = {}
    for file in sorted(source.rglob("*.json")):
        if file.is_symlink() or not file.is_file():
            raise ValueError(f"expected a regular JSON report: {file}")
        relative = file.relative_to(source)
        raw = file.read_bytes()
        copied = target / relative
        copied.parent.mkdir(parents=True, exist_ok=True)
        copied.write_bytes(raw)
        entries[relative.as_posix()] = hashlib.sha256(raw).hexdigest()
    if not entries:
        raise ValueError(f"no JSON reports in {source}")
    return hashlib.sha256(canonical(entries).encode("utf-8")).hexdigest()


def differences_by_value(differences):
    if not isinstance(differences, list) or any(not isinstance(item, dict) for item in differences):
        raise ValueError("differences must be an array of objects")
    result = {canonical(item): item for item in differences}
    if len(result) != len(differences):
        raise ValueError("duplicate approved or reported difference")
    return result


def compare(comparator, baseline, candidate):
    result = subprocess.run(
        [sys.executable, "-I", str(comparator.resolve()), "--baseline", str(baseline),
         "--candidate", str(candidate), "--format", "json"],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode not in (0, 1):
        raise ValueError(f"Comparator rejected the report bundles: {result.stderr.strip()}")
    report = json.loads(result.stdout, object_pairs_hook=unique_keys)
    differences = report["differences"]
    changes = differences_by_value(differences)
    if result.returncode != int(bool(changes)) or report["status"] != ("fail" if changes else "pass"):
        raise ValueError("Comparator returned an inconsistent comparison result")
    return changes


def assess_approval(approval, before, after, changes):
    reviewer = approval["reviewer"]
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("approval reviewer must be nonblank")
    approved = differences_by_value(approval["differences"])
    stale_baseline = approval["baseline_sha256"] != before
    unexpected = [item for key, item in changes.items() if key not in approved]
    unused = [item for key, item in approved.items() if key not in changes]
    blocked = stale_baseline or bool(unexpected) or bool(unused)
    return {
        "status": "blocked" if blocked else "promoted",
        "reviewer": reviewer.strip(), "baseline_sha256": before, "candidate_sha256": after,
        "stale_baseline": stale_baseline, "unexpected_differences": unexpected, "unused_approvals": unused,
        "accepted_differences": [] if blocked else list(changes.values()),
    }


def markdown_text(value):
    return "".join("\\" + char if char in "\\`*_{}[]~|" else char
                   for char in escape(" ".join(value.split()), quote=False))


def receipt(report):
    lines = [
        "# Cutover baseline promotion receipt", "", "**PROMOTED**", "",
        f"- Reviewer on record: {markdown_text(report['reviewer'])}",
        f"- Previous baseline SHA-256: `{report['baseline_sha256']}`",
        f"- New baseline SHA-256: `{report['candidate_sha256']}`",
        "", "## Accepted differences", "",
    ]
    for difference in report["accepted_differences"]:
        file = markdown_text(difference["file"])
        path = markdown_text(difference.get("path") or "(root)")
        lines.append(f"- **{file}** · {difference['kind'].replace('_', ' ')} at {path}")
        for field in ("before", "after"):
            if field in difference:
                value = markdown_text(canonical(difference[field]))
                lines.append(f"  - {field.capitalize()}: {value}")
    if not report["accepted_differences"]:
        lines.append("No value changes.")
    return "\n".join(lines) + "\n"


def write_promotion(candidate_snapshot, output, report):
    output.mkdir()
    try:
        shutil.copytree(candidate_snapshot, output / "baseline")
        (output / "receipt.md").write_text(receipt(report), encoding="utf-8")
    except (OSError, ValueError, KeyError, TypeError):
        shutil.rmtree(output)
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    draft = commands.add_parser("draft", help="generate exact differences for review")
    promote = commands.add_parser("promote", help="write a new baseline if the approval matches")
    for command in (draft, promote):
        command.add_argument("--baseline", type=Path, required=True)
        command.add_argument("--candidate", type=Path, required=True)
        command.add_argument("--comparator", type=Path, required=True, help="trusted Comparator v1.0.0 script")
    promote.add_argument("--approval", type=Path, required=True)
    promote.add_argument("--output", type=Path, required=True, help="new promotion directory")
    args = parser.parse_args(argv)
    try:
        if args.command == "promote":
            output = args.output.resolve()
            if output.exists() or any(output.is_relative_to(path.resolve())
                                      for path in (args.baseline, args.candidate)):
                raise ValueError("output must be new and outside both report directories")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            before, after = root / "before", root / "after"
            baseline_hash = snapshot(args.baseline, before)
            candidate_hash = snapshot(args.candidate, after)
            changes = compare(args.comparator, before, after)
            if args.command == "draft":
                report = {"reviewer": "", "baseline_sha256": baseline_hash, "differences": list(changes.values())}
            else:
                report = assess_approval(read_json(args.approval), baseline_hash, candidate_hash, changes)
                if report["status"] == "promoted":
                    write_promotion(after, output, report)
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.TimeoutExpired) as exc:
        print(f"Invalid baseline promotion input: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return int(report.get("status") == "blocked")


if __name__ == "__main__":
    sys.exit(main())
