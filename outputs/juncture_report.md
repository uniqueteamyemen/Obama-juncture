# Juncture Detection Report

- Timeline records: 32
- Quarterly observations: 148
- Quantitative observations: 655 across 131 quarters
- Training anchors: 3
- Cold-test anchors: 6
- Training precursor quarters with nonzero learned scores: 5/12
- Training precursor quarters above the learned-rule threshold: 5/12
- Cold-test anchors detected by learned precursor rule: 5/6
- Cold-test hit rate: 0.833333
- False-positive rate outside cold-test windows after training cutoff: 0.09434
- Zero-event anomaly classifications: 5
- Zero-event quiet-quarter false alerts: 0
- Zero-event inactive-rule false hits: 0

## Method
- The quantitative dependent variable is the count of Barack Obama Presidential Documents published in the Federal Register, grouped by publication quarter and lagged one full quarter.
- Quantitative observations are published-period counts; the detector uses the immediately preceding completed quarter (t-1).
- Event-derived and quantitative features are calibrated using past observations only; sparse feature scales have explicit resolution floors and no 8.0 clipping.
- Page-Hinkley and two-sided CUSUM reset immediately when the composite returns to or below its past median or no new event/quantitative movement is present.
- Reverse mining learns feature directions, relative weights, and a threshold using train_precutoff anchors only; cold-test anchors never fit the rule.
- Cold-test evaluation counts rule hits strictly in quarters 1–4 before each anchor, excluding the anchor quarter.

## Training rule
{
  "status": "trained",
  "weights": {
    "event_density": 0.06063980028294379,
    "formative_share": 0.05112628231047207,
    "exerted_share": 0.25563141155236035,
    "impact_scope_mean": 0.35992902746572336,
    "category_diversity": 0.2726734783885004
  },
  "centers": {
    "event_density": {
      "negative_median": 0.0,
      "scale": 0.05188390457512271,
      "direction": 1,
      "training_effect": 0.741299
    },
    "formative_share": {
      "negative_median": 0.0,
      "scale": 0.08,
      "direction": 1,
      "training_effect": 0.625
    },
    "exerted_share": {
      "negative_median": 0.0,
      "scale": 0.08,
      "direction": 1,
      "training_effect": 3.125
    },
    "impact_scope_mean": {
      "negative_median": 0.0,
      "scale": 0.25,
      "direction": 1,
      "training_effect": 4.4
    },
    "category_diversity": {
      "negative_median": 0.0,
      "scale": 0.1,
      "direction": 1,
      "training_effect": 3.333333
    }
  },
  "threshold": 6.299322723433534,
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
  "training_balanced_accuracy": 0.708333
}

## Limitations
Federal Register Obama-document volume is an administration-level activity indicator, not a direct measure of Obama's personal decisions. It is used as a contextual quantitative dependent variable and is explicitly lagged one quarter. Event-derived features remain case-specific and are not interpreted causally.

Replay: `python scripts/fetch_quantitative.py && python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run && python scripts/detect_juncture.py`
