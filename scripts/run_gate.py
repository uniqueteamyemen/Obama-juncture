#!/usr/bin/env python3
"""Evidence Gate: schema, provenance, source access, and deterministic evidence screening."""
from __future__ import annotations

import argparse
import csv
import errno
import hashlib
import html
import ipaddress
import io
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timezone
from email.utils import parsedate_to_datetime
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlparse, urlunparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "outputs"
REPLAY_COMMAND = "python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run"
GATE_RESULTS_FIELDS = (
    "record_id", "kind", "status", "source_access", "match_score", "issues",
    "blockers", "warnings", "source_url", "final_url", "archive_url", "evidence",
)
LABELS_CONTRACT_KEYS = ("statuses", "flags")
MANIFEST_CONTRACT_KEYS = ("run_id", "commit_sha", "repository", "replay_command", "files")
GATE_CORE_FILES = (
    "scripts/run_gate.py",
    "reference/source_registry.csv",
    "data/investigation_queue.csv",
    ".github/workflows/gate-check.yml",
)
_HOST_LOCKS = {}
_HOST_LOCKS_GUARD = threading.Lock()

ALLOWED = {
    "date_precision": {"day", "month", "quarter", "year", "approximate"},
    "decision_type": {"formative", "exerted", "bidirectional"},
    "decision_actor": {"Obama", "Obama+others", "External", "Congress", "Court", "Foreign_Leader", "Voters"},
    "impact_scope": {"personal", "institutional", "national", "international"},
    "category": {"Political", "Economic", "Social", "Security", "Legal", "Personal"},
    "sub_category": {"Speech", "Policy", "Appointment", "Crisis", "Legislation", "Election", "Military_Action",
                     "Agreement", "Statement", "Operation", "Withdrawal", "Executive_Order", "External_Event",
                     "Publication", "Marriage", "Judicial"},
    "source_type": {"primary", "secondary", "archive", "biography", "institutional_secondary"},
}
BANNED_CAUSAL = ("أدى إلى", "بسبب", "نتج عنه", "ساهم في", "led to", "caused by", "resulted in", "contributed to")
BANNED_EVAL = ("فشل", "نجح", "كارثي", "عبقري", "failed", "succeeded", "catastrophic", "brilliant")
TRUSTED_SUFFIXES = (".gov", ".mil", ".edu", ".int", ".un.org", ".archives.gov", ".eeoc.gov", ".presidency.ucsb.edu")
STOP = {
    "president", "presidential", "the", "and", "for", "during", "with", "from", "that", "this", "was", "were",
    "his", "her", "their", "united", "states", "على", "في", "من", "إلى", "عن", "الذي", "التي", "الرئيس",
    "باراك", "أوباما",
}


@dataclass
class Finding:
    id: str
    kind: str
    status: str
    issues: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    blockers: list[str] = field(default_factory=list)
    description: str = ""
    url: str = ""
    access: str = "not_checked"
    match_score: float | None = None
    evidence: str = ""
    final_url: str = ""
    archive_url: str = ""


class TextExtractor(HTMLParser):
    """Extract visible HTML text while excluding non-content elements."""
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self.skip_stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "svg", "head"}:
            self.skip_stack.append(tag)

    def handle_endtag(self, tag):
        if tag in self.skip_stack:
            # Close the matching element and any malformed nested skip elements above it.
            idx = len(self.skip_stack) - 1 - self.skip_stack[::-1].index(tag)
            del self.skip_stack[idx:]

    def handle_data(self, data):
        if not self.skip_stack:
            self.parts.append(data)


def read_csv(path: Path):
    if not path.exists():
        return [], []
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def normalize_url(url: str) -> str:
    """Canonicalize harmless URL differences without broadening registry matches."""
    p = urlparse((url or "").strip())
    if p.scheme.lower() not in {"http", "https"} or not p.hostname:
        return ""
    host = p.hostname.lower().rstrip(".")
    port = p.port
    netloc = host if port is None or (p.scheme.lower(), port) in {("http", 80), ("https", 443)} else f"{host}:{port}"
    path = p.path or "/"
    if path != "/":
        path = path.rstrip("/")
    return urlunparse((p.scheme.lower(), netloc, path, "", p.query, ""))


def valid_date(value: str, precision: str) -> bool:
    value = (value or "").strip()
    try:
        if precision == "day":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
                return False
            date.fromisoformat(value)
            return True
        if precision == "month":
            return bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", value))
        if precision == "quarter":
            return bool(re.fullmatch(r"\d{4}-Q[1-4]", value))
        if precision == "year":
            return bool(re.fullmatch(r"\d{4}", value))
        if precision == "approximate":
            return bool(value)
    except ValueError:
        return False
    return False


def tokens(text: str) -> set[str]:
    found = re.findall(r"[A-Za-z][A-Za-z0-9-]{2,}|[\u0600-\u06ff]{3,}|\b\d+(?:-\d+)?\b", text or "")
    return {token.casefold() for token in found if token.casefold() not in STOP}


def _safe_http_url(url: str) -> bool:
    parsed = urlparse(url or "")
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
        return False
    try:
        ip = ipaddress.ip_address(parsed.hostname)
        return ip.is_global
    except ValueError:
        host = parsed.hostname.lower().rstrip(".")
        return host not in {"localhost", "localhost.localdomain"} and not host.endswith((".localhost", ".local", ".internal"))


def _host_lock(url: str):
    """Return one process-wide lock per hostname."""
    candidate = url or ""
    if "://" not in candidate:
        candidate = "//" + candidate
    try:
        host = (urlparse(candidate).hostname or "").lower().rstrip(".")
    except ValueError:
        host = candidate.casefold()
    with _HOST_LOCKS_GUARD:
        lock = _HOST_LOCKS.get(host)
        if lock is None:
            lock = threading.Lock()
            _HOST_LOCKS[host] = lock
        return lock


def _retry_after_seconds(value: str | None) -> float:
    """Parse Retry-After as delta-seconds or an HTTP date."""
    if not value:
        return 0.0
    try:
        return max(0.0, float(value.strip()))
    except (TypeError, ValueError):
        try:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                retry_at = retry_at.replace(tzinfo=timezone.utc)
            return max(0.0, (retry_at - datetime.now(timezone.utc)).total_seconds())
        except (TypeError, ValueError, OverflowError):
            return 0.0


def _is_transient_network_error(exc: Exception) -> bool:
    """Classify retryable transport failures, including TLS and temporary DNS errors."""
    if isinstance(exc, HTTPError):
        return False
    reason = exc.reason if isinstance(exc, URLError) else exc
    if isinstance(reason, (ssl.SSLError, socket.timeout, TimeoutError, ConnectionError)):
        return True
    if isinstance(reason, OSError):
        retryable_errnos = {
            errno.ECONNABORTED, errno.ECONNRESET, errno.ECONNREFUSED,
            errno.EHOSTUNREACH, errno.ENETUNREACH, errno.ETIMEDOUT, errno.EPIPE,
            getattr(socket, "EAI_AGAIN", -9999),
        }
        return reason.errno in retryable_errnos
    if isinstance(reason, str):
        detail = reason.casefold()
        return any(marker in detail for marker in (
            "timed out", "timeout", "tls", "ssl", "handshake",
            "connection reset", "connection aborted", "connection refused",
            "temporary failure in name resolution", "network is unreachable",
        ))
    return False


@lru_cache(maxsize=256)
def fetch_source(url: str, timeout: int = 30, retries: int = 2, max_bytes: int = 1_048_576):
    """Fetch once per unique URL; return access, extracted text, detail, and final URL."""
    with _host_lock(url):
        return _fetch_source_locked(url, timeout, retries, max_bytes)


def _fetch_source_locked(url: str, timeout: int = 30, retries: int = 2, max_bytes: int = 1_048_576):
    if not _safe_http_url(url):
        return "invalid", "", "invalid or non-public HTTP(S) URL", ""
    last_error = ""
    archive_host = (urlparse(url).hostname or "").lower() == "web.archive.org"
    if archive_host:
        time.sleep(2.5)
        timeout = max(timeout, 45)
        retries = max(retries, 5)
    for attempt in range(retries + 1):
        try:
            request = Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (compatible; obama-juncture-evidence-gate/3.1)",
                    "Accept": "text/html,application/xhtml+xml,text/plain,application/pdf;q=0.8",
                },
            )
            with urlopen(request, timeout=timeout) as response:
                final_url = response.geturl()
                if not _safe_http_url(final_url):
                    return "unreadable", "", "redirect target is not a public HTTP(S) URL", final_url
                status = getattr(response, "status", 200)
                if not 200 <= status < 300:
                    return "unavailable", "", f"HTTP {status}", final_url
                content_type = response.headers.get_content_type()
                if content_type == "application/pdf":
                    return "unreadable", "", "PDF detected; text extraction is not enabled", final_url
                raw = response.read(max_bytes + 1)
                if len(raw) > max_bytes:
                    return "unreadable", "", f"source exceeds {max_bytes} byte extraction limit", final_url
                charset = response.headers.get_content_charset() or "utf-8"
                decoded = raw.decode(charset, errors="replace")
                if "html" in content_type or "<html" in decoded[:1000].lower():
                    parser = TextExtractor()
                    parser.feed(decoded)
                    decoded = " ".join(parser.parts)
                visible = html.unescape(re.sub(r"\s+", " ", decoded)).strip()
                if len(visible) < 80:
                    return "unreadable", visible, "extracted source text is too short", final_url
                return "accessible", visible[:1_000_000], "", final_url
        except HTTPError as exc:
            # Retry throttling and temporary server failures; keep definitive client errors terminal.
            retryable_http = {408, 425, 429, 500, 502, 503, 504}
            if exc.code not in retryable_http or attempt >= retries:
                return "unavailable", "", f"HTTP {exc.code}: {exc.reason}", exc.geturl()

            retry_after = _retry_after_seconds((exc.headers or {}).get("Retry-After"))
            backoff = 10 * (attempt + 1) if archive_host else 0.25 * (attempt + 1)
            time.sleep(min(60.0, max(backoff, retry_after)))
        except Exception as exc:
            last_error = f"{type(exc).__name__}: {exc}"
            if archive_host and not _is_transient_network_error(exc):
                return "unavailable", "", last_error, ""
            if attempt < retries:
                if archive_host:
                    time.sleep(10 * (attempt + 1))
                else:
                    time.sleep(0.25 * (attempt + 1))
    return "unavailable", "", last_error or "source unavailable", ""


def registry_map():
    rows, _ = read_csv(ROOT / "reference" / "source_registry.csv")
    result = {}
    for row in rows:
        key = normalize_url(row.get("url", ""))
        if key:
            result[key] = row
    return result


def source_trust(url: str, registry: dict):
    key = normalize_url(url)
    host = (urlparse(url or "").hostname or "").lower()
    entry = registry.get(key)
    if entry:
        level = str(entry.get("source_level", "")).strip()
        source_type = str(entry.get("source_type", "")).strip()
        if level == "1" and source_type in {"primary", "archive"}:
            return "registered_primary", ""
        if level in {"1", "2"} and source_type in {"institutional_secondary", "biography", "secondary"}:
            return "registered_secondary", "registered secondary/context source; not primary evidence"
        return "unverified", "registry metadata does not establish an admissible source class"
    if any(host == suffix.lstrip(".") or host.endswith(suffix) for suffix in TRUSTED_SUFFIXES):
        return "institutional_unregistered", "institutional domain is absent from source_registry.csv"
    return "unverified", "domain is not registered or on the institutional suffix list"


def same_site_redirect(original_url: str, final_url: str) -> bool:
    original = (urlparse(original_url).hostname or "").lower().removeprefix("www.")
    final = (urlparse(final_url).hostname or "").lower().removeprefix("www.")
    return bool(original and final and (original == final or original.endswith("." + final) or final.endswith("." + original)))


def semantic_match(description: str, source_text: str):
    required = tokens(description)
    present = tokens(source_text)
    matched = sorted(required & present)
    missing = sorted(required - present)
    score = len(matched) / len(required) if required else 0.0

    numeric_anchors = sorted(set(re.findall(r"\b\d+(?:-\d+)?\b", description or "")))
    source_numbers = set(re.findall(r"\b\d+(?:-\d+)?\b", source_text or ""))
    missing_numbers = [number for number in numeric_anchors if number not in source_numbers]

    # A phrase anchor is useful only when it carries at least three non-stopword tokens.
    words = re.findall(r"[A-Za-z][A-Za-z0-9-]*", description or "")
    source_fold = (source_text or "").casefold()
    phrase = ""
    excerpt = ""
    for size in (7, 6, 5, 4, 3):
        for start in range(max(0, len(words) - size + 1)):
            candidate = " ".join(words[start:start + size])
            if len(tokens(candidate)) >= 3 and candidate.casefold() in source_fold:
                phrase = candidate
                pos = source_fold.find(candidate.casefold())
                excerpt = source_text[max(0, pos - 100):min(len(source_text), pos + len(candidate) + 180)].strip()
                break
        if phrase:
            break

    evidence = {
        "matched_tokens": matched[:30],
        "missing_tokens": missing[:30],
        "missing_numeric_anchors": missing_numbers,
        "phrase_match": phrase,
        "source_excerpt": excerpt,
    }
    return round(score, 3), evidence


def archive_snapshot_matches(source_url: str, archive_url: str) -> bool:
    parsed = urlparse(archive_url or "")
    if parsed.hostname not in {"web.archive.org", "www.web.archive.org"}:
        return False
    full_path = parsed.path + ("?" + parsed.query if parsed.query else "")
    match = re.match(r"^/web/(\d{8,14})(?:id_)?/(https?://.+)$", full_path)
    if not match:
        return False
    snap = match.group(2)
    return (
        normalize_url(snap) == normalize_url(source_url)
        or normalize_url(unquote(snap)) == normalize_url(unquote(source_url))
    )

def find_or_create_archive(url: str) -> str:
    with _host_lock("https://web.archive.org/"):
        return _find_or_create_archive_locked(url)


def _find_or_create_archive_locked(url: str) -> str:
    """Return a confirmed Wayback snapshot; never treat an unconfirmed save request as success."""
    cdx = "https://web.archive.org/cdx/search/cdx?url=" + quote(url, safe="") + "&output=json&filter=statuscode:200&fl=timestamp,original&collapse=digest"
    try:
        time.sleep(1.5)
        request = Request(cdx, headers={"User-Agent": "obama-juncture-evidence-gate/3.1"})
        rows = json.loads(urlopen(request, timeout=15).read().decode("utf-8"))
        if len(rows) > 1:
            stamp, original = rows[-1][0], rows[-1][1]
            return "https://web.archive.org/web/" + stamp + "/" + original
    except Exception:
        pass
    try:
        request = Request("https://web.archive.org/save/" + url, headers={"User-Agent": "obama-juncture-evidence-gate/3.1"})
        with urlopen(request, timeout=20) as response:
            final_url = response.geturl()
            location = response.headers.get("Content-Location", "")
            if location.startswith("/"):
                location = "https://web.archive.org" + location
            for candidate in (final_url, location):
                if archive_snapshot_matches(url, candidate):
                    return candidate
    except Exception:
        pass
    return ""


def evaluate_source(row, description, registry, offline=False, create_archive=False, require_archive=False):
    url = (row.get("source_url") or "").strip()
    issues: list[str] = []
    warnings: list[str] = []
    blockers: list[str] = []
    if not url:
        issues.append("source_url missing")
        return {"access": "not_checked", "score": None, "evidence": {}, "final_url": "",
                "issues": issues, "warnings": warnings, "blockers": blockers}

    trust, trust_note = source_trust(url, registry)
    registered = registry.get(normalize_url(url), {})
    registered_type = (registered.get("source_type") or "").strip()
    declared_type = (row.get("source_type") or "").strip()
    if registered_type and declared_type and registered_type != declared_type:
        issues.append("source_type does not match source registry")
    if declared_type not in ALLOWED["source_type"]:
        issues.append("invalid/missing source_type")
    if trust == "registered_secondary":
        blockers.append("F2:secondary_source: " + trust_note)
    elif trust in {"unverified", "institutional_unregistered"}:
        blockers.append("F2:source_provenance_unverified: " + trust_note)

    archive_url = (row.get("source_archive_url") or "").strip()
    if offline:
        blockers.append("offline mode: URL/content checks skipped; record cannot pass")
        return {"access": "not_checked", "score": None, "evidence": {}, "final_url": "", "archive_url": archive_url,
                "issues": issues, "warnings": warnings, "blockers": blockers}

    access, body, detail, final_url = fetch_source(url)
    if access != "accessible":
        issues.append(f"source_access_{access}: {detail}")
        return {"access": access, "score": None, "evidence": {}, "final_url": final_url,
                "issues": issues, "warnings": warnings, "blockers": blockers}

    if final_url and not same_site_redirect(url, final_url):
        blockers.append("source redirect changed to an unrelated host: " + (urlparse(final_url).hostname or "unknown"))

    score, evidence = semantic_match(description, body)
    if score < 0.65:
        blockers.append(f"F7:source_text_overlap_below_threshold:{score:.3f}")
    if evidence["missing_numeric_anchors"] and not evidence["phrase_match"]:
        blockers.append("source lacks exact numeric anchors and a named phrase: " +
                        ", ".join(evidence["missing_numeric_anchors"]))
    if not evidence["phrase_match"]:
        warnings.append("no contiguous named-phrase anchor; decision also uses token coverage and numeric anchors")

    if require_archive and not archive_url and create_archive and access == "accessible":
        archive_url = find_or_create_archive(url)
    if require_archive:
        if not archive_url:
            blockers.append("source archive snapshot missing or could not be confirmed")
        elif not archive_snapshot_matches(url, archive_url):
            blockers.append("source_archive_url does not identify a Wayback snapshot of source_url")
        else:
            # Wayback snapshots are substantially slower than live source pages;
            # use a dedicated bounded retry budget without weakening archive validation.
            archive_access, archive_body, archive_detail, archive_final = fetch_source(
                archive_url, timeout=20, retries=4
            )
            if archive_access != "accessible":
                blockers.append("archive_snapshot_" + archive_access + ": " + archive_detail)
            elif not same_site_redirect(archive_url, archive_final):
                blockers.append("archive snapshot redirected away from web.archive.org")
            else:
                archive_score, archive_evidence = semantic_match(description, archive_body)
                if archive_score < 0.65:
                    blockers.append(f"archive snapshot evidence overlap below threshold: {archive_score:.3f}")
                if archive_evidence["missing_numeric_anchors"] and not archive_evidence["phrase_match"]:
                    blockers.append("archive snapshot lacks exact numeric anchors and a named phrase: " +
                                    ", ".join(archive_evidence["missing_numeric_anchors"]))
                warnings.append(f"archive snapshot independently screened (overlap={archive_score:.3f})")
    return {"access": access, "score": score, "evidence": evidence, "final_url": final_url,
            "archive_url": archive_url, "issues": issues, "warnings": warnings, "blockers": blockers}


def _status(issues, blockers, access, offline=False):
    if offline:
        return "gate:flagged"
    if access not in {"accessible", "not_checked"}:
        return "gate:quarantined"
    if issues or blockers:
        return "gate:flagged"
    return "gate:passed"


def inspect_event(row, registry, offline=False, create_archive=False):
    issues: list[str] = []
    warnings: list[str] = []
    blockers: list[str] = []
    record_id = (row.get("event_id") or "").strip()
    description = (row.get("event_description") or "").strip()
    if None in row:
        issues.append("CSV row has extra columns")
    if not record_id:
        issues.append("event_id missing")
    if not description:
        issues.append("event_description missing")
    if any(term.casefold() in description.casefold() for term in BANNED_CAUSAL):
        issues.append("F1a:causal_wording")
    if any(term.casefold() in description.casefold() for term in BANNED_EVAL):
        issues.append("F1b:evaluative_wording")
    if not valid_date(row.get("date", ""), (row.get("date_precision") or "").strip()):
        issues.append("D:invalid_date_or_precision")
    for key, allowed in ALLOWED.items():
        if (row.get(key) or "").strip() not in allowed:
            issues.append("C:invalid_" + key)
    if (row.get("interpretation") or "").strip():
        issues.append("R6:interpretation_not_empty")
    if len((row.get("included_reason") or "").strip()) < 16:
        blockers.append("F4:weak_included_reason")

    source = evaluate_source(row, description + " " + ((row.get("date") or "")[:4]), registry, offline,
                             create_archive=create_archive, require_archive=True)
    issues.extend(source["issues"])
    warnings.extend(source["warnings"])
    blockers.extend(source["blockers"])
    status = _status(issues, blockers, source["access"], offline)
    evidence = json.dumps(source["evidence"], ensure_ascii=False, sort_keys=True) if source["evidence"] else ""
    return Finding(record_id, "event", status, issues, warnings, blockers, description,
                   (row.get("source_url") or "").strip(), source["access"], source["score"], evidence,
                   source["final_url"], source.get("archive_url", ""))


def _load_baseline_events(git_ref: str):
    """Load prior timeline rows only when gate-core files are unchanged."""
    try:
        verified = subprocess.run(
            ["git", "rev-parse", "--verify", f"{git_ref}^{{commit}}"],
            check=False, capture_output=True, text=True,
        )
        if verified.returncode != 0:
            return None

        changed = subprocess.run(
            ["git", "diff", "--name-only", git_ref, "--", *GATE_CORE_FILES],
            check=False, capture_output=True, text=True,
        )
        if changed.returncode != 0 or changed.stdout.strip():
            return None

        baseline = subprocess.run(
            ["git", "show", f"{git_ref}:data/timeline.csv"],
            check=False, capture_output=True, text=True,
        )
        if baseline.returncode != 0:
            return None

        reader = csv.DictReader(io.StringIO(baseline.stdout.lstrip("\ufeff")))
        if "event_id" not in (reader.fieldnames or []):
            return None
        rows_by_id = {}
        for base_row in reader:
            event_id = (base_row.get("event_id") or "").strip()
            if not event_id:
                continue
            if event_id in rows_by_id:
                return None
            rows_by_id[event_id] = base_row
        return rows_by_id
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _load_baseline_v3_status_events(git_ref: str):
    """Load prior V3 status-event rows under the same gate-core change guard."""
    try:
        verified = subprocess.run(
            ["git", "rev-parse", "--verify", f"{git_ref}^{{commit}}"],
            check=False, capture_output=True, text=True,
        )
        if verified.returncode != 0:
            return None
        changed = subprocess.run(
            ["git", "diff", "--name-only", git_ref, "--", *GATE_CORE_FILES],
            check=False, capture_output=True, text=True,
        )
        if changed.returncode != 0 or changed.stdout.strip():
            return None
        baseline = subprocess.run(
            ["git", "show", f"{git_ref}:data/v3_issue_status_events.csv"],
            check=False, capture_output=True, text=True,
        )
        if baseline.returncode != 0:
            return None
        reader = csv.DictReader(io.StringIO(baseline.stdout.lstrip("\ufeff")))
        if "event_id" not in (reader.fieldnames or []):
            return None
        rows_by_id = {}
        for base_row in reader:
            event_id = (base_row.get("event_id") or "").strip()
            if not event_id or event_id in rows_by_id:
                return None
            rows_by_id[event_id] = base_row
        return rows_by_id
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _can_reuse_baseline(row, base_row, registry, offline: bool) -> bool:
    """Reuse only a passed, structurally clean row that is identical to its baseline."""
    if offline or base_row is None or None in row or None in base_row:
        return False
    if base_row.get("gate_status") != "passed":
        return False
    if set(row) != set(base_row):
        return False

    mutable_gate_columns = {"gate_status", "gate_notes"}
    if any(row.get(column) != base_row.get(column)
           for column in row if column not in mutable_gate_columns):
        return False

    source_url = (row.get("source_url") or "").strip()
    archive_url = (row.get("source_archive_url") or "").strip()
    if not source_url or not archive_url or not archive_snapshot_matches(source_url, archive_url):
        return False

    offline_note = "offline mode: URL/content checks skipped; record cannot pass"
    check = inspect_event(row, registry, offline=True, create_archive=False)
    if check.issues:
        return False
    if offline_note not in check.blockers or any(item != offline_note for item in check.blockers):
        return False
    return True


def _reused_finding(row, git_ref: str) -> Finding:
    return Finding(
        id=(row.get("event_id") or "").strip(),
        kind="event",
        status="gate:passed",
        warnings=[f"unchanged from verified baseline {git_ref}"],
        description=(row.get("event_description") or "").strip(),
        url=(row.get("source_url") or "").strip(),
        access="accessible",
        archive_url=(row.get("source_archive_url") or "").strip(),
    )


def inspect_claim(row, registry, offline=False):
    issues: list[str] = []
    warnings: list[str] = []
    blockers: list[str] = []
    record_id = (row.get("claim_id") or "").strip()
    description = (row.get("claim_statement") or "").strip()
    if None in row:
        issues.append("CSV row has extra columns")
    if not record_id:
        issues.append("claim_id missing")
    if not description:
        issues.append("claim_statement missing")
    if any(term.casefold() in description.casefold() for term in BANNED_CAUSAL):
        issues.append("F1a:causal_wording")
    if any(term.casefold() in description.casefold() for term in BANNED_EVAL):
        issues.append("F1b:evaluative_wording")
    if len((row.get("falsifier") or "").strip()) < 8:
        issues.append("falsifier missing/too short")

    analytical_fields = [
        "dependent_variable", "time_window", "counterfactual_hook",
        "expected_outcome_if_supported", "expected_outcome_if_refuted",
    ]
    missing = [field_name for field_name in analytical_fields if not (row.get(field_name) or "").strip()]
    if missing:
        # These fields enrich claim analysis; their absence is advisory, not an evidence failure.
        warnings.append("analytical enrichment missing (advisory): " + ", ".join(missing))

    source = evaluate_source(row, description, registry, offline)
    issues.extend(source["issues"])
    warnings.extend(source["warnings"])
    blockers.extend(source["blockers"])
    status = _status(issues, blockers, source["access"], offline)
    evidence = json.dumps(source["evidence"], ensure_ascii=False, sort_keys=True) if source["evidence"] else ""
    return Finding(record_id, "claim", status, issues, warnings, blockers, description,
                   (row.get("source_url") or "").strip(), source["access"], source["score"], evidence,
                   source["final_url"], "")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def write_outputs(results):
    OUT.mkdir(exist_ok=True)
    counts = Counter(result.status for result in results)
    flags = Counter(item for result in results for item in result.issues + result.blockers + result.warnings)
    total = len(results)
    passed = counts["gate:passed"]
    generated = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())

    lines = [
        "# Evidence Gate Summary", "", f"Generated: {generated}",
        f"Run ID: {os.getenv('GITHUB_RUN_ID', 'local')}",
        f"Commit SHA: {os.getenv('GATE_EVALUATED_SHA', os.getenv('GITHUB_SHA', 'local/unset'))}",
        f"Records: {total}", f"Passed: {passed}/{total} ({passed / total if total else 0:.1%})",
        "", "## Status distribution", "| Status | Count |", "|---|---:|",
    ]
    lines += [f"| {key} | {value} |" for key, value in sorted(counts.items())]
    lines += ["", "## Findings", "| Record | Kind | Status | Issues / blockers / warnings |", "|---|---|---|---|"]
    for result in results:
        findings = result.issues + result.blockers + result.warnings
        lines.append(f"| {result.id or 'MISSING'} | {result.kind} | {result.status} | {'; '.join(findings) or '—'} |")
    lines += [
        "", "## Decision boundary",
        "- gate:passed means schema/date/wording, registered provenance, source access, redirect checks, and deterministic evidence screening passed.",
        "- Token coverage, numeric anchors, and phrase excerpts are complementary signals; none alone proves historical truth or logical entailment.",
        "- Advisory warnings do not block a record; explicit issues and blockers do.",
        "- Offline records are never passed. Claims are never promoted into timeline.",
        "", f"Replay: `{REPLAY_COMMAND}`",
    ]
    (OUT / "gate_summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    report = ["# Evidence Gate Detailed Report", "", f"Generated: {generated}"]
    for result in results:
        report += [
            "", f"## {result.id or 'MISSING'} — {result.kind} — {result.status}",
            f"- Description: {result.description}", f"- Source: {result.url or 'NOT_FOUND'}",
            f"- Final URL: {result.final_url or 'NOT_AVAILABLE'}", f"- Archive URL: {result.archive_url or 'NOT_AVAILABLE'}",
            f"- Source access: {result.access}",
            f"- Text overlap: {result.match_score if result.match_score is not None else 'NOT_CHECKED'}",
            f"- Evidence profile: {result.evidence or 'NOT_CHECKED'}",
            f"- Issues: {'; '.join(result.issues) or 'None'}",
            f"- Blockers: {'; '.join(result.blockers) or 'None'}",
            f"- Advisory warnings: {'; '.join(result.warnings) or 'None'}",
        ]
    report += [
        "", "## Scope",
        "This is deterministic source screening, not historical adjudication. Human review and independent corroboration remain separate.",
    ]
    (OUT / "gate_report.md").write_text("\n".join(report) + "\n", encoding="utf-8")

    with (OUT / "gate_results.csv").open("w", encoding="utf-8", newline="") as stream:
        fields = list(GATE_RESULTS_FIELDS)
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for result in results:
            writer.writerow({
                "record_id": result.id, "kind": result.kind, "status": result.status,
                "source_access": result.access, "match_score": result.match_score if result.match_score is not None else "",
                "issues": "; ".join(result.issues), "blockers": "; ".join(result.blockers),
                "warnings": "; ".join(result.warnings), "source_url": result.url,
                "final_url": result.final_url, "archive_url": result.archive_url, "evidence": result.evidence,
            })

    labels_payload = {"statuses": dict(counts), "flags": dict(flags)}
    if tuple(labels_payload) != LABELS_CONTRACT_KEYS:
        raise RuntimeError("labels.json contract keys changed")
    (OUT / "labels.json").write_text(
        json.dumps(labels_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    manifest_files = ["gate_summary.md", "gate_report.md", "gate_results.csv", "labels.json"]
    manifest = {
        "run_id": os.getenv("GITHUB_RUN_ID", "local"),
        "commit_sha": os.getenv("GATE_EVALUATED_SHA", os.getenv("GITHUB_SHA", "local/unset")),
        "repository": os.getenv("GITHUB_REPOSITORY", "local"),
        "replay_command": REPLAY_COMMAND,
        "files": {name: _sha256(OUT / name) for name in manifest_files},
    }
    if tuple(manifest) != MANIFEST_CONTRACT_KEYS:
        raise RuntimeError("artifact_manifest.json contract keys changed")
    (OUT / "artifact_manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def persist(results):
    lookup = {(result.kind, result.id): result for result in results}
    for filename, kind, id_column in [
        ("timeline.csv", "event", "event_id"),
        ("investigation_queue.csv", "claim", "claim_id"),
        ("v3_issue_status_events.csv", "v3_status_event", "event_id"),
    ]:
        path = DATA / filename
        if not path.exists():
            continue
        rows, fields = read_csv(path)
        if not fields:
            continue
        if kind in {"event", "v3_status_event"}:
            for column in ("gate_status", "gate_notes", "source_archive_url"):
                if column not in fields:
                    fields.append(column)
        elif "status" not in fields:
            fields.append("status")
        for row in rows:
            result = lookup.get((kind, (row.get(id_column) or "").strip()))
            if not result:
                continue
            if kind in {"event", "v3_status_event"}:
                if any(note.startswith("unchanged from verified baseline ") for note in result.warnings):
                    continue
                row["gate_status"] = result.status.removeprefix("gate:")
                if result.archive_url:
                    row["source_archive_url"] = result.archive_url
                notes = "; ".join(result.issues + result.blockers + result.warnings)
                existing = (row.get("gate_notes") or "").strip()
                retained = [part.strip() for part in existing.split(" | ") if part.strip() and not part.strip().startswith("[Gate]")]
                if notes:
                    retained.append("[Gate] " + notes)
                row["gate_notes"] = " | ".join(retained)
            else:
                row["status"] = result.status.removeprefix("gate:")
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)



def _partition_events(events, claims, registry, changed_from, offline):
    """Validate unique, non-empty record IDs and identify baseline-reusable events."""
    seen = {}
    for kind, rows, id_column in (("event", events, "event_id"), ("claim", claims, "claim_id")):
        for index, row in enumerate(rows):
            record_id = (row.get(id_column) or "").strip()
            if not record_id:
                raise ValueError(f"{kind} row {index} has an empty {id_column}")
            if record_id in seen:
                previous_kind, previous_index = seen[record_id]
                raise ValueError(f"duplicate record ID {record_id!r}: {previous_kind} row {previous_index} and {kind} row {index}")
            seen[record_id] = (kind, index)

    baseline_events = _load_baseline_events(changed_from) if changed_from and not offline else None
    event_results = [None] * len(events)
    pending_indexes = []
    for index, row in enumerate(events):
        event_id = (row.get("event_id") or "").strip()
        base_row = baseline_events.get(event_id) if baseline_events is not None else None
        if baseline_events is not None and _can_reuse_baseline(row, base_row, registry, offline):
            event_results[index] = _reused_finding(row, changed_from)
        else:
            pending_indexes.append(index)
    return event_results, pending_indexes, baseline_events is not None


def _reject_duplicate_json_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON object key: {key!r}")
        result[key] = value
    return result


def _finding_from_shard(payload, expected_kind, context):
    required = set(Finding.__dataclass_fields__)
    if not isinstance(payload, dict) or set(payload) != required:
        raise ValueError(f"{context}: finding schema mismatch")
    if payload.get("kind") != expected_kind:
        raise ValueError(f"{context}: expected kind {expected_kind!r}")
    if not isinstance(payload.get("id"), str) or not payload["id"].strip():
        raise ValueError(f"{context}: empty finding id")
    if not isinstance(payload.get("status"), str) or not payload["status"].startswith("gate:"):
        raise ValueError(f"{context}: invalid finding status")
    for key in ("issues", "warnings", "blockers"):
        if not isinstance(payload.get(key), list) or any(not isinstance(item, str) for item in payload[key]):
            raise ValueError(f"{context}: {key} must be a string list")
    for key in ("description", "url", "access", "evidence", "final_url", "archive_url"):
        if not isinstance(payload.get(key), str):
            raise ValueError(f"{context}: {key} must be a string")
    score = payload.get("match_score")
    if score is not None and (isinstance(score, bool) or not isinstance(score, (int, float))):
        raise ValueError(f"{context}: match_score must be numeric or null")
    return Finding(**payload)


def _load_merged_shards(shard_dir, expected_event_indexes, expected_claim_indexes):
    """Require a complete shard set and exact, per-shard assignment coverage."""
    shard_path = Path(shard_dir)
    files = sorted(shard_path.glob("*.json")) if shard_path.is_dir() else []
    if not files:
        raise ValueError(f"no shard JSON files found in {shard_path}")
    expected_event_indexes = list(expected_event_indexes)
    expected_claim_indexes = list(expected_claim_indexes)
    if len(expected_event_indexes) != len(set(expected_event_indexes)):
        raise ValueError("expected event indexes contain duplicates")
    if len(expected_claim_indexes) != len(set(expected_claim_indexes)):
        raise ValueError("expected claim indexes contain duplicates")

    shard_total = None
    shards = {}
    for shard_file in files:
        try:
            payload = json.loads(shard_file.read_text(encoding="utf-8"), object_pairs_hook=_reject_duplicate_json_keys)
            if not isinstance(payload, dict) or set(payload) != {"shard_index", "shard_total", "events", "claims"}:
                raise ValueError("top-level shard schema mismatch")
            index, total = payload["shard_index"], payload["shard_total"]
            if isinstance(index, bool) or not isinstance(index, int):
                raise ValueError("shard_index must be an integer")
            if isinstance(total, bool) or not isinstance(total, int) or total < 1:
                raise ValueError("shard_total must be an integer >= 1")
            if not 0 <= index < total:
                raise ValueError("shard_index outside shard range")
            if shard_total is None:
                shard_total = total
            elif shard_total != total:
                raise ValueError("inconsistent shard_total values")
            if index in shards:
                raise ValueError(f"duplicate shard index {index}")
            if not isinstance(payload["events"], dict) or not isinstance(payload["claims"], dict):
                raise ValueError("events and claims must be objects")
            shard_events, shard_claims = {}, {}
            for key, finding in payload["events"].items():
                if not re.fullmatch(r"(?:0|[1-9][0-9]*)", key):
                    raise ValueError(f"invalid event index key {key!r}")
                shard_events[int(key)] = _finding_from_shard(finding, "event", f"{shard_file.name}:events[{key}]")
            for key, finding in payload["claims"].items():
                if not re.fullmatch(r"(?:0|[1-9][0-9]*)", key):
                    raise ValueError(f"invalid claim index key {key!r}")
                shard_claims[int(key)] = _finding_from_shard(finding, "claim", f"{shard_file.name}:claims[{key}]")
            shards[index] = (shard_events, shard_claims)
        except (OSError, UnicodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
            raise ValueError(f"invalid shard file {shard_file.name}: {exc}") from exc

    if shard_total is None or shard_total != len(files):
        raise ValueError("shard files do not provide complete non-empty 0..N-1 coverage")
    if set(shards) != set(range(shard_total)):
        missing = sorted(set(range(shard_total)) - set(shards))
        raise ValueError(f"shard index coverage mismatch; missing={missing}")

    merged_events, merged_claims = {}, {}
    for shard_index in range(shard_total):
        shard_events, shard_claims = shards[shard_index]
        expected_events = expected_event_indexes[shard_index::shard_total]
        expected_claims = expected_claim_indexes[shard_index::shard_total]
        if set(shard_events) != set(expected_events):
            raise ValueError(f"shard {shard_index} event coverage mismatch: expected {expected_events}, got {sorted(shard_events)}")
        if set(shard_claims) != set(expected_claims):
            raise ValueError(f"shard {shard_index} claim coverage mismatch: expected {expected_claims}, got {sorted(shard_claims)}")
        for record_index, finding in shard_events.items():
            if record_index in merged_events:
                raise ValueError(f"duplicate event result index {record_index}")
            merged_events[record_index] = finding
        for record_index, finding in shard_claims.items():
            if record_index in merged_claims:
                raise ValueError(f"duplicate claim result index {record_index}")
            merged_claims[record_index] = finding
    if set(merged_events) != set(expected_event_indexes):
        raise ValueError("merged event coverage incomplete")
    if set(merged_claims) != set(expected_claim_indexes):
        raise ValueError("merged claim coverage incomplete")
    return merged_events, merged_claims


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    execution = parser.add_mutually_exclusive_group()
    execution.add_argument("--plan", action="store_true", help="print a no-network execution plan")
    execution.add_argument("--shard-index", type=int, help="zero-based shard index")
    execution.add_argument("--merge-shards", metavar="DIR", help="merge a complete shard directory")
    parser.add_argument("--shard-total", type=int, help="total shard count")
    parser.add_argument("--shard-out", help="shard JSON output path")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--changed-from", help="Git ref whose unchanged passed timeline rows may be reused")
    parser.add_argument("--workers", type=int, default=4, help="Maximum concurrent event inspections (default: 4)")
    args = parser.parse_args()

    shard_mode = args.shard_index is not None
    if shard_mode:
        if args.shard_total is None or args.shard_out is None or not args.shard_out:
            parser.error("--shard-index, --shard-total, and --shard-out must be provided together")
        if args.shard_total < 1 or args.shard_index < 0 or args.shard_index >= args.shard_total:
            parser.error("shard arguments require shard-total >= 1 and 0 <= shard-index < shard-total")
    elif args.shard_total is not None or args.shard_out is not None:
        parser.error("--shard-index, --shard-total, and --shard-out must be provided together")
    if args.merge_shards is not None and not args.merge_shards:
        parser.error("--merge-shards requires a directory path")

    events, _ = read_csv(DATA / "timeline.csv")
    claims, _ = read_csv(DATA / "investigation_queue.csv")
    if not events and not claims:
        print("No event or claim records found; refusing an empty successful run.", file=sys.stderr)
        return 2
    registry = registry_map()
    try:
        event_results, pending_indexes, baseline_available = _partition_events(
            events, claims, registry, args.changed_from, args.offline
        )
    except ValueError as exc:
        print(f"Evidence Gate input validation failed: {exc}", file=sys.stderr)
        return 2
    if args.changed_from and not args.offline and not baseline_available:
        print(f"Incremental baseline {args.changed_from!r} unavailable or gate-core files changed; running a full sweep.", file=sys.stderr)

    if args.plan:
        print(json.dumps({
            "total_events": len(events),
            "reused_events": len(events) - len(pending_indexes),
            "pending_events": len(pending_indexes),
            "pending_claims": len(claims),
            "baseline_available": baseline_available,
        }, ensure_ascii=False))
        return 0

    claim_indexes = list(range(len(claims)))
    if shard_mode:
        selected_event_indexes = pending_indexes[args.shard_index::args.shard_total]
        selected_claim_indexes = claim_indexes[args.shard_index::args.shard_total]
        shard_events = {}
        if selected_event_indexes:
            workers = max(1, min(args.workers, len(selected_event_indexes)))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                findings = executor.map(
                    lambda index: inspect_event(events[index], registry, args.offline, create_archive=args.write),
                    selected_event_indexes,
                )
                shard_events = {str(index): asdict(finding) for index, finding in zip(selected_event_indexes, findings)}
        shard_claims = {
            str(index): asdict(inspect_claim(claims[index], registry, args.offline))
            for index in selected_claim_indexes
        }
        payload = {
            "shard_index": args.shard_index, "shard_total": args.shard_total,
            "events": shard_events, "claims": shard_claims,
        }
        shard_path = Path(args.shard_out)
        shard_path.parent.mkdir(parents=True, exist_ok=True)
        shard_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        findings = [Finding(**item) for item in shard_events.values()] + [Finding(**item) for item in shard_claims.values()]
        counts = Counter(item.status for item in findings)
        print(json.dumps({
            "shard_index": args.shard_index, "shard_total": args.shard_total,
            "records": len(findings), "statuses": dict(counts),
            "all_records_passed": all(item.status == "gate:passed" for item in findings),
            "shard_out": str(shard_path),
        }, ensure_ascii=False))
        return 1 if any(item.status != "gate:passed" for item in findings) else 0

    if args.merge_shards is not None:
        try:
            merged_events, merged_claims = _load_merged_shards(args.merge_shards, pending_indexes, claim_indexes)
            for index, finding in merged_events.items():
                if finding.id != (events[index].get("event_id") or "").strip():
                    raise ValueError(f"event identity mismatch at row index {index}")
                event_results[index] = finding
            claim_results = [None] * len(claims)
            for index, finding in merged_claims.items():
                if finding.id != (claims[index].get("claim_id") or "").strip():
                    raise ValueError(f"claim identity mismatch at row index {index}")
                claim_results[index] = finding
        except (OSError, ValueError) as exc:
            print(f"Evidence Gate shard merge failed: {exc}", file=sys.stderr)
            return 2
        if any(item is None for item in event_results) or any(item is None for item in claim_results):
            print("Evidence Gate shard merge failed: one or more CSV result positions are empty", file=sys.stderr)
            return 2
        results = event_results + claim_results
    else:
        if pending_indexes:
            workers = max(1, min(args.workers, len(pending_indexes)))
            with ThreadPoolExecutor(max_workers=workers) as executor:
                findings = executor.map(
                    lambda index: inspect_event(events[index], registry, args.offline, create_archive=args.write),
                    pending_indexes,
                )
                for index, finding in zip(pending_indexes, findings):
                    event_results[index] = finding
        if any(item is None for item in event_results):
            raise RuntimeError("Internal error: one or more timeline events were not inspected or reused")
        results = event_results + [inspect_claim(row, registry, args.offline) for row in claims]

    v3_status_path = DATA / "v3_issue_status_events.csv"
    if v3_status_path.exists():
        v3_rows, v3_fields = read_csv(v3_status_path)
        if not v3_fields or not v3_rows:
            print("V3 status-event screening failed: file is empty or has no CSV header", file=sys.stderr)
            return 2
        existing_ids = {
            (row.get("event_id") or "").strip() for row in events
        } | {
            (row.get("claim_id") or "").strip() for row in claims
        }
        seen_v3_ids = set()
        for index, row in enumerate(v3_rows):
            record_id = (row.get("event_id") or "").strip()
            if not record_id:
                print(f"V3 status-event screening failed: empty event_id at row {index}", file=sys.stderr)
                return 2
            if record_id in existing_ids or record_id in seen_v3_ids:
                print(f"V3 status-event screening failed: duplicate record ID {record_id!r}", file=sys.stderr)
                return 2
            seen_v3_ids.add(record_id)

        baseline_v3 = (
            _load_baseline_v3_status_events(args.changed_from)
            if args.changed_from and not args.offline else None
        )
        for row in v3_rows:
            record_id = (row.get("event_id") or "").strip()
            base_row = baseline_v3.get(record_id) if baseline_v3 is not None else None
            if baseline_v3 is not None and _can_reuse_baseline(row, base_row, registry, args.offline):
                finding = _reused_finding(row, args.changed_from)
            else:
                finding = inspect_event(
                    row, registry, args.offline, create_archive=args.write
                )
            finding.kind = "v3_status_event"
            results.append(finding)

    write_outputs(results)
    if args.write:
        persist(results)
    counts = Counter(result.status for result in results)
    print(json.dumps({
        "records": len(results), "statuses": dict(counts),
        "all_records_passed": all(result.status == "gate:passed" for result in results),
        "mode": "write" if args.write else "dry-run",
        "run_id": os.getenv("GITHUB_RUN_ID", "local"),
        "commit_sha": os.getenv("GATE_EVALUATED_SHA", os.getenv("GITHUB_SHA", "local/unset")),
        "manifest": "outputs/artifact_manifest.json",
        "replay_command": REPLAY_COMMAND,
    }, ensure_ascii=False))
    return 1 if any(result.status != "gate:passed" for result in results) else 0


if __name__ == "__main__":
    sys.exit(main())
