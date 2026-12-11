# v3 Abandonment Signal — Deterministic Audit Report

## Scope and corpus

- Presidency window: 2009-01-20 through 2017-01-19 (2009-Q1..2017-Q1; 33 quarters).
- Admitted DCPD rows: 7771; quarters represented: 33.
- Frozen cohort: 6 issues; calibration n=2; cold-test n=4.
- The exact pro-forma title prefix was defensively excluded from both the issue numerator and denominator.

## Frozen parameters

- S_min = 0.005 (a priori; not calibrated).
- theta_drop = 0.25 (frozen across full and truncated evaluations).
- theta_rebound = 0.50.

## Issue outcomes

| Issue | Split | Baseline S0 | Onset quarters | Resolution quarter |
|---|---|---:|---|---|
| ISS-01 | calibration | 0.034508 | 2010-Q2, 2014-Q1 | unresolved |
| ISS-02 | calibration | 0.016687 | none | 2010-Q4 |
| ISS-03 | cold_test | 0.083906 | 2015-Q1 | unresolved |
| ISS-04 | cold_test | 0.006147 | 2010-Q2, 2011-Q3, 2012-Q4 | 2015-Q2 |
| ISS-05 | cold_test | 0.143727 | none | 2010-Q1 |
| ISS-06 | cold_test | 0.024532 | none | 2011-Q4 |

## Calibration-pair diagnostic (ISS-01, ISS-02; n=2)

- ISS-01 first onset: 2010-Q2 (trailing ratio 0.174926). The observed ISS-01 directional threshold interval selecting that first onset without earlier alerts is [0.174926, 0.623165); theta_drop=0.25 is inside this interval.
- ISS-02 has 0 eligible open post-baseline two-quarter windows. Its first possible detector quarter is 2010-Q4, also its verified closure quarter; its zero-alert outcome tests the closure guard, not an independent negative-side threshold bound.
- The calibration pair therefore provides only directional/descriptive evidence. With n=2, this does not establish a statistical estimate or statistical generalization.

## Cold-test outcomes (ISS-03..ISS-06)

- ISS-03: baseline S0=0.083906; onset=2015-Q1; terminal status=open.
- ISS-04: baseline S0=0.006147; onset=2010-Q2, 2011-Q3, 2012-Q4; terminal status=closed at 2015-Q2.
- ISS-05: baseline S0=0.143727; onset=none; terminal status=closed at 2010-Q1.
- ISS-06: baseline S0=0.024532; onset=none; terminal status=closed at 2011-Q4.

## Negative-control closure verification

| Issue | Verified closure quarter | Post-closure onset alerts |
|---|---|---:|
| ISS-02 | 2010-Q4 | 0 |
| ISS-05 | 2010-Q1 | 0 |
| ISS-06 | 2011-Q4 | 0 |

ISS-02, ISS-05, and ISS-06 emitted zero onset alerts in closed quarters; closure is checked before onset evaluation.

## Salience-floor disclosure

S_min=0.005 was fixed a priori. 6 of 6 observed baselines met the floor; the threshold was not tuned against outcomes.

## No motive inference

The signal describes only observable official-document attention alongside the registered institutional lifecycle. It does not infer motive, intent, bad faith, concealment, or a causal explanation for attention decline.
