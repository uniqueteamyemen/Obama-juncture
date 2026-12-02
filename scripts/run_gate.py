#!/usr/bin/env python3
"""Structural/source-access gate. It does not verify historical truth or source semantics."""
from __future__ import annotations
import argparse, csv, json, re, sys, time, urllib.request
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlparse, quote

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "outputs"
BANNED = ("أدى إلى", "بسبب", "نتج عنه", "فشل", "نجح", "كارثي", "عبقري", "ساهم في",
          "led to", "caused by", "resulted in", "failed", "succeeded", "catastrophic", "brilliant")
ALLOWED = {
    "date_precision": {"day", "month", "quarter", "year", "approximate"},
    "decision_type": {"formative", "exerted", "bidirectional"},
    "decision_actor": {"Obama", "Obama+others", "External", "Congress", "Court", "Foreign_Leader", "Voters"},
    "impact_scope": {"personal", "institutional", "national", "international"},
    "category": {"Political", "Economic", "Social", "Security", "Legal", "Personal"},
    "sub_category": {"Speech", "Policy", "Appointment", "Crisis", "Legislation", "Election", "Military_Action", "Agreement", "Statement", "Operation", "Withdrawal", "Executive_Order", "External_Event", "Publication", "Marriage", "Judicial"},
}

@dataclass
class Result:
    record_id: str
    kind: str
    status: str
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    description: str = ""
    source_url: str = ""
    source_access: str = "not_checked"
    archive_url: str = ""

def read_csv(path: Path):
    if not path.exists(): return [], []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])

def valid_date(value: str, precision: str) -> bool:
    value = (value or "").strip()
    try:
        if precision == "day": date.fromisoformat(value); return True
        if precision == "month": return bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value))
        if precision == "quarter": return bool(re.fullmatch(r"\d{4}-Q[1-4]", value))
        if precision == "year": return bool(re.fullmatch(r"\d{4}", value))
        if precision == "approximate": return bool(value)
    except ValueError: return False
    return False

def check_url(url: str, timeout: int = 8) -> tuple[str, str]:
    parsed = urlparse(url or "")
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return "invalid", "source_url is not a valid HTTP(S) URL"
    req = urllib.request.Request(url, headers={"User-Agent": "obama-juncture-evidence-gate/2.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status == 200: return "accessible", ""
            return "unavailable", f"HTTP status {response.status}"
    except Exception as exc:
        return "unavailable", f"URL check failed: {type(exc).__name__}"

def source_registry():
    rows, _ = read_csv(ROOT / "reference" / "source_registry.csv")
    return {r.get("url", "").strip(): r for r in rows if r.get("url", "").strip()}


def find_or_create_archive(url: str) -> str:
    """Return a real Wayback snapshot URL, or empty when no snapshot is confirmed."""
    cdx = "https://web.archive.org/cdx/search/cdx?url=" + quote(url, safe="") + "&output=json&filter=statuscode:200&fl=timestamp,original&collapse=digest"
    try:
        req = urllib.request.Request(cdx, headers={"User-Agent": "obama-juncture-evidence-gate/2.0"})
        rows = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
        if len(rows) > 1:
            stamp, original = rows[1][0], rows[1][1]
            return "https://web.archive.org/web/" + stamp + "/" + original
    except Exception:
        pass
    try:
        req = urllib.request.Request("https://web.archive.org/save/" + url, headers={"User-Agent": "obama-juncture-evidence-gate/2.0"})
        with urllib.request.urlopen(req, timeout=15) as response:
            final_url = response.geturl()
            location = response.headers.get("Content-Location", "")
            if location.startswith("/"): location = "https://web.archive.org" + location
            for candidate in (final_url, location):
                if "web.archive.org/web/" in candidate:
                    return candidate
    except Exception:
        pass
    return ""

def inspect_event(row, registry, check_network, create_archive=False):
    issues, warnings = [], []
    rid = (row.get("event_id") or "").strip()
    desc = (row.get("event_description") or "").strip()
    precision = (row.get("date_precision") or "").strip()
    if not rid: issues.append("event_id missing")
    if not desc: issues.append("event_description missing")
    if any(term.casefold() in desc.casefold() for term in BANNED): issues.append("R1: prohibited causal/evaluative wording")
    if not valid_date(row.get("date", ""), precision): issues.append("date/date_precision invalid or inconsistent")
    for name, allowed in ALLOWED.items():
        if (row.get(name) or "").strip() not in allowed: issues.append(f"invalid or missing {name}")
    if None in row: issues.append("CSV row has extra columns")
    if (row.get("interpretation") or "").strip(): issues.append("R6: interpretation must remain blank")
    if (row.get("source_type") or "").strip() not in {"primary", "secondary", "archive", "biography", "institutional_secondary"}:
        issues.append("invalid or missing source_type")
    if len((row.get("included_reason") or "").strip()) < 16: warnings.append("included_reason missing or too short for review")
    if len((row.get("gate_notes") or "").strip()) < 8: warnings.append("gate_notes missing or too short")
    source = (row.get("source_url") or "").strip()
    if not source: issues.append("source_url missing")
    reg = registry.get(source)
    if not reg: warnings.append("source URL is not registered in reference/source_registry.csv; source hierarchy not established")
    elif str(reg.get("source_level", "")).strip() not in {"1", "2"}:
        warnings.append("registered source is not Level 1 or Level 2")
    access = "not_checked"
    if check_network:
        access, detail = check_url(source)
        if access != "accessible": issues.append(detail or "source URL unavailable")
    else:
        warnings.append("source URL network status not checked; no access pass granted")
    archive = (row.get("source_archive_url") or "").strip()
    if check_network and archive:
        archive_status, _ = check_url(archive)
        if archive_status != "accessible": warnings.append("source_archive_url is not accessible")
    elif check_network and create_archive and source and access == "accessible" and not archive:
        archive = find_or_create_archive(source)
        if not archive: warnings.append("archive snapshot unavailable; manual archive review required")
    elif not check_network:
        warnings.append("archive status not checked")
    if (row.get("source_type") or "").strip() == "secondary": warnings.append("secondary source type: seek/record primary evidence")
    status = "gate:quarantined" if not source or access in {"invalid", "unavailable"} else ("gate:flagged" if issues or warnings else "gate:passed")
    return Result(rid, "event", status, issues, warnings, desc, source, access, archive)

def inspect_claim(row, check_network):
    issues, warnings = [], []
    rid = (row.get("claim_id") or "").strip()
    statement = (row.get("claim_statement") or "").strip()
    source = (row.get("source_url") or "").strip()
    if None in row: issues.append("CSV row has extra columns")
    if not rid: issues.append("claim_id missing")
    if not statement: issues.append("claim_statement missing")
    if any(term.casefold() in statement.casefold() for term in BANNED): issues.append("R1: prohibited causal/evaluative wording")
    if len((row.get("falsifier") or "").strip()) < 8: issues.append("falsifier missing or insufficient")
    # These analytical enrichment fields are optional and non-blocking.
    optional_claim_fields = {
        "dependent_variable": "dependent variable",
        "time_window": "time window",
        "counterfactual_hook": "counterfactual hook",
        "expected_outcome_if_supported": "expected outcome if supported",
        "expected_outcome_if_refuted": "expected outcome if refuted",
    }
    missing_optional = [label for field, label in optional_claim_fields.items()
                        if not (row.get(field) or "").strip()]
    if missing_optional:
        warnings.append("claim incomplete (non-blocking): missing " + ", ".join(missing_optional))
    if not source: issues.append("source_url missing")
    access = "not_checked"
    if check_network and source:
        access, detail = check_url(source)
        if access != "accessible": issues.append(detail or "source URL unavailable")
    elif not check_network:
        warnings.append("source URL network status not checked; no access pass granted")
    status = "gate:quarantined" if access in {"invalid", "unavailable"} or not source else ("gate:flagged" if issues or warnings else "gate:passed")
    return Result(rid, "claim", status, issues, warnings, statement, source, access)

def write_outputs(results):
    OUT.mkdir(exist_ok=True)
    counts = Counter(r.status for r in results)
    flags = Counter(x for r in results for x in r.issues + r.warnings)
    total = len(results); passed = counts["gate:passed"]
    generated = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    summary = {"generated_at": generated, "total": total, "passed": passed,
               "pass_rate": passed / total if total else 0,
               "by_status": dict(counts), "by_issue": dict(flags),
               "scope": "Structural validation and URL accessibility only; not historical truth verification."}
    lines = ["# Gate Summary — الملخص", "", f"Generated: {generated}", f"Records: {total}",
             f"Structural pass rate: {summary['pass_rate']:.1%} ({passed}/{total})", "",
             "> **حدود الحكم:** اجتياز البوابة لا يثبت صحة الواقعة تاريخياً ولا أن المصدر يدعم الوصف دلالياً.", "",
             "## Status distribution", "| Status | Count |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(counts.items())]
    lines += ["", "## Most frequent issues / warnings", "| Finding | Count |", "|---|---:|"]
    lines += [f"| {name} | {count} |" for name, count in flags.most_common()]
    lines += ["", "## Records requiring review"]
    for r in results:
        if r.status != "gate:passed":
            lines.append(f"- **{r.record_id or 'MISSING'}** ({r.kind}, {r.status}): " + "; ".join(r.issues + r.warnings))
    lines += ["", "## Gate boundary",
              "- This run checks schema, controlled values, neutral wording, source registry metadata, and URL/archive accessibility.",
              "- It does not perform semantic source reading, independent corroboration, contradiction search, or historical fact adjudication.",
              "- Claims remain in investigation_queue.csv; this process never promotes them into timeline.csv."]
    (OUT / "gate_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    report = ["# Gate Report", "", f"Generated: {generated}", ""]
    for r in results:
        report.extend([f"## {r.record_id or 'MISSING'} — {r.kind} — {r.status}",
                       f"- Description / claim: {r.description}",
                       f"- Source URL: {r.source_url or 'NOT_FOUND'}",
                       f"- Source access: {r.source_access}"])
        if r.archive_url: report.append(f"- Archive URL: {r.archive_url}")
        report.append("- Findings: " + ("; ".join(r.issues + r.warnings) or "None"))
        report.append("")
    report.extend(["## Scope", "Structural and URL-access checks only; no historical truth or semantic source verification."])
    (OUT / "gate_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    with (OUT / "gate_results.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["record_id", "kind", "status", "source_access", "issues", "warnings", "source_url"])
        w.writeheader()
        for r in results:
            w.writerow({"record_id":r.record_id,"kind":r.kind,"status":r.status,"source_access":r.source_access,
                        "issues":"; ".join(r.issues),"warnings":"; ".join(r.warnings),"source_url":r.source_url})
    (OUT / "labels.json").write_text(json.dumps(dict(counts), indent=2) + "\n", encoding="utf-8")

def persist_statuses(results):
    by_key = {(r.kind, r.record_id): r for r in results}
    for filename, kind, id_col in [("timeline.csv", "event", "event_id"), ("investigation_queue.csv", "claim", "claim_id")]:
        path = DATA / filename
        rows, fields = read_csv(path)
        if not fields: continue
        if kind == "event":
            for col in ("gate_status", "gate_notes", "source_archive_url"):
                if col not in fields: fields.append(col)
        elif "status" not in fields: fields.append("status")
        for row in rows:
            result = by_key.get((kind, (row.get(id_col) or "").strip()))
            if not result: continue
            if kind == "event":
                row["gate_status"] = result.status.removeprefix("gate:")
                if result.archive_url: row["source_archive_url"] = result.archive_url
                notes = "; ".join(result.issues + result.warnings)
                existing = (row.get("gate_notes") or "").strip()
                if notes:
                    gate_note = "[Gate] " + notes
                    if gate_note not in existing:
                        row["gate_notes"] = (existing + " | " + gate_note).strip(" |")
            else:
                row["status"] = result.status.removeprefix("gate:")
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
            w.writeheader(); w.writerows(rows)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="Persist statuses into the two CSV files.")
    mode.add_argument("--dry-run", action="store_true", help="Report only; this is the default.")
    parser.add_argument("--no-url-check", action="store_true", help="Do not access the network; URL status remains not_checked.")
    args = parser.parse_args()
    timeline, _ = read_csv(DATA / "timeline.csv")
    claims, _ = read_csv(DATA / "investigation_queue.csv")
    registry = source_registry()
    results = [inspect_event(r, registry, not args.no_url_check, create_archive=args.write) for r in timeline]
    results += [inspect_claim(r, not args.no_url_check) for r in claims]
    write_outputs(results)
    if args.write: persist_statuses(results)
    counts = Counter(r.status for r in results)
    print(json.dumps({"records":len(results),"statuses":dict(counts),"mode":"write" if args.write else "dry-run",
                      "summary":"outputs/gate_summary.md"}, ensure_ascii=False))
    return 1 if any(r.issues for r in results) else 0

if __name__ == "__main__": sys.exit(main())
