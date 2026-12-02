# Obama-juncture

A source-backed historical record for examining the Obamism critical-juncture hypothesis across 1990–2026.

## Project status

Initial research batch and evidence-verification workflow are in place. The five timeline records are experimental and remain subject to the Evidence Gate.

## Repository structure

- `data/timeline.csv`: documented events supported by qualifying sources.
- `data/investigation_queue.csv`: sourced claims requiring further investigation.
- `data/rumor_log.csv`: unsourced rumors, kept separate from the research record.
- `reference/`: biographical, bibliographic, speech, public-role, and source-registry material.
- `.github/ISSUE_TEMPLATE/`: structured event and claim intake forms.
- `.github/workflows/gate-check.yml`: automated evidence-verification workflow.
- `audit/audit_log.md`: actions and reasons recorded for traceability.

## Evidence Gate

The workflow checks source availability, attempts to locate or create an Internet Archive snapshot, validates controlled classification values, flags coarse dates and secondary-only sources, and scans event/claim statements for prohibited evaluative or causal wording.

Gate outcomes are recorded as `passed`, `flagged`, or `quarantined`. A claim in the investigation queue is not promoted to the documented timeline without manager approval.

## Research rules

Descriptions remain neutral. Dates, classifications, and source links must be traceable. The `interpretation` field in the timeline remains blank. Missing or disputed evidence is kept separate from documented events.
