# Evidence Gate Summary

Generated: 2026-12-03 18:06:48 UTC
Run ID: 47167917429
Commit SHA: 74cb173e0f9fc9e78c9b15f56621fd2b639d3bc7
Records: 5
Passed: 4/5 (80.0%)

## Status distribution
| Status | Count |
|---|---:|
| gate:flagged | 1 |
| gate:passed | 4 |

## Findings
| Record | Kind | Status | Issues / blockers / warnings |
|---|---|---|---|
| EVT-0001 | event | gate:passed | archive snapshot independently screened (overlap=0.818) |
| EVT-0002 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.714) |
| EVT-0003 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0004 | event | gate:passed | archive snapshot independently screened (overlap=0.917) |
| EVT-0005 | event | gate:flagged | archive_snapshot_unavailable: URLError: <urlopen error timed out> |

## Decision boundary
- gate:passed means schema/date/wording, registered provenance, source access, redirect checks, and deterministic evidence screening passed.
- Token coverage, numeric anchors, and phrase excerpts are complementary signals; none alone proves historical truth or logical entailment.
- Advisory warnings do not block a record; explicit issues and blockers do.
- Offline records are never passed. Claims are never promoted into timeline.

Replay: `python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run`
