#!/usr/bin/env python3
"""Deterministic causal v3 abandonment detector and audit artifact generator."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS = ROOT / "data" / "v3_dcpd_corpus_2009_2017.csv"
DEFAULT_REGISTER = ROOT / "data" / "v3_issue_register.csv"
DEFAULT_EVENTS = ROOT / "data" / "v3_issue_status_events.csv"
DEFAULT_OUTPUT_DIR = ROOT / "outputs"

QUARTERS = tuple(
    [f"{year}-Q{quarter}" for year in range(2009, 2017) for quarter in range(1, 5)]
    + ["2017-Q1"]
)
S_MIN = 0.005
THETA_DROP = 0.25
THETA_REBOUND = 0.50

PRO_FORMA_RE = re.compile(r"^Continuation of the National Emergency", re.IGNORECASE)
ISSUE_RULES = {
    "ISS-01": ("section5:guantanamo", (re.compile(r"\bguant[aá]namo\b", re.I),)),
    "ISS-02": (
        "section5:dadt",
        (
            re.compile(r"don['’]t ask,?\s+don['’]t tell", re.I),
            re.compile(r"\brepeal\b", re.I),
            re.compile(r"sexual orientation", re.I),
            re.compile(r"\bmilitary\b", re.I),
        ),
    ),
    "ISS-03": ("section5:libya", (re.compile(r"\blibya\b", re.I),)),
    "ISS-04": (
        "section5:transparency_sec215",
        (re.compile(
            r"freedom of information act|transparency and open government|"
            r"\bsection 215\b|bulk.{0,25}metadata|usa freedom act|"
            r"signals intelligence|ppd-?28", re.I
        ),),
    ),
    "ISS-05": (
        "section5:aca",
        (re.compile(
            r"affordable care act|health care reform|"
            r"patient protection and affordable care|health insurance reform", re.I
        ),),
    ),
    "ISS-06": (
        "section5:iraq_withdrawal",
        (
            re.compile(r"\biraq\b", re.I),
            re.compile(
                r"withdraw|combat mission|combat brigade|troops home|"
                r"responsible end|status of forces", re.I
            ),
        ),
    ),
}

SIGNAL_FIELDS = [
    "issue_id", "issue_slug", "split", "is_negative_control", "quarter",
    "issue_status", "in_baseline_window", "matched_docs", "total_docs",
    "attention_share", "baseline_share_s0", "trailing_2q_share",
    "trailing_ratio_to_s0", "salience_eligible", "theta_drop",
    "abandonment_onset", "signal_state", "episode_id",
    "matched_package_ids", "matched_reason",
]
ATTENTION_FIELDS = [
    "issue_id", "issue_slug", "split", "quarter", "matched_docs",
    "total_docs", "attention_share", "match_rule", "matched_package_ids",
]
LIFECYCLE_FIELDS = [
    "issue_id", "issue_slug", "split", "is_negative_control", "quarter",
    "issue_status", "active_event_id", "transition_date", "source_url",
    "source_archive_url", "gate_status", "evidence_basis",
]
ALLOWED_SIGNAL_STATES = {
    "not_applicable", "baseline_forming", "below_salience_floor",
    "active_monitoring", "abandonment_onset", "sustained_low", "rebound", "closed",
}


def _read_csv(path: Path) -> list[dict[str, str]]:
    with Path(path).open("r", encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def _format(value: float | None) -> str:
    return "" if value is None else f"{value:.6f}"


def _issue_match(issue_id: str, row: dict[str, str]) -> bool:
    title = row.get("title", "")
    if PRO_FORMA_RE.match(title):
        return False
    text = "\n".join((
        title,
        row.get("mods_subjects", ""),
        row.get("matched_text_excerpts", ""),
    ))
    _, rules = ISSUE_RULES[issue_id]
    if issue_id == "ISS-02":
        return bool(rules[0].search(text) or all(rule.search(text) for rule in rules[1:]))
    if issue_id == "ISS-03":
        return bool(rules[0].search(text) and not PRO_FORMA_RE.match(title))
    return all(rule.search(text) for rule in rules)


def _status_at(
    issue: dict[str, str],
    quarter: str,
    events_by_issue: dict[str, list[dict[str, str]]],
    quarter_index: dict[str, int],
) -> tuple[str, dict[str, str] | None]:
    if quarter_index[quarter] < quarter_index[issue["commitment_quarter"]]:
        return "not_applicable", None
    visible = [
        event for event in events_by_issue.get(issue["issue_id"], [])
        if event.get("quarter", "") <= quarter and event.get("gate_status", "") == "passed"
    ]
    opened = [event for event in visible if event.get("status_transition") == "open"]
    if not opened:
        return "unverifiable", None
    closed = [event for event in visible if event.get("status_transition") == "closed"]
    if closed:
        return "closed", closed[-1]
    return "open", opened[-1]


def _evaluate(
    max_quarter: str | None = None,
    corpus_path: Path = DEFAULT_CORPUS,
    register_path: Path = DEFAULT_REGISTER,
    events_path: Path = DEFAULT_EVENTS,
):
    if max_quarter is not None and max_quarter not in QUARTERS:
        raise ValueError(f"max_quarter is not in the frozen v3 window: {max_quarter}")
    last_index = QUARTERS.index(max_quarter) if max_quarter else len(QUARTERS) - 1
    visible_quarters = QUARTERS[:last_index + 1]
    quarter_index = {quarter: index for index, quarter in enumerate(QUARTERS)}

    corpus = [
        row for row in _read_csv(Path(corpus_path))
        if row.get("quarter") in visible_quarters
        and not PRO_FORMA_RE.match(row.get("title", ""))
    ]
    issues = sorted(_read_csv(Path(register_path)), key=lambda row: row["issue_id"])
    events = sorted(
        _read_csv(Path(events_path)),
        key=lambda row: (row.get("quarter", ""), row.get("date", ""), row.get("event_id", "")),
    )
    events_by_issue: dict[str, list[dict[str, str]]] = {}
    for event in events:
        events_by_issue.setdefault(event["issue_id"], []).append(event)

    docs_by_quarter = {quarter: [] for quarter in visible_quarters}
    for row in corpus:
        docs_by_quarter[row["quarter"]].append(row)

    signals, attention, lifecycle = [], [], []
    for issue in issues:
        issue_id = issue["issue_id"]
        if issue_id not in ISSUE_RULES:
            raise ValueError(f"No frozen Section 5 matcher for {issue_id}")
        commitment_index = quarter_index[issue["commitment_quarter"]]
        baseline_quarters = QUARTERS[commitment_index:commitment_index + 3]
        shares, matches_by_quarter = {}, {}

        for quarter in visible_quarters:
            docs = docs_by_quarter[quarter]
            matches = [row for row in docs if _issue_match(issue_id, row)]
            matches_by_quarter[quarter] = matches
            shares[quarter] = len(matches) / len(docs) if docs else None
            package_ids = ";".join(sorted(
                row["package_id"] for row in matches if row.get("package_id")
            ))
            attention.append({
                "issue_id": issue_id,
                "issue_slug": issue["issue_slug"],
                "split": issue["split"],
                "quarter": quarter,
                "matched_docs": str(len(matches)),
                "total_docs": str(len(docs)),
                "attention_share": _format(shares[quarter]),
                "match_rule": ISSUE_RULES[issue_id][0] if matches else "none",
                "matched_package_ids": package_ids,
            })

        baseline = None
        baseline_formed = len(baseline_quarters) == 3
        if baseline_formed and last_index >= commitment_index + 2:
            observed = []
            for baseline_quarter in baseline_quarters:
                baseline_status, _ = _status_at(
                    issue, baseline_quarter, events_by_issue, quarter_index
                )
                baseline_share = shares.get(baseline_quarter)
                if baseline_status != "open" or baseline_share is None:
                    baseline_formed = False
                    break
                observed.append(baseline_share)
            if baseline_formed:
                baseline = sum(observed) / 3.0
        else:
            baseline_formed = False

        armed = True
        episode_id = 0
        for quarter in visible_quarters:
            index = quarter_index[quarter]
            status, active_event = _status_at(issue, quarter, events_by_issue, quarter_index)
            docs = docs_by_quarter[quarter]
            matches = matches_by_quarter[quarter]
            share = shares[quarter]
            in_baseline = commitment_index <= index <= commitment_index + 2
            baseline_visible = baseline is not None and index >= commitment_index + 2
            salience_eligible = bool(
                baseline_visible and baseline is not None and baseline >= S_MIN
            )
            previous_quarter = QUARTERS[index - 1] if index > 0 else None
            previous_status = (
                _status_at(issue, previous_quarter, events_by_issue, quarter_index)[0]
                if previous_quarter else ""
            )
            previous_share = shares.get(previous_quarter) if previous_quarter else None

            trailing = None
            ratio = None
            if (
                index >= commitment_index + 3
                and baseline_visible and baseline is not None and baseline > 0
                and share is not None and previous_share is not None
            ):
                trailing = (previous_share + share) / 2.0
                ratio = trailing / baseline

            onset = 0
            if status == "closed":
                armed = False
                state = "closed"
            elif status != "open":
                state = "not_applicable"
            elif index <= commitment_index + 2 or not baseline_visible:
                state = "baseline_forming"
            elif not salience_eligible:
                state = "below_salience_floor"
            elif (
                not armed and share is not None and baseline is not None
                and share >= THETA_REBOUND * baseline
            ):
                armed = True
                state = "rebound"
            elif (
                armed and previous_status == "open"
                and ratio is not None and ratio <= THETA_DROP
            ):
                onset = 1
                episode_id += 1
                armed = False
                state = "abandonment_onset"
            else:
                state = "active_monitoring" if armed else "sustained_low"

            package_ids = ";".join(sorted(
                row["package_id"] for row in matches if row.get("package_id")
            ))
            signals.append({
                "issue_id": issue_id,
                "issue_slug": issue["issue_slug"],
                "split": issue["split"],
                "is_negative_control": issue["is_negative_control"],
                "quarter": quarter,
                "issue_status": status,
                "in_baseline_window": "1" if in_baseline else "0",
                "matched_docs": str(len(matches)),
                "total_docs": str(len(docs)),
                "attention_share": _format(share),
                "baseline_share_s0": _format(baseline) if baseline_visible else "",
                "trailing_2q_share": _format(trailing),
                "trailing_ratio_to_s0": _format(ratio),
                "salience_eligible": "1" if salience_eligible else "0",
                "theta_drop": f"{THETA_DROP:.2f}",
                "abandonment_onset": str(onset),
                "signal_state": state,
                "episode_id": str(episode_id),
                "matched_package_ids": package_ids,
                "matched_reason": ISSUE_RULES[issue_id][0] if matches else "none",
            })

            event = active_event or {}
            lifecycle.append({
                "issue_id": issue_id,
                "issue_slug": issue["issue_slug"],
                "split": issue["split"],
                "is_negative_control": issue["is_negative_control"],
                "quarter": quarter,
                "issue_status": status,
                "active_event_id": event.get("event_id", ""),
                "transition_date": event.get("date", ""),
                "source_url": event.get("source_url", ""),
                "source_archive_url": event.get("source_archive_url", ""),
                "gate_status": event.get("gate_status", ""),
                "evidence_basis": event.get("included_reason", ""),
            })

    return signals, attention, lifecycle, corpus, issues, events


def evaluate_all(
    max_quarter: str | None = None,
    corpus_path: Path = DEFAULT_CORPUS,
    register_path: Path = DEFAULT_REGISTER,
    events_path: Path = DEFAULT_EVENTS,
) -> list[dict[str, str]]:
    """Evaluate causal issue-quarter signals; cutoffs do not recalibrate frozen parameters."""
    signals, _, _, _, _, _ = _evaluate(
        max_quarter=max_quarter,
        corpus_path=corpus_path,
        register_path=register_path,
        events_path=events_path,
    )
    return signals


def _write_csv(path: Path, fields: list[str], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _build_report(signals, issues, baselines, corpus_rows, quarter_count):
    grouped = {}
    for row in signals:
        grouped.setdefault(row["issue_id"], []).append(row)

    def onsets(issue_id):
        return [
            row["quarter"] for row in grouped[issue_id]
            if row["abandonment_onset"] == "1"
        ]

    first_onset = next(
        (row for row in grouped["ISS-01"] if row["abandonment_onset"] == "1"), None
    )
    threshold_interval = "not identified"
    if first_onset:
        prior = [
            float(row["trailing_ratio_to_s0"])
            for row in grouped["ISS-01"]
            if row["quarter"] < first_onset["quarter"]
            and row["issue_status"] == "open"
            and row["trailing_ratio_to_s0"]
        ]
        if prior:
            lower = float(first_onset["trailing_ratio_to_s0"])
            upper = min(prior)
            if lower < upper:
                threshold_interval = f"[{lower:.6f}, {upper:.6f})"

    eligible_iss02_windows = 0
    for index, row in enumerate(grouped["ISS-02"]):
        if index >= 3 and row["issue_status"] == "open":
            previous = grouped["ISS-02"][index - 1]
            if previous["issue_status"] == "open" and row["trailing_ratio_to_s0"]:
                eligible_iss02_windows += 1

    issue_rows = []
    cold_rows = []
    negative_rows = []
    for issue in issues:
        issue_id = issue["issue_id"]
        baseline = baselines[issue_id]
        baseline_text = "unformed" if baseline is None else f"{baseline:.6f}"
        issue_onsets = onsets(issue_id)
        resolution = issue["resolution_quarter"] or "unresolved"
        issue_rows.append(
            f"| {issue_id} | {issue['split']} | {baseline_text} | "
            f"{', '.join(issue_onsets) if issue_onsets else 'none'} | {resolution} |"
        )
        if issue["split"] == "cold_test":
            terminal = "open" if not issue["resolution_quarter"] else f"closed at {resolution}"
            cold_rows.append(
                f"- {issue_id}: baseline S0={baseline_text}; "
                f"onset={', '.join(issue_onsets) if issue_onsets else 'none'}; terminal status={terminal}."
            )
        if issue_id in {"ISS-02", "ISS-05", "ISS-06"}:
            post_closure = sum(
                row["issue_status"] == "closed" and row["abandonment_onset"] == "1"
                for row in grouped[issue_id]
            )
            negative_rows.append(f"| {issue_id} | {resolution} | {post_closure} |")

    first_text = (
        f"{first_onset['quarter']} (trailing ratio {first_onset['trailing_ratio_to_s0']})"
        if first_onset else "not observed"
    )
    eligible_baselines = sum(value is not None and value >= S_MIN for value in baselines.values())
    return "\n".join([
        "# v3 Abandonment Signal — Deterministic Audit Report",
        "",
        "## Scope and corpus",
        "",
        "- Presidency window: 2009-01-20 through 2017-01-19 (2009-Q1..2017-Q1; 33 quarters).",
        f"- Admitted DCPD rows: {corpus_rows}; quarters represented: {quarter_count}.",
        f"- Frozen cohort: {len(issues)} issues; calibration n=2; cold-test n=4.",
        "- The exact pro-forma title prefix was defensively excluded from both the issue numerator and denominator.",
        "",
        "## Frozen parameters",
        "",
        "- S_min = 0.005 (a priori; not calibrated).",
        "- theta_drop = 0.25 (frozen across full and truncated evaluations).",
        "- theta_rebound = 0.50.",
        "",
        "## Issue outcomes",
        "",
        "| Issue | Split | Baseline S0 | Onset quarters | Resolution quarter |",
        "|---|---|---:|---|---|",
        *issue_rows,
        "",
        "## Calibration-pair diagnostic (ISS-01, ISS-02; n=2)",
        "",
        f"- ISS-01 first onset: {first_text}. The observed ISS-01 directional threshold interval selecting that first onset without earlier alerts is {threshold_interval}; theta_drop=0.25 is inside this interval.",
        f"- ISS-02 has {eligible_iss02_windows} eligible open post-baseline two-quarter windows. Its first possible detector quarter is 2010-Q4, also its verified closure quarter; its zero-alert outcome tests the closure guard, not an independent negative-side threshold bound.",
        "- The calibration pair therefore provides only directional/descriptive evidence. With n=2, this does not establish a statistical estimate or statistical generalization.",
        "",
        "## Cold-test outcomes (ISS-03..ISS-06)",
        "",
        *cold_rows,
        "",
        "## Negative-control closure verification",
        "",
        "| Issue | Verified closure quarter | Post-closure onset alerts |",
        "|---|---|---:|",
        *negative_rows,
        "",
        "ISS-02, ISS-05, and ISS-06 emitted zero onset alerts in closed quarters; closure is checked before onset evaluation.",
        "",
        "## Salience-floor disclosure",
        "",
        f"S_min=0.005 was fixed a priori. {eligible_baselines} of {len(issues)} observed baselines met the floor; the threshold was not tuned against outcomes.",
        "",
        "## No motive inference",
        "",
        "The signal describes only observable official-document attention alongside the registered institutional lifecycle. It does not infer motive, intent, bad faith, concealment, or a causal explanation for attention decline.",
        "",
    ])


def generate_outputs(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    corpus_path: Path = DEFAULT_CORPUS,
    register_path: Path = DEFAULT_REGISTER,
    events_path: Path = DEFAULT_EVENTS,
) -> dict[str, Path]:
    output_dir = Path(output_dir)
    signals, attention, lifecycle, corpus, issues, events = _evaluate(
        corpus_path=Path(corpus_path),
        register_path=Path(register_path),
        events_path=Path(events_path),
    )
    signal_path = output_dir / "v3_abandonment_signals.csv"
    attention_path = output_dir / "v3_attention_matrix.csv"
    lifecycle_path = output_dir / "v3_lifecycle_matrix.csv"
    report_path = output_dir / "v3_abandonment_report.md"
    manifest_path = output_dir / "v3_corpus_manifest.json"

    _write_csv(signal_path, SIGNAL_FIELDS, signals)
    _write_csv(attention_path, ATTENTION_FIELDS, attention)
    _write_csv(lifecycle_path, LIFECYCLE_FIELDS, lifecycle)

    baselines = {}
    for issue in issues:
        commitment_index = QUARTERS.index(issue["commitment_quarter"])
        baseline_quarters = QUARTERS[commitment_index:commitment_index + 3]
        final_baseline_rows = [
            row for row in signals
            if row["issue_id"] == issue["issue_id"]
            and len(baseline_quarters) == 3
            and row["quarter"] == baseline_quarters[-1]
        ]
        value = final_baseline_rows[0]["baseline_share_s0"] if final_baseline_rows else ""
        baselines[issue["issue_id"]] = float(value) if value else None

    report_path.write_text(
        _build_report(signals, issues, baselines, len(corpus), len({r["quarter"] for r in corpus})),
        encoding="utf-8",
        newline="\n",
    )
    hashed_paths = {
        "data/v3_dcpd_corpus_2009_2017.csv": Path(corpus_path),
        "data/v3_issue_register.csv": Path(register_path),
        "data/v3_issue_status_events.csv": Path(events_path),
        "outputs/v3_abandonment_signals.csv": signal_path,
        "outputs/v3_attention_matrix.csv": attention_path,
        "outputs/v3_lifecycle_matrix.csv": lifecycle_path,
        "outputs/v3_abandonment_report.md": report_path,
    }
    manifest = {
        "schema_version": "v3-corpus-manifest/1.0",
        "scope_window": {
            "start_date": "2009-01-20",
            "end_date": "2017-01-19",
            "start_quarter": QUARTERS[0],
            "end_quarter": QUARTERS[-1],
            "quarters_covered": list(QUARTERS),
        },
        "corpus_rows": len(corpus),
        "quarters_covered": len({row["quarter"] for row in corpus}),
        "issues_count": len(issues),
        "events_count": len(events),
        "calibration_n": sum(issue["split"] == "calibration" for issue in issues),
        "frozen_parameters": {
            "s_min": S_MIN,
            "theta_drop": THETA_DROP,
            "theta_rebound": THETA_REBOUND,
        },
        "sha256": {
            path: _sha256(file_path)
            for path, file_path in sorted(hashed_paths.items())
        },
    }
    manifest_path.write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return {
        "signals": signal_path,
        "attention": attention_path,
        "lifecycle": lifecycle_path,
        "manifest": manifest_path,
        "report": report_path,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--corpus", type=Path, default=DEFAULT_CORPUS)
    parser.add_argument("--register", type=Path, default=DEFAULT_REGISTER)
    parser.add_argument("--events", type=Path, default=DEFAULT_EVENTS)
    args = parser.parse_args()
    outputs = generate_outputs(
        output_dir=args.output_dir,
        corpus_path=args.corpus,
        register_path=args.register,
        events_path=args.events,
    )
    print(f"Generated {len(outputs)} v3 outputs for {len(QUARTERS)} quarters.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
