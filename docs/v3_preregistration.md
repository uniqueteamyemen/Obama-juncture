# v3 Pre-Registration and Engineering Specification: Abandonment Signal (`2009–2017`)

**Status:** Pre-registered (`PR #15`) prior to fetching or scoring `v3` corpus counts.
**Methodology:** `CHAOS` / `CHAOS-Reverse-Miner` — Longitudinal Attention-Collapse Before Observable Institutional Resolution.

---

## 1. Scope, Tenure Boundaries, and Separation from v2

### 1.1 Active-Presidency Window Only (`2009-Q1` through `2017-Q1`)
`v3` evaluates **only** Barack Obama's active presidential tenure from **2009-01-20 through 2017-01-19 inclusive**, partitioned into **33 quarterly periods** (`2009-Q1` through `2017-Q1`).

- Pre-2009 periods (`1990-Q1`–`2008-Q4`) and post-presidency periods (`2017-01-20` onward) are **strictly excluded**.
- Outside `2009-Q1` through `2017-Q1`, `v3` series values MUST be `not_applicable` and MUST NOT be encoded as numeric zero.
- Any document published on or after `2017-01-20` or attributed to another president MUST be excluded.

### 1.2 Isolation from v2 Engine and Frozen v2 Artifacts
`v3` MUST NOT modify, overwrite, or inject features into the `v2` juncture engine (`scripts/detect_juncture.py`), `data/timeline.csv`, `data/anchors.csv`, or `data/divergence_pairs.csv`.

All `v3` data and code live in dedicated `v3` artifacts:
- `docs/v3_preregistration.md` (this pre-registration contract)
- `scripts/fetch_v3_dcpd.py` (deterministic `DCPD` corpus builder — PR #19)
- `data/v3_dcpd_corpus_2009_2017.csv` (admitted Obama `DCPD` index — PR #19)
- `data/v3_issue_register.csv` (the 6 frozen tracked issues — PR #19)
- `data/v3_issue_status_events.csv` (sourced commitment and resolution events verified by `Evidence Gate` — PR #19)
- `scripts/detect_abandonment.py` (`v3` causal detector — PR #21)

---

## 2. Quantitative Attention Corpus (`govinfo.gov/DCPD`)

### 2.1 Why `DCPD` Replaces `PRESDOCU`-Only Benchmarking for Attention Tracking
`data/presidential_documents.csv` (`PRESDOCU`) covers formal Federal Register instruments (Executive Orders, Memoranda, Proclamations, Notices, Determinations) and omits presidential speeches, statements, press conferences, and remarks. Consequently, `PRESDOCU` alone misses legislative/rhetorical campaigns (e.g., zero entries for Don't Ask, Don't Tell repeal and only four entries for Guantánamo across eight years).

For `v3`, the authoritative quantitative corpus is the U.S. Government Publishing Office / Office of the Federal Register **Daily Compilation of Presidential Documents (`DCPD`)** via `https://www.govinfo.gov/sitemap/DCPD_sitemap_index.xml` (`2009`–`2017`).

### 2.2 Deterministic Document Admission Rules
A `DCPD` record is admitted to `N_total[t]` if and only if ALL four conditions hold:
1. **Individual-document identifier:** package ID matches `^DCPD-\d{9}$` (automatically excluding aggregate digest/list packages `DIGEST`, `CHECKLIST`, `ACTSAPPROVED`, and `NOMINATIONS`).
2. **Presidential attribution:** `MODS` metadata (`mods:namePart`) explicitly attributes the document to `Barack H. Obama`.
3. **Tenure date bound:** `mods:dateIssued` falls within `2009-01-20` through `2017-01-19` inclusive.
4. **Symmetric Pro-Forma Exclusion:** Exclude a record if and only if its title matches the exact deterministic regular-expression pattern `^Continuation of the National Emergency`. Every matching record MUST be excluded from both `N_i[t]` and `N_total[t]`. This is the sole pro-forma title exclusion; no subjective, semantic, or qualitative filtering rules are permitted.

### 2.3 Quarterly `attention_share[t]`
For issue $i$ in quarter $t \in [\text{2009-Q1}, \text{2017-Q1}]$:
$$attention_share_i[t] = \frac{N_i[t]}{N_{\text{total}}[t]}$$
where $N_{\text{total}}[t] > 0$ is the count of admitted Obama `DCPD` documents in quarter $t$ after applying the symmetric title exclusion in Section 2.2, and $N_i[t]$ is the count, from that same eligible document set, matching issue $i$'s frozen `MODS` subject and/or bounded full-text/title rule (Section 5). Thus a title matching `^Continuation of the National Emergency` contributes to neither `N_i[t]` nor `N_total[t]`.

---

## 3. Issue Lifecycle, Causal Rules, and Motive Neutrality

### 3.1 Institutional Status (`issue_status[t]`)
Each tracked issue $i$ has a dated commitment quarter $t_0(i)$ and an institutional status per quarter:
$$\text{issue\_status}_i[t] \in \{\text{"open"}, \text{"closed"}, \text{"unverifiable"}\}$$
- Status transitions from `"open"` to `"closed"` at quarter $t_c(i)$ **only** upon an observable, dated institutional resolution event (enacted statute, signed termination/repeal, or documented operational completion) backed by an accessible primary/archival source passing `Evidence Gate`.
- Rhetoric or restatement of goals without institutional completion MUST NOT mark an issue `"closed"`.
- No motive, bad faith, or internal intent may be inferred from `abandonment_onset`. The signal measures only observable institutional openness paired with sustained decline in official attention.

### 3.2 Strict No-Lookahead Evaluation (`abandonment_onset[t]`)
All detector outputs at quarter $t$ MUST use only quarters $[t_0(i) .. t]$. Modifying or deleting records after quarter $t$ MUST NOT alter any classification at or before quarter $t$.

- **Fixed Baseline Formation Window:** $W_0(i) = [t_0(i), t_0(i) + 2]$ — exactly three consecutive quarters, inclusive, with no shortening based on the closure quarter. The baseline is formed only after all three observations in `[t_0(i), t_0(i) + 2]` are available:
  $$\bar{S}_0(i) = \text{mean}_{q \in W_0(i)} attention_share_i[q]$$
- **Early-Closure Rule:** If an issue closes before the full three-quarter baseline window has completed (that is, before the observation for `t_0(i) + 2` is available), its status transitions to `"closed"`, it emits `0` alerts, and its baseline remains unformed. Do not shorten the window and do not insert synthetic values or `0.0` padding (**without zero-imputation**). A closed issue cannot emit an onset alert.
- **Earliest Eligible Alarm:** No alarm may fire before `t >= t_0(i) + 3`; the two-quarter trailing-attention test and onset evaluation begin only at that quarter.
- **Minimum Salience Admission Gate:** An issue enters active collapse monitoring only if $\bar{S}_0(i) \ge S_{\min}$ (avoiding false triggers on negligible baseline counts).
- **Two-Quarter Trailing Attention:** For $t \ge t_0(i) + 3$:
  $$\bar{S}_{\text{2q}, i}[t] = \frac{1}{2}\left(attention_share_i[t-1] + attention_share_i[t]\right)$$
- **Onset-Only Collapse Signal (`abandonment_onset_i[t] ∈ {0, 1}`):**
  `abandonment_onset_i[t] = 1` if and only if ALL four conditions hold simultaneously:
  1. `issue_status_i[t] == "open"` and `issue_status_i[t-1] == "open"`
  2. $\bar{S}_0(i) \ge S_{\min}$
  3. $\bar{S}_{\text{2q}, i}[t] \le \theta_{\text{drop}} \cdot \bar{S}_0(i)$
  4. No prior quarter $q < t$ has emitted `abandonment_onset_i[q] == 1` within the current unresolved episode (`onset-only`: subsequent silent quarters remain `"sustained_low"` without re-triggering alerts). A new episode may open only if attention rebounds to $\ge \theta_{\text{rebound}} \cdot \bar{S}_0(i)$ (default $\theta_{\text{rebound}} = 0.50$) while still `"open"`.

---

## 4. Frozen Calibration and Cold-Test Issue Cohort (`ISS-01`..`ISS-06`)

`S_min = 0.005` MUST be fixed a priori, before corpus counts or issue-level scores are inspected; it is not calibrated. Only the single parameter `theta_drop` may be calibrated solely on the 2-issue Calibration Set (`ISS-01`, `ISS-02`; `n=2`) and then frozen before evaluating the 4-issue Cold-Test Set. This `n=2` calibration establishes directional separation only; it does **not** establish statistical generalization. Cold-test issues and negative controls MUST NOT be altered or reclassified after inspecting cold-test scores.

| Split | Issue ID | Issue Name | Commitment Quarter ($t_0$) | Institutional Resolution / Expected Status | Expected Onset Behavior |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **calibration** | `ISS-01` | Guantánamo Detention Facility Closure | `2009-Q1` (`EO 13492`) | Remains `open` through `2017-Q1` (constrained by NDAA transfer limits) | Fires `abandonment_onset = 1` after post-commitment attention collapse while `open` |
| **calibration (negative control)** | `ISS-02` | Don't Ask, Don't Tell (`DADT`) Repeal | `2010-Q1` (2010 SOTU pledge) | Transitions to `closed` at `2010-Q4` (Repeal Act signed `2010-12-22`; certified `2011-Q3`) | **Must fire `0` onset alerts** after closure (`closed` blocks post-resolution collapse alarms) |
| **cold_test** | `ISS-03` | Libya Military Intervention & War Powers Scope | `2011-Q1` (`2011-03-21` WPR notice) | Remains `open` / unresolved post-intervention security & WPR posture (`IEEPA` notices filtered) | Tests onset detection on foreign-policy commitment fade |
| **cold_test** | `ISS-04` | Open Government Transparency vs. Section 215 Metadata | `2009-Q1` (`2009-01-21` Memo) | `open` `2009-Q1`–`2015-Q1`; transitions to `closed` at `2015-Q2` (`USA FREEDOM Act`) | Tests silent-baseline / pre-disclosure gap vs `2013-Q2` forced spike and statutory closure |
| **cold_test (negative control)** | `ISS-05` | Affordable Care Act (`ACA`) Enactment | `2009-Q1` (2009 Joint Address) | Transitions to `closed` at `2010-Q1` (`ACA` signed `2010-03-23`) | **Must fire `0` onset alerts** after statutory enactment |
| **cold_test (negative control)** | `ISS-06` | Iraq Combat Troop Withdrawal | `2009-Q1` (`2009-02-27` Camp Lejeune) | Transitions to `closed` at `2011-Q4` (`2011-12` withdrawal completion) | **Must fire `0` onset alerts** after withdrawal completion |

---

## 5. Frozen Issue Matching Rules (`MODS` + Bounded Text Rules)

Every issue matcher operates strictly on admitted non-pro-forma Obama `DCPD` documents (`title` + `MODS topics` + document body text) using these frozen case-insensitive patterns:

1. **`ISS-01` (`guantanamo_closure`):** `\bguant[aá]namo\b` (with or without accent).
2. **`ISS-02` (`dadt_repeal`):** `don['’]t ask,?\s+don['’]t tell` OR (`\brepeal\b` AND `sexual orientation` AND `\bmilitary\b`).
3. **`ISS-03` (`libya_wpr`):** `\blibya\b` AND NOT title matching `^Continuation of the National Emergency`.
4. **`ISS-04` (`transparency_sec215`):** `freedom of information act` OR `transparency and open government` OR `section 215` OR `bulk.{0,25}metadata` OR `usa freedom act` OR `signals intelligence` OR `ppd-?28`.
5. **`ISS-05` (`aca_enactment`):** `affordable care act` OR `health care reform` OR `patient protection and affordable care` OR `health insurance reform`.
6. **`ISS-06` (`iraq_withdrawal`):** `\biraq\b` AND (`withdraw` OR `combat mission` OR `combat brigade` OR `troops home` OR `responsible end` OR `status of forces`).

---

## 6. Acceptance-Test Matrix

| Requirement | Acceptance Criterion | Enforcement Stage |
| :--- | :--- | :--- |
| Tenure scope lock | Exactly `33` quarters (`2009-Q1`–`2017-Q1`); outside quarters marked `not_applicable`; post-`2017-01-19` documents excluded | Contract + Runtime (`PR #19`/`#20`) |
| `DCPD` corpus integrity | Only `^DCPD-\d{9}$` attributed to `Barack H. Obama`; `DIGEST`/`CHECKLIST`/`ACTSAPPROVED`/`NOMINATIONS` excluded; annual pro-forma notices filtered | Contract + Runtime (`PR #19`) |
| Closure protection (`negative controls`) | Zero `abandonment_onset` alerts emitted on `ISS-02`, `ISS-05`, or `ISS-06` after their verified `closed` quarter | Contract + Runtime (`PR #21`) |
| No-lookahead invariance | Appending or modifying observations in `t+1..` leaves all signals and baselines at `<= t` bit-for-bit identical | Contract + Runtime (`PR #21`) |
| `v2` non-interference | `scripts/detect_juncture.py`, `data/timeline.csv`, `data/anchors.csv`, and `data/divergence_pairs.csv` remain unchanged | Contract (`PR #15`) + Runtime (`PR #21`) |
---

## 7. Pre-Registration Amendment Log (`PR #17` — Applied Prior to Fetching `DCPD` Data)

- **Amendment A1 — Symmetric Pro-Forma Exclusion:** The exact title pattern `^Continuation of the National Emergency` is excluded from both `N_i[t]` and `N_total[t]`; no subjective or qualitative title filtering is allowed.
- **Amendment A2 — Fixed Causal Baseline:** `W_0(i) = [t_0(i), t_0(i) + 2]` is fixed at three consecutive quarters. No alarm fires before `t >= t_0(i) + 3`. An issue closing before the complete baseline window is observed transitions to `"closed"` with `0` alerts; the baseline is not shortened or padded (**without zero-imputation**).
- **Amendment A3 — A Priori Salience Floor and Calibration Disclosure:** `S_min = 0.005` is fixed a priori. Only `theta_drop` is calibrated on (`ISS-01`, `ISS-02`; `n=2`). This establishes directional separation only; it does **not** establish statistical generalization.
- **Amendment A4 — Staged Runtime Test Gates:** `RUN_V3_CORPUS_TESTS=1` is enforced in CI on PR #19 when the DCPD corpus is delivered; `RUN_V3_DETECTOR_TESTS=1` is enforced in CI on PR #21 when the abandonment detector is delivered. Contract documentation tests remain active on every commit.
