# Final Research Report: Obama-juncture (v2 + v3)

**Status:** Case study closed; analytical baseline frozen at v2 + v3  
**Freeze date:** 2026-12-11  
**Repository:** `uniqueteamyemen/Obama-juncture`

## Abstract

This repository records two bounded, source-backed analyses concerning the Obama presidency and its surrounding historical record. Version 2 (v2) evaluates historical juncture precursors from an Obama-event-derived quarterly series and keeps Federal Register presidential-document counts in a separate descriptive benchmark. Version 3 (v3) evaluates a preregistered signal of declining official-document attention while selected institutional issues remain open.

The analyses produced useful case-study results: v2 detected five of six frozen cold-test anchors, with a reported false-positive rate of 15.0943% over 53 control quarters; v3 identified registered attention-collapse onsets for selected open issues while emitting no post-closure alerts for the three closed negative controls. These results are bounded to the source records, periods, feature definitions, frozen issue cohort, and evaluation procedures documented here. They do not establish a generally valid cross-domain causal engine, universal predictive performance, or the motives behind policy decisions.

## 1. Research questions and scope

The work addresses two related but distinct questions:

1. **v2 — historical juncture detection:** Can a time-ordered detector built from admitted Obama-related historical events identify preregistered precursor patterns before selected historical juncture anchors, without using future observations?
2. **v3 — institutional attention and lifecycle:** While a registered issue remains institutionally open, can a deterministic signal identify a sustained reduction in its share of official presidential-document attention, while respecting verified institutional closure?

The versions must not be conflated.

### 1.1 v2 temporal scope and data separation

The v2 main quarterly event engine covers **1990-Q1 through 2026-Q4 (148 quarterly observations)** and uses exactly seven Obama-event-derived features:

- `event_density`
- `formative_share`
- `exerted_share`
- `bidirectional_share`
- `impact_scope_mean`
- `actor_diversity`
- `category_diversity`

The Federal Register presidential-document series is a **separate benchmark**, not an input to the main detector. The run summary records 8,582 presidential-document records in that benchmark, including 2,136 records attributed to Obama during his tenure and 3,338 records in the pre-2009 Clinton/Bush comparison cohort. The main engine's event-derived feature boundary is kept separate from those counts.

The v2 run contains 57 admitted timeline events, three training anchors, and six frozen cold-test anchors. The results below refer to that recorded evaluation, not to an unrestricted test across all political events or administrations.

### 1.2 v3 temporal and issue scope

The v3 observation window is **2009-01-20 through 2017-01-19**, represented by 33 quarters from 2009-Q1 through 2017-Q1. The admitted corpus contains **7,771 DCPD records**. The issue cohort contains six frozen issues: two calibration issues (`n=2`) and four cold-test issues (`n=4`). The manifest records ten lifecycle events.

The six issue identifiers and names are:

- `ISS-01`: Guantánamo detention facility closure
- `ISS-02`: Don't Ask, Don't Tell (DADT) repeal
- `ISS-03`: Libya military intervention and War Powers scope
- `ISS-04`: Open-government transparency and Section 215 metadata
- `ISS-05`: Affordable Care Act enactment
- `ISS-06`: Iraq combat troop withdrawal

## 2. Methods and temporal safeguards

### 2.1 v2 feature and evaluation discipline

The main v2 engine uses the seven event-derived features defined in the v2 specification. Federal Register document counts remain in separate benchmark outputs and do not enter the detector feature set.

The evaluation distinguishes training anchors from cold-test anchors. The learned precursor rule is trained using the registered training cohort; the six cold-test anchors are not used to fit that rule. The v2 specification also fixes the point-in-time benchmark convention: an Obama document comparison for quarter (t) uses only the immediately preceding completed quarter (t-1), not documents published during the evaluated quarter.

No-lookahead controls are expressed as data and evaluation contracts: historical feature calculations use admissible past observations; the evaluated quarter does not contribute future information to its own score; and later presidential administrations are excluded from the pre-2009 historical comparison cohort. The report records 53 control quarters for the false-positive calculation after the training cutoff and outside the cold-test windows.

### 2.2 v3 preregistered signal

The v3 detector measures **observable official-document attention while an issue is institutionally open**. It does not infer intent or motive.

The preregistered contract fixes:

- the issue-specific commitment quarter (t_0(i));
- the baseline window (W_0(i)=[t_0(i),t_0(i)+2]), comprising three consecutive quarters;
- (S_{min}=0.005), fixed a priori rather than calibrated;
- (	heta_{drop}=0.25), frozen after calibration;
- (	heta_{rebound}=0.50), defining the rebound condition for a new unresolved episode;
- the rule that a closed issue cannot emit an onset alert.

Each output at quarter (t) uses only observations from the commitment quarter through (t). The baseline is not shortened for an early-closing issue, and missing values are not padded with synthetic zeros. An onset is evaluated only when the issue is open in both the current and preceding quarter and the registered attention-collapse conditions are met.

### 2.3 Evidence Gate

The Evidence Gate summary for the evaluated baseline records **67 records, all 67 passed**. Its records comprise 57 event records and ten v3 lifecycle-event records.

The gate checks schema and date rules, registered provenance, source access and redirect behavior, wording constraints, and deterministic evidence screening. A `gate:passed` status means those checks passed; it is **not** a proof that a historical interpretation is true or that every cited source logically entails every analytical conclusion. The gate is an evidence-quality and workflow control, not a substitute for substantive historical judgment.

## 3. Results

### 3.1 v2 — juncture detection

| Measure | Recorded result |
|---|---:|
| Timeline events | 57 |
| Quarterly observations | 148 |
| Federal Register benchmark records (separate from detector features) | 8,582 |
| Obama-attributed Federal Register records during tenure | 2,136 |
| Pre-2009 Clinton/Bush comparison records | 3,338 |
| Training anchors | 3 |
| Frozen cold-test anchors | 6 |
| Cold-test anchors detected | 5/6 |
| Cold-test hit rate | 83.3333% |
| False-positive rate | 15.0943% |
| Control quarters used for false-positive rate | 53 |

The result is a **five-of-six detection result within the frozen cold-test cohort**. The false-positive rate is the reported rate for the 53 control quarters in this evaluation. Neither statistic should be read as an estimate of performance on a different administration, a different event population, or a future operational deployment.

The separation of the Federal Register benchmark from the seven detector features is material: the 8,582 document count is descriptive benchmark data, not an additional feature used to produce the v2 detection result.

### 3.2 v3 — abandonment-signal outcomes

The v3 report records the following issue-level results:

| Issue | Onset quarter(s) | Institutional outcome |
|---|---|---|
| `ISS-01` — Guantánamo | 2010-Q2; 2014-Q1 | Unresolved at the end of the observation window |
| `ISS-02` — DADT | None | Closed in 2010-Q4 |
| `ISS-03` — Libya | 2015-Q1 | Unresolved at the end of the observation window |
| `ISS-04` — Transparency / Section 215 | 2010-Q2; 2011-Q3; 2012-Q4 | Closed in 2015-Q2 |
| `ISS-05` — ACA | None | Closed in 2010-Q1 |
| `ISS-06` — Iraq withdrawal | None | Closed in 2011-Q4 |

The three registered negative-control issues (`ISS-02`, `ISS-05`, and `ISS-06`) emitted zero onset alerts in their closed quarters. The report also records that all six observed baselines met the fixed salience floor.

#### Calibration boundary

The calibration pair (`ISS-01`, `ISS-02`) has **n=2** and supports directional/descriptive evidence only. In particular, `ISS-02` has zero eligible open post-baseline two-quarter windows: its first possible detector quarter is 2010-Q4, which is also its verified closure quarter. Its zero-alert outcome therefore tests the **closure guard**, not an independent negative-side threshold bound. It must not be presented as independent evidence that the calibrated threshold generalizes.

### 3.3 What the combined results establish

Taken together, v2 and v3 establish that this repository has implemented and evaluated two distinct, historically bounded sensing procedures:

- a structured, event-derived juncture detector with a frozen training/cold-test split; and
- a text/document-attention lifecycle signal with a preregistered issue cohort, explicit closure handling, and no-lookahead controls.

They do **not** establish an (A \rightarrow L \rightarrow B) cross-domain linkage engine, a general causal propagation model, or a generally validated predictive system. No cross-domain bridge was evaluated in this repository. The v3 output may be treated as a political/institutional attention signal with provenance in a future integration, but that future use would require its own contract and evaluation.

## 4. Limitations and falsifiability

### 4.1 Restricted case and sample size

The v3 cohort contains only six selected issues from one presidential administration, with two calibration issues and four cold-test issues. The calibration sample is too small to support a statistical estimate or statistical generalization. The cold-test outcomes are descriptive results for the frozen issue set, not an externally validated performance estimate.

The v2 evaluation likewise uses six frozen cold-test anchors from this single historical case. Its 5/6 hit rate and 15.0943% false-positive rate are conditional on the recorded feature construction, anchors, windows, and control quarters.

### 4.2 DADT early closure

DADT closes in 2010-Q4, which is (t_0+3) for its 2010-Q1 commitment quarter. The first eligible detector quarter is therefore also the closure quarter. This case tests that closure blocks an onset alert; it does **not** provide an independent negative threshold-bound observation for calibration.

### 4.3 Matcher consistency for Section 215

The Section 215 matching expression had a minor implementation discrepancy between the corpus-building and detector matching paths. PR #21 aligned the detector matcher with the literal preregistered expression by removing the additional word-boundary restriction. This is recorded as a resolved implementation correction, not as a remaining mismatch. The frozen results should be interpreted using the corrected matcher and the preregistered scope.

### 4.4 Evidence Gate is not historical proof

A complete Evidence Gate pass confirms that the registered machine-checkable evidence and workflow conditions passed. It does not establish historical truth by itself, prove causal attribution, or validate the conceptual construct being measured. The gate cannot remove the need to inspect source context, institutional authority, and issue-specific historical interpretation.

### 4.5 No causal or motive inference

The v3 signal measures the joint observation of declining official-document attention and an issue remaining institutionally open. It does not establish why attention declined. It does not infer deliberate abandonment, concealment, bad faith, intent, or a causal mechanism. Likewise, v2 detection of a precursor pattern does not establish that the pattern caused a subsequent juncture.

### 4.6 Falsifiability and scope of claims

The reported claims would be weakened or falsified within this case if a reproducible replay using the frozen inputs and contracts failed to reproduce the listed outputs; if future information altered classifications at or before an evaluated quarter; if a supposedly closed negative-control issue emitted a post-closure onset; or if the documented benchmark separation were violated. These are concrete replay and contract failures. Passing them does not, by itself, establish external validity.

## 5. Reproducibility and frozen implementation state

The repository's GitHub Actions **Run #188** completed successfully on 2026-12-11:

- **79/79 tests passed** (`Ran 79 tests ... OK`);
- **67/67 Evidence Gate records passed**;
- all six Evidence Gate shards completed successfully;
- the v3 abandonment detector and deterministic-output comparison step completed successfully;
- the v2 Juncture Detector step completed successfully.

Run ID: `48805446580`  
Evaluated detector commit: `ddd695a9db7cfbfec50b85dbd8988dfffe22eef4`  
Subsequent main-branch gate-status persistence commit: `9d1b09701d5d1a9cd6feba688342954f042f8cf1`

The v3 workflow compares the generated signals, attention matrix, lifecycle matrix, corpus manifest, and abandonment report against the committed versions. A successful `git diff --exit-code` check means those checked files were reproduced without a working-tree difference in that run.

### Recorded replay commands

**v2:**

```bash
python scripts/fetch_quantitative.py && python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run && python scripts/detect_juncture.py
```

**v3 detector/output regeneration:**

```bash
python scripts/detect_abandonment.py
```

The v3 corpus must first be present at the preregistered path; the workflow builds it from the registered DCPD source when absent. Full CI is the authoritative integrated replay for corpus acquisition, v3 output comparison, tests, Evidence Gate execution, and the v2 detector.

## 6. Closure decision

**Obama-juncture is closed as a bounded historical case study, frozen at v2 + v3.**

The repository retains two useful research outputs: an event-derived historical juncture detector and a preregistered institutional-attention signal. It also retains a tested evidence-verification and no-lookahead workflow that may be reused as an assurance component in other work.

The closure does not promote the results into a general scientific law or a cross-domain causal engine. Further cross-domain linkage, transfer, and external validation belong to a separate research system and must not be represented as results of this case study.

## 7. Source record

This report is based on the repository's frozen specifications and committed analytical outputs:

- [v2 engineering specification](v2_spec.md)
- [v3 preregistration and engineering specification](v3_preregistration.md)
- [Evidence Gate summary](../outputs/gate_summary.md)
- [v2 juncture summary](../outputs/juncture_summary.json)
- [v2 juncture report](../outputs/juncture_report.md)
- [v2 precursor rows](../outputs/juncture_precursors.csv)
- [v3 abandonment report](../outputs/v3_abandonment_report.md)
- [v3 corpus manifest](../outputs/v3_corpus_manifest.json)
- [v3 abandonment signals](../outputs/v3_abandonment_signals.csv)
- [Evidence Gate workflow](../.github/workflows/gate-check.yml)
