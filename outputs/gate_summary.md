# Evidence Gate Summary

Generated: 2026-12-06 13:39:55 UTC
Run ID: 47654083645
Commit SHA: 4f14d9cf100648a25bdcc2dedc6a7c20132b19d3
Records: 32
Passed: 30/32 (93.8%)

## Status distribution
| Status | Count |
|---|---:|
| gate:passed | 30 |
| gate:quarantined | 2 |

## Findings
| Record | Kind | Status | Issues / blockers / warnings |
|---|---|---|---|
| EVT-0001 | event | gate:passed | archive snapshot independently screened (overlap=0.818) |
| EVT-0002 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.714) |
| EVT-0003 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0004 | event | gate:passed | archive snapshot independently screened (overlap=0.917) |
| EVT-0005 | event | gate:passed | archive snapshot independently screened (overlap=0.875) |
| EVT-0006 | event | gate:passed | archive snapshot independently screened (overlap=0.857) |
| EVT-0008 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0011 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.889) |
| EVT-0012 | event | gate:passed | archive snapshot independently screened (overlap=0.900) |
| EVT-0014 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0016 | event | gate:passed | archive snapshot independently screened (overlap=0.917) |
| EVT-0017 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0019 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.667) |
| EVT-0020 | event | gate:passed | archive snapshot independently screened (overlap=0.889) |
| EVT-0022 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.818) |
| EVT-0023 | event | gate:passed | archive snapshot independently screened (overlap=0.857) |
| EVT-0024 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.917) |
| EVT-0025 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.800) |
| EVT-0026 | event | gate:passed | archive snapshot independently screened (overlap=0.917) |
| EVT-0027 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.909) |
| EVT-0028 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.889) |
| EVT-0029 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.700) |
| EVT-0030 | event | gate:passed | archive snapshot independently screened (overlap=0.900) |
| EVT-0031 | event | gate:passed | archive snapshot independently screened (overlap=1.000) |
| EVT-0035 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.889) |
| EVT-0036 | event | gate:quarantined | source_access_unavailable: TimeoutError: The read operation timed out |
| EVT-0037 | event | gate:quarantined | source_access_unavailable: TimeoutError: The read operation timed out |
| EVT-0038 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.846) |
| EVT-0039 | event | gate:passed | archive snapshot independently screened (overlap=0.750) |
| EVT-0040 | event | gate:passed | archive snapshot independently screened (overlap=0.833) |
| EVT-0041 | event | gate:passed | no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors; archive snapshot independently screened (overlap=0.875) |
| EVT-0042 | event | gate:passed | archive snapshot independently screened (overlap=0.850) |

## Decision boundary
- gate:passed means schema/date/wording, registered provenance, source access, redirect checks, and deterministic evidence screening passed.
- Token coverage, numeric anchors, and phrase excerpts are complementary signals; none alone proves historical truth or logical entailment.
- Advisory warnings do not block a record; explicit issues and blockers do.
- Offline records are never passed. Claims are never promoted into timeline.

Replay: `python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run`
