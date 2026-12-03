# Evidence Gate Summary

Generated: 2026-12-03 18:29:17 UTC
Run ID: 47174191107
Commit SHA: 7a03ded172c64141fac0d2c442e38cfcb507aa4a
Records: 5
Passed: 5/5 (100.0%)

## Status distribution
| Status | Count |
|---|---:|
| gate:passed | 5 |

## Findings
| Record | Kind | Status | Issues / blockers / warnings |
|---|---|---|---|
| EVT-0001 | event | gate:passed | archive snapshot independently screened (overlap=0.818) |
| EVT-0002 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.714) |
| EVT-0003 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0004 | event | gate:passed | archive snapshot independently screened (overlap=0.917) |
| EVT-0005 | event | gate:passed | archive snapshot independently screened (overlap=0.875) |

## Decision boundary
- gate:passed means schema/date/wording, registered provenance, source access, redirect checks, and deterministic evidence screening passed.
- Token coverage, numeric anchors, and phrase excerpts are complementary signals; none alone proves historical truth or logical entailment.
- Advisory warnings do not block a record; explicit issues and blockers do.
- Offline records are never passed. Claims are never promoted into timeline.

Replay: `python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run`
