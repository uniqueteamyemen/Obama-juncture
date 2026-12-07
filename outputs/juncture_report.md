# Juncture Detection Report

- Timeline records: 57
- Quarterly observations: 148
- Main-engine features: event_density, formative_share, exerted_share, bidirectional_share, impact_scope_mean, actor_diversity, category_diversity
- Main-engine Federal Register features: 0
- Federal Register documents retained in separate benchmark: 8582
- Obama presidential documents in tenure: 2136
- Pre-2009 Clinton/Bush benchmark documents: 3338
- Training anchors: 3
- Cold-test anchors: 6
- Training precursor quarters with nonzero learned scores: 7/12
- Training precursor quarters above the learned-rule threshold: 7/12
- Cold-test anchors detected by learned precursor rule: 5/6
- Cold-test hit rate: 0.833333
- False-positive rate outside cold-test windows after training cutoff: 0.150943
- Zero-event anomaly classifications: 0
- Zero-event quiet-quarter alerts: 0
- Zero-event inactive-rule hits: 0

## Method
- Main detector and precursor-rule training use only the seven Obama-event-derived features.
- Federal Register documents are deduplicated by document identifier, attributed by publication date and president, and persisted in separate benchmark files.
- Obama presidential-document counts are restricted to 2009-01-20 through 2017-01-19; values outside the tenure are not_applicable.
- Obama point-in-time comparisons use the immediately preceding completed quarter and do not use the evaluated quarter.
- The pre-2009 comparison cohort contains only Bill Clinton and George W. Bush records inside their completed tenures.
- Detector features, robust scales, and precursor-rule parameters use past observations only; cold-test anchors never fit the rule.
- Signed robust scores preserve direction; independent positive/negative CUSUM channels accumulate only when an observed event-feature change occurs.
- Consecutive quiet zero-event quarters have no active signal; a real transition from nonzero event features to zero remains an observed change.

## Training rule
{
  "status": "trained",
  "weights": {
    "event_density": 0.11791040938095845,
    "formative_share": 0.05248493308713241,
    "exerted_share": 0.708041955864108,
    "impact_scope_mean": 0.12156270166780118
  },
  "centers": {
    "event_density": {
      "negative_median": 0.0,
      "scale": 0.05188390457512271,
      "direction": 1,
      "training_effect": 0.936733
    },
    "formative_share": {
      "negative_median": 0.0,
      "scale": 0.09266123054114159,
      "direction": 1,
      "training_effect": 0.416964
    },
    "exerted_share": {
      "negative_median": 0.0,
      "scale": 0.08,
      "direction": 1,
      "training_effect": 5.625
    },
    "impact_scope_mean": {
      "negative_median": 0.0,
      "scale": 1.4826,
      "direction": 1,
      "training_effect": 0.965748
    }
  },
  "threshold": 0.9462134934404239,
  "training_contrast": "positive_precursor_q75_vs_negative_control_median",
  "positive_samples": 12,
  "negative_samples": 54,
  "cutoff_quarter": "2007-Q1",
  "training_anchors": [
    "ANC-TRAIN-1996",
    "ANC-TRAIN-2004",
    "ANC-TRAIN-2007"
  ],
  "positive_quarters": [
    "1995-Q4",
    "1996-Q1",
    "1996-Q2",
    "1996-Q3",
    "2003-Q3",
    "2003-Q4",
    "2004-Q1",
    "2004-Q2",
    "2006-Q1",
    "2006-Q2",
    "2006-Q3",
    "2006-Q4"
  ],
  "training_balanced_accuracy": 0.75463
}

## Limitations
Federal Register benchmark data is descriptive and is never interpreted as a direct measure of Obama's personal influence or included in the main event detector.

Replay: python scripts/fetch_quantitative.py && python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run && python scripts/detect_juncture.py
