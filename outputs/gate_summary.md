# Evidence Gate Summary

Generated: 2026-12-03 17:46:24 UTC
Run ID: 47166015502
Commit SHA: 118e32a644b3efcc229159e4ad8caac613ab8e81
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
| EVT-0005 | event | gate:flagged | source archive snapshot missing or could not be confirmed |

## Decision boundary
- gate:passed means schema/date/wording, registered provenance, source access, redirect checks, and deterministic evidence screening passed.
- Token coverage, numeric anchors, and phrase excerpts are complementary signals; none alone proves historical truth or logical entailment.
- Advisory warnings do not block a record; explicit issues and blockers do.
- Offline records are never passed. Claims are never promoted into timeline.

Replay: `python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run`
