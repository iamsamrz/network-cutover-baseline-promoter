# Network Cutover Baseline Promoter

[![Tests](https://github.com/iamsamrz/network-cutover-baseline-promoter/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/iamsamrz/network-cutover-baseline-promoter/actions/workflows/tests.yml)
[![Latest release](https://img.shields.io/github/v/release/iamsamrz/network-cutover-baseline-promoter)](https://github.com/iamsamrz/network-cutover-baseline-promoter/releases/latest)
[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](#quick-start)
[![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fiamsamrz%2Fnetwork-cutover-baseline-promoter%2Fcoverage-badge%2Fcoverage-badge.json)](https://github.com/iamsamrz/network-cutover-baseline-promoter/actions/workflows/tests.yml)

Promote a candidate Network Cutover Lab report bundle after reviewing its exact differences. The offline CLI runs the released Regression Comparator against snapshots of both inputs. A successful promotion exports the candidate JSON reports and a Markdown receipt into a new directory.

## Quick start

Use Python 3.9 or later. From this repository, fetch the tested Comparator in a sibling directory.

```sh
git clone --branch v1.0.0 --depth 1 https://github.com/iamsamrz/network-cutover-regression-comparator.git ../network-cutover-regression-comparator
python3 promoter.py promote --baseline examples/baseline --candidate examples/approved \
  --comparator ../network-cutover-regression-comparator/comparator.py \
  --approval examples/approval.json --output promoted
```

The fictional two-site approval covers a title change from **Two-site cutover** to **Two-site retry**.

| Candidate | Result | Exit |
| --- | --- | --- |
| `examples/approved` | **PROMOTED**. Writes `promoted/baseline/` and `promoted/receipt.md`. | 0 |
| `examples/unexpected` | **BLOCKED**. Rollback slack also changed from 0 to −60 seconds. | 1 |
| `examples/stale` | **BLOCKED**. The revised label differs from the approved value. The old approval is unused. | 1 |

## Review a new change

```sh
python3 promoter.py draft --baseline baseline-reports --candidate candidate-reports \
  --comparator ../network-cutover-regression-comparator/comparator.py > approval-draft.json
```

Review the exact differences and fill in the reviewer field through your existing review process. Keep the reviewed approval in a trusted location. Promotion requires the original baseline fingerprint and an exact set of Comparator differences. A changed baseline, unexpected difference, or unused approval blocks promotion before the output directory is created.

The JSON verdict lists unexpected differences and unused approvals. The Markdown receipt records the reviewer, before and after SHA-256 fingerprints, and accepted changes. The fingerprints cover relative JSON report paths and file bytes. Only JSON reports are exported. Keep the output outside both input directories. Invalid inputs exit 2 with an error on stderr.

CI uses the pinned Comparator v1.0.0, validates all three demo outcomes, and uploads the new baseline, Markdown receipt, and verdicts. See the [changelog](CHANGELOG.md) and [contribution guide](CONTRIBUTING.md).
