# v2 Engineering Specification

Status: proposed contract for review. This document is normative for the next implementation PR; it does not change v1 behavior.

## 1. Scope and invariants

This specification defines the data, detector, classification, divergence-record, and cold-test admission contracts for v2.

The documentation-and-acceptance PR must contain only:
- `docs/v2_spec.md`
- `tests/test_v2_contract.py`

It must not modify `scripts/detect_juncture.py`, `data/timeline.csv`, quantitative source data, detector outputs, or the workflow. v1 remains the baseline until a separate implementation PR is reviewed and approved.

Normative terms such as MUST, MUST NOT, and SHOULD describe acceptance requirements.

## 2. Keep the Obama event engine separate from Federal Register benchmarking

The main temporal engine covers 1990-Q1 through 2026-Q4 (148 quarters) and models the seven homogeneous, Obama-event-derived features only. Federal Register document counts belong to a separate benchmark path and MUST NOT be mixed into the event engine.

### 2.1 Main engine feature boundary

The canonical **FEATURES** collection MUST contain exactly these seven features, each derived only from admitted events concerning Barack Obama:

    ("event_density", "formative_share", "exerted_share", "bidirectional_share", "impact_scope_mean", "actor_diversity", "category_diversity")

The same seven-feature boundary applies to both **detect()** and **train_precursor_rule()** throughout 1990–2026.

The following variables MUST NOT be included in **FEATURES**, detector rows used by **detect()**, precursor-rule training inputs, or any transformed form of those inputs (including lagged, logged, normalized, or composite forms):

- **all_presidential_document_count**: the aggregate Federal Register count for all Presidents, including administrations outside Obama's 2009–2017 tenure.
- **presidential_document_count**: the Obama-only Federal Register count.

The presence of either series in a source file, benchmark table, or descriptive report MUST NOT change the seven event-derived feature values, detector signals, or precursor-rule training result. In particular, **all_presidential_document_count** MUST NOT be used to fill, normalize, weight, gate, calibrate, or otherwise influence the main engine.

### 2.2 Separate Federal Register benchmark

Federal Register analysis MUST run through a separate dataset/table named **presidential_benchmark**. It is not a detector feature table and MUST NOT be merged into the main event-state series.

- **all_presidential_document_count** covers Federal Register Presidential Documents attributable to all Presidents for 1994-Q1 through 2026-Q3 inclusive (131 quarterly source periods). It is retained as a separate all-presidents descriptive series; it is not an Obama-specific activity measure and MUST NOT be used as the Obama-period comparison baseline because it combines administrations after 2009.
- **presidential_document_count** counts only Federal Register Presidential Documents attributable to Barack Obama from 2009-01-20 through 2017-01-19 inclusive, using publication dates and president attribution. The quarter labels 2009-Q1 and 2017-Q1 therefore represent partial-tenure quarters, not full calendar quarters.
- Outside 2009-Q1 through 2017-Q1, the Obama-only value MUST be **not_applicable**; it MUST NOT be represented as a numeric zero. A numeric zero is permitted only for a completed, observed quarter inside the defined Obama tenure when the source confirms no documents.
- A missing or incomplete source period MUST remain distinguishable from both an observed numeric zero and **not_applicable**.

For any temporal comparison evaluating Obama's 2009–2017 period, the comparison cohort MUST consist only of completed presidencies before 2009: Bill Clinton (1993-01-20 through 2001-01-19) and George W. Bush (2001-01-20 through 2009-01-19). Each document MUST be assigned by its original publication date and president attribution. Data attributed to Donald Trump or Joe Biden (2017–2026) MUST NOT enter, revise, normalize, or calibrate the historical baseline used to evaluate Obama.

A comparison covering all completed presidencies, including administrations after Obama, MUST remain a separate retrospective descriptive table. It MUST NOT be used as the historical comparison baseline for an Obama-period evaluation. The benchmark output and the retrospective descriptive table MUST remain separate from **domain_state_series**, **FEATURES**, **detect()**, and **train_precursor_rule()**.

### 2.3 Publication-time and no-lookahead rules

Federal Register records MUST be attributed using the original publication date and the President to whom each document is attributable. Quarter assignment MUST follow that publication date; aggregate counts MUST NOT erase president attribution before the eligible comparison cohort has been selected.

For a point-in-time comparison evaluated at quarter (t), Obama document activity may use only the immediately preceding completed quarter (t-1). Documents published during the evaluated quarter MUST NOT be used to score that quarter. The Clinton/Bush comparison cohort is fixed from presidencies completed before 2009; later administrations MUST NOT be used to backfill or revise that historical comparison.

Source records MUST retain the unique Federal Register document identifier, president attribution, publication date, source query/parameters, and extraction timestamp. A source-period value is admitted only when the period is complete and the source response is validated. An unavailable or incomplete period is missing, not zero.

### 2.4 Benchmark construction contract

The benchmark builder is separate from the detector feature builder. It consumes document-level Federal Register records retaining a unique document identifier, president attribution, and original publication date; quarter assignment is derived from the publication date. Its test-facing contract is:

- **build_presidential_benchmark(records)** returns three independent collections: **obama_series**, **obama_comparison_series**, and **pre_2009_baseline**.
- **obama_series** is aligned to the 1990–2026 quarter index. Each row carries **period**, **presidential_document_count**, and **status**. Outside the Obama tenure, the count is null and **status** is **not_applicable**; inside the tenure, the count is observed or missing according to source availability.
- **obama_comparison_series** is also aligned to the quarter index. Each row identifies the evaluation **period** and its **source_period**; the Obama value used for evaluation quarter (t) MUST come from the immediately preceding completed quarter (t-1), never from quarter (t) itself. The first Obama evaluation quarter therefore has **not_applicable** status because its preceding quarter is outside the Obama tenure.
- **pre_2009_baseline** contains only president-attributed records for Bill Clinton and George W. Bush from their completed presidencies, bounded by their exact daily tenures (Clinton: 1993-01-20–2001-01-19; Bush: 2001-01-20–2009-01-19) and publication dates. It MUST NOT contain Trump or Biden records.
- The retrospective table for all completed presidencies is built and persisted separately; it is not an additional cohort inside **presidential_benchmark**.

Adding, removing, or changing Trump/Biden records MUST NOT change either **obama_series** or **pre_2009_baseline**. This is an explicit no-lookahead acceptance condition, not merely a reporting convention.

## 3. Category diversity is Shannon entropy

Replace the current `len(cats) / n` ratio with unnormalised Shannon entropy, using the natural logarithm:

`category_diversity = -Σ(p_c × ln(p_c))`

where (p_c) is the fraction of admitted events in the quarter assigned to category (c).

Acceptance rules:
- A quarter containing one event has `category_diversity = 0.0`, matching the existing unnormalised Shannon-entropy convention used for `actor_diversity`.
- A quarter with two equally frequent categories has entropy (ln(2)).
- A confirmed quarter with no timeline events has the defined sentinel value `0.0`; it is not an assertion that the underlying world had no activity.
- Every admitted event MUST have one valid category. Missing category data MUST be treated as a data-quality failure, not silently interpreted as a new or absent category.
- The same logarithm base and empty/zero conventions MUST be used consistently for actor and category entropy.

## 4. Signed detector and genuine activity gating

v2 MUST preserve the direction of deviations. Absolute distance alone is insufficient because it cannot distinguish a rise from a fall.

### 4.1 Signed robust scores

For a feature (x_t), using only admissible historical observations before (t):

` signed_robust_score = (x_t - median(history_before_t)) / robust_scale(history_before_t) `

The robust scale MUST be positive and use the frozen v2 scale/floor policy. The sign MUST be preserved:
- positive score: current value is above its historical center;
- negative score: current value is below its historical center;
- zero: no deviation from the historical center.

Missing observations MUST be omitted from the scale calculation, not converted to zero. The implementation MUST expose or persist `signed_robust_score` and a direction-preserving `signed_composite`. Feature orientation, weights, scale floors, and any minimum coverage rule MUST be fixed using development data before cold-test evaluation.

### 4.2 Two-sided CUSUM

CUSUM MUST maintain independent positive and negative accumulators over the signed composite. For signed input (z_t), the one-sided accumulators follow the conventional symmetric form:

`C_plus(t)  = max(0, C_plus(t-1)  + z_t - k)`

`C_minus(t) = max(0, C_minus(t-1) - z_t - k)`

The threshold (h), allowance (k), reset/rearm behavior, and persistence requirements MUST be calibrated on development data and frozen before holdout/cold-test evaluation. The positive and negative channels MUST be independently observable in diagnostics.

Acceptance MUST include both directions on one homogeneous, synthetic single-entity series:
- a sustained upward shift from approximately 5 to approximately 120 is detectable by the positive channel;
- a sustained downward shift from approximately 120 to approximately 5 is detectable by the negative channel;
- the scaling/CUSUM unit test MUST exercise this single entity directly. These values are synthetic test inputs, not a requirement to place either Federal Register series inside FEATURES or to pass all_presidential_document_count into detect();
- the negative test MUST not be passed by merely relabelling a positive score or by disabling the positive channel.

### 4.3 Activity gate and quiet zero periods

A detector may emit a new alert only when there is actual observed movement in the current evaluated quarter. Activity includes at least one of:
- a newly admitted, time-valid event; or
- a change in an observed quantitative series relative to the preceding completed period.

A zero `event_count` does not mean inactivity when a quantitative series has moved. Conversely, consecutive quiet zero-event quarters with unchanged observed quantitative values MUST have no active launch and MUST NOT emit a new anomaly alert.

CUSUM state may retain evidence accumulated during an observed regime shift, but the quarter in which an alert is emitted MUST satisfy the activity gate. A missing observation is not a quiet zero and MUST be represented separately.

Page-Hinkley and L1-slope signals MUST also be activity-gated. L1-slope evaluation MUST retain direction so that rising and falling slope changes are distinguishable. A sustained decline MUST remain detectable even if the timeline has no event in the same quarter.

## 5. Classification contract

The classification order is:

1. `structural_break` when the composite anomaly condition is met and `detector_hits >= 2`.
2. Otherwise, `transient_anomaly` when the composite anomaly condition is met OR `detector_hits >= 1`.
3. Otherwise, `normal`.

Equivalently, the transient branch MUST use `detector_hits >= 1`, not `detector_hits == 1`.

Thus, a quarter with one or more detector hits MUST NOT be labelled `normal` merely because its composite score is just below the historical q95 threshold. Two or more hits without the composite anomaly condition remain `transient_anomaly`, not `structural_break`.

The implementation SHOULD keep this decision in a deterministic, unit-testable classifier (for example, `classify_signal(anomaly, detector_hits)`).

## 6. Statement-to-action divergence register

Create `data/divergence_pairs.csv` as a separate evidence register. It is not an extension of `timeline.csv` and its score MUST NOT be blended into detector features until separately approved.

### 6.1 Required schema

The header MUST use these columns in this order:

`pair_id,period,stated_statement,stated_date,stated_source_url,stated_archive_url,operational_action,operational_date,operational_source_url,operational_archive_url,divergence_score,falsifier`

Field meanings:
- `pair_id`: stable unique identifier.
- `period`: quarter in `YYYY-Qn` form to align the pair with the time-series index.
- `stated_statement`: the specific public statement, promise, commitment, or declared position being examined; do not paraphrase it into a stronger claim.
- `stated_date`, `stated_source_url`, `stated_archive_url`: date and independently checkable original/archive evidence for the statement.
- `operational_action`: the specific action, decision, implementation, delay, reversal, or documented non-action being compared.
- `operational_date`, `operational_source_url`, `operational_archive_url`: date and independently checkable original/archive evidence for the operational side.
- `divergence_score`: ordinal value in `{0, 1, 2}`.
- `falsifier`: concrete evidence or condition that would disconfirm or lower the assigned divergence assessment.

Both sides MUST have traceable source and archive URLs. Archive captures MUST be checked against the cited material; an archive URL alone does not establish the claim.

### 6.2 Score semantics and admission

- `0`: the paired evidence supports material alignment, or does not establish a material gap between the stated position and the operational action.
- `1`: evidence establishes a partial, delayed, narrowed, or incomplete implementation relative to a sufficiently specific statement.
- `2`: evidence establishes a clear contradiction, reversal, or non-execution after a defined deadline where the actor had the relevant authority.
- A pair with insufficient or one-sided evidence MUST NOT be assigned score 0. It remains outside this scored file pending investigation.
- Lack of located evidence is not proof of non-execution. Each scored pair MUST include a meaningful falsifier, not a generic statement.
- Motive MUST NOT be inferred from a divergence score. The score describes the sourced relation between statement and action only.

## 7. Cold-test integrity and timeline admission

Cold-test anchors and their evaluation windows MUST be frozen before scoring. For an anchor in quarter (T), the prediction window is exactly (T-4) through (T-1); the anchor quarter itself is excluded.

The following are prohibited from `data/timeline.csv` and from detector inputs when they fall inside any frozen cold-test window:
- construction, renovation, fundraising, opening-preparation, or other building milestones of a non-political institution;
- routine operational activities or institutional publicity of a non-political institution that are not, in themselves, a qualifying political act by the subject.

Such material MUST NOT be introduced as a precursor merely because it is temporally close to a cold-test anchor. If needed for historical context, it must remain outside the detector's timeline/features and outside the scored precursor window.

A distinct, independently evidenced political act or statement by the subject is not automatically disqualified solely because it occurred at a non-political venue; it must satisfy the same predeclared event-admission criteria as every other event. The venue's construction or institutional activity itself is not a qualifying substitute.

Cold-test anchors, window boundaries, event-admission rules, and all candidate additions MUST be recorded before re-running the model. Events MUST NOT be selected or reclassified after seeing the test result to improve the hit rate. Any change to anchors or windows creates a new, explicitly versioned evaluation; previous results remain preserved.

## 8. Acceptance-test matrix

| Contract | Required acceptance evidence |
|---|---|
| Main-engine entity boundary | FEATURES is exactly the seven Obama-event-derived features; injecting either Federal Register series or its transforms cannot change detect() or train_precursor_rule(). |
| Separate presidential benchmark | Obama-only values are applicable only during 2009-Q1–2017-Q1; the Obama-period comparator contains only the completed Clinton and George W. Bush presidencies. Adding Trump/Biden records cannot change the benchmark. |
| Benchmark point-in-time lag | For each evaluation quarter (t), the Obama comparator uses only the preceding completed quarter (t-1); the evaluated quarter itself is excluded. |
| Missing versus zero | An Obama-only value outside his tenure is not_applicable; an observed zero inside the tenure remains a numeric zero. |
| Category entropy | One event gives 0.0; two equally frequent categories give `ln(2)`; actor/category conventions match. |
| Signed direction | Values above and below the same historical center produce positive and negative signed robust scores. |
| Two-sided CUSUM | A single homogeneous synthetic entity series tests positive shift and persistent 120-to-5 downshift; the test does not require Federal Register data inside the seven main-engine features. |
| Quiet zero periods | Unchanged zero-event/zero-activity quarters emit no new anomaly alert. A zero-event quarter with a real quantitative change remains active. |
| Classification | `detector_hits >= 1` cannot produce `normal`; the structural/transient distinction follows Section 5. |
| Divergence pairs | Required columns, archive evidence, score domain, and falsifier are validated. |
| Cold-test exclusion | Synthetic non-political institution construction/operational activity inside a cold window is rejected from the timeline input; the same material outside the window is not misclassified as a precursor. |

## 9. Test activation and implementation boundary

Documentation-contract tests in `tests/test_v2_contract.py` run on this PR.

Runtime acceptance tests that require v2 behavior are deliberately gated by the environment variable `RUN_V2_IMPLEMENTATION_TESTS=1`. On current v1 they remain skipped so this documentation PR does not fail CI for behavior that has not been implemented.

The implementation PR MUST activate them (for example, by running `RUN_V2_IMPLEMENTATION_TESTS=1 python -m unittest tests.test_v2_contract -v`) and make them pass. It MUST NOT delete or weaken an acceptance test merely because the implementation does not satisfy it.

## 10. Definition of done for the v2 implementation PR

The v2 implementation is ready for review only when:
- all contracts in Sections 2–7 are implemented without changing the v1 evidence record retroactively;
- runtime acceptance tests are enabled and pass;
- positive, negative, quiet-zero, and missing-data controls are reported separately;
- cold-test anchors and windows are frozen before the evaluation;
- the report includes run_id, commit SHA, input/artifact SHA-256 values, and replay command;
- the PR diff is limited to the approved v2 implementation scope and does not silently alter historical events.
