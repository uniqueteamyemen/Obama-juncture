#!/usr/bin/env python3
"""Build a deterministic, admission-filtered GovInfo DCPD corpus for 2009-2017."""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import json
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

SITEMAP_INDEX_URL = "https://www.govinfo.gov/sitemap/DCPD_sitemap_index.xml"
METADATA_URL = "https://www.govinfo.gov/metadata/pkg/{package_id}/mods.xml"
HTML_URL = "https://www.govinfo.gov/content/pkg/{package_id}/html/{package_id}.htm"
DEFAULT_OUTPUT = Path(__file__).resolve().parents[1] / "data" / "v3_dcpd_corpus_2009_2017.csv"
FIRST_DATE = "2009-01-20"
LAST_DATE = "2017-01-19"
YEARS = tuple(range(2009, 2018))
EXPECTED_QUARTERS = tuple(
    [f"{year}-Q{quarter}" for year in range(2009, 2017) for quarter in range(1, 5)]
    + ["2017-Q1"]
)
PACKAGE_RE = re.compile(r"^DCPD-\d{9}$")
PRO_FORMA_RE = re.compile(r"^Continuation of the National Emergency", re.IGNORECASE)
USER_AGENT = "Mozilla/5.0 (compatible; obama-juncture-v3-corpus-builder/1.0)"
MAX_PARALLEL = 24
BATCH_SIZE = 500
FALLBACK_WORKERS = 8
MAX_DOWNLOAD_BYTES = 12 * 1024 * 1024

# One first-occurrence context per frozen matching alternative/component is enough
# to replay the Section 5 Boolean rules against title + MODS + matched excerpts.
SECTION_5_CONTEXT_PATTERNS = (
    r"\bguant[aá]namo\b",
    r"don['’]t ask,?\s+don['’]t tell",
    r"\brepeal\b",
    r"sexual orientation",
    r"\bmilitary\b",
    r"\blibya\b",
    r"freedom of information act",
    r"transparency and open government",
    r"\bsection 215\b",
    r"bulk.{0,25}metadata",
    r"usa freedom act",
    r"signals intelligence",
    r"ppd-?28",
    r"affordable care act",
    r"health care reform",
    r"patient protection and affordable care",
    r"health insurance reform",
    r"\biraq\b",
    r"\bwithdraw\w*",
    r"\bcombat mission\b",
    r"\bcombat brigade\b",
    r"\btroops home\b",
    r"\bresponsible end\b",
    r"\bstatus of forces\b",
)


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].split(":")[-1]


def _text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return " ".join(part.strip() for part in element.itertext() if part and part.strip()).strip()


def _canonical_president(value: str) -> str:
    value = re.sub(r"\s+", " ", (value or "")).strip()
    value = re.sub(r",\s*(?:19|20)\d{2}.*$", "", value)
    if value.casefold().startswith("obama,"):
        family, given = value.split(",", 1)
        value = f"{given.strip()} {family.strip()}"
    return re.sub(r"\s+", " ", value).strip()


def _name_from_mods(root: ET.Element) -> str:
    """Prefer the exact presidential attribution even when other personal names appear first."""
    first_personal = ""
    for node in root.iter():
        if _local_name(node.tag) != "name" or node.attrib.get("type") != "personal":
            continue
        name_parts = [part for part in node if _local_name(part.tag) == "namePart" and _text(part)]
        if not name_parts:
            continue
        given = next((_text(part) for part in name_parts if part.attrib.get("type") == "given"), "")
        family = next((_text(part) for part in name_parts if part.attrib.get("type") == "family"), "")
        candidate = f"{given} {family}".strip() if given and family else " ".join(_text(p) for p in name_parts)
        candidate = _canonical_president(candidate)
        if candidate == "Barack H. Obama":
            return candidate
        if candidate and not first_personal:
            first_personal = candidate

    fallback = ""
    for extension in (node for node in root.iter() if _local_name(node.tag) == "extension"):
        for president in (node for node in extension.iter() if _local_name(node.tag) == "president"):
            for name in (node for node in president.iter() if _local_name(node.tag) == "name"
                         and node.attrib.get("type") == "authority-fnf"):
                part = next((_text(child) for child in name.iter()
                             if _local_name(child.tag) == "namePart" and _text(child)), "")
                if part:
                    fallback = _canonical_president(part)
                    if fallback == "Barack H. Obama":
                        return fallback
    return fallback or first_personal


def parse_mods_metadata(xml_content: bytes | str) -> dict[str, str]:
    """Extract the frozen MODS metadata fields without performing network I/O."""
    root = ET.fromstring(xml_content)
    title = ""
    for title_info in (node for node in root.iter() if _local_name(node.tag) == "titleInfo"):
        title_node = next((child for child in title_info if _local_name(child.tag) == "title"), None)
        if title_node is not None and _text(title_node):
            title = _text(title_node)
            break
    if not title:
        title_node = next((node for node in root.iter() if _local_name(node.tag) == "title"), None)
        title = _text(title_node)

    date_issued = ""
    for origin in (node for node in root.iter() if _local_name(node.tag) == "originInfo"):
        date_node = next((child for child in origin if _local_name(child.tag) == "dateIssued"), None)
        if date_node is not None:
            date_issued = _text(date_node)
            if date_issued:
                break
    if not date_issued:
        date_node = next((node for node in root.iter() if _local_name(node.tag) == "dateIssued"), None)
        date_issued = _text(date_node)

    subjects = []
    for subject in (node for node in root.iter() if _local_name(node.tag) == "subject"):
        levels = []
        for child in subject:
            if _local_name(child.tag) in {"level1", "level2", "level3"}:
                value = _text(child)
                if value:
                    levels.append(value)
        if levels:
            subjects.append("/".join(levels))
    # Preserve order while removing duplicate subject paths.
    mods_subjects = "; ".join(dict.fromkeys(subjects))
    return {
        "title": title,
        "date_issued": date_issued,
        "president": _name_from_mods(root),
        "mods_subjects": mods_subjects,
    }


def quarter_for_date(date_issued: str) -> str:
    parsed = dt.date.fromisoformat(date_issued)
    quarter = (parsed.month - 1) // 3 + 1
    return f"{parsed.year}-Q{quarter}"


def is_admitted_record(package_id: str, president: str, date_issued: str, title: str) -> bool:
    """Pure implementation of the four pre-registered Section 2.2 admission rules."""
    if not PACKAGE_RE.fullmatch((package_id or "").strip()):
        return False
    if (president or "").strip() != "Barack H. Obama":
        return False
    try:
        parsed = dt.date.fromisoformat((date_issued or "").strip())
    except (TypeError, ValueError):
        return False
    if parsed.isoformat() != (date_issued or "").strip():
        return False
    if not (FIRST_DATE <= parsed.isoformat() <= LAST_DATE):
        return False
    if PRO_FORMA_RE.match((title or "").strip()):
        return False
    return True


class _VisibleTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_stack: list[str] = []

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in {"script", "style", "noscript", "svg", "head"}:
            self.skip_stack.append(tag)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in self.skip_stack:
            index = len(self.skip_stack) - 1 - self.skip_stack[::-1].index(tag)
            del self.skip_stack[index:]

    def handle_data(self, data):
        if not self.skip_stack and data:
            self.parts.append(data)


def extract_html_text(html_content: bytes | str) -> str:
    """Extract visible text, excluding script/style/head and normalizing whitespace."""
    if isinstance(html_content, bytes):
        decoded = html_content.decode("utf-8-sig", errors="replace")
    else:
        decoded = html_content
    parser = _VisibleTextParser()
    parser.feed(decoded)
    parser.close()
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def extract_matching_excerpts(text: str, context_chars: int = 120) -> str:
    """Return merged verbatim contexts around the first hit of each Section 5 component."""
    intervals: list[tuple[int, int]] = []
    for pattern in SECTION_5_CONTEXT_PATTERNS:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            intervals.append((max(0, match.start() - context_chars),
                              min(len(text), match.end() + context_chars)))
    if not intervals:
        return ""
    intervals.sort()
    merged: list[list[int]] = []
    for start, end in intervals:
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return " || ".join(text[start:end].strip() for start, end in merged)


def _fetch_url_urllib(url: str, retries: int = 4) -> bytes:
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            request = Request(url, headers={"User-Agent": USER_AGENT})
            with urlopen(request, timeout=20) as response:
                raw = response.read(MAX_DOWNLOAD_BYTES + 1)
                if len(raw) > MAX_DOWNLOAD_BYTES:
                    raise ValueError(f"download exceeds {MAX_DOWNLOAD_BYTES} bytes: {url}")
                return raw
        except HTTPError as exc:
            last_error = exc
            if exc.code in {403, 404} or attempt >= retries:
                raise
        except (URLError, TimeoutError, OSError) as exc:
            last_error = exc
            if attempt >= retries:
                raise
        time.sleep(min(2 ** attempt, 12))
    raise RuntimeError(f"unable to fetch {url}: {last_error}")


def _valid_xml(raw: bytes) -> bool:
    try:
        ET.fromstring(raw)
        return True
    except (ET.ParseError, ValueError):
        return False


def _valid_html(raw: bytes) -> bool:
    return bool(raw and extract_html_text(raw))


def _curl_config_value(value: str) -> str:
    """Escape a value for a double-quoted curl config-file entry."""
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\r", "\\r").replace("\n", "\\n")


def _download_many(
    jobs: list[tuple[str, str]],
    validator,
    batch_size: int = BATCH_SIZE,
    label: str = "download",
) -> dict[str, bytes]:
    """Download in bounded parallel batches, with concurrent fallback for failed items."""
    output: dict[str, bytes] = {}
    total_batches = (len(jobs) + batch_size - 1) // batch_size

    def fetch_fallback(job: tuple[str, str]):
        key, url = job
        try:
            raw = _fetch_url_urllib(url)
            if not validator(raw):
                raise ValueError(f"fallback response failed validation: {url}")
            return key, raw, None
        except Exception as exc:
            return key, None, exc

    for batch_number, offset in enumerate(range(0, len(jobs), batch_size)):
        batch_started = time.monotonic()
        batch = jobs[offset:offset + batch_size]
        failed: list[tuple[str, str]] = []
        curl_ok = 0

        with tempfile.TemporaryDirectory(prefix=f"dcpd-batch-{batch_number}-") as temp_dir:
            targets: dict[str, Path] = {}
            config_lines: list[str] = []
            for index, (key, url) in enumerate(batch):
                target = Path(temp_dir) / f"{index:04d}.body"
                targets[key] = target
                config_lines.extend([
                    f'url = "{_curl_config_value(url)}"',
                    f'output = "{_curl_config_value(str(target))}"',
                ])

            cfg_path = Path(temp_dir) / "curl.conf"
            cfg_path.write_text("\n".join(config_lines) + "\n", encoding="utf-8")

            command = [
                "curl", "-sS", "--http2", "-Z", "--parallel-max", str(MAX_PARALLEL),
                "--fail", "--location", "--connect-timeout", "5", "--max-time", "15",
                "--retry", "1", "-A", USER_AGENT, "-K", str(cfg_path),
            ]
            try:
                subprocess.run(
                    command,
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
            except (FileNotFoundError, subprocess.TimeoutExpired):
                pass

            for key, url in batch:
                target = targets[key]
                try:
                    raw = target.read_bytes() if target.is_file() else b""
                except OSError:
                    raw = b""
                if validator(raw):
                    output[key] = raw
                    curl_ok += 1
                else:
                    failed.append((key, url))

        fallback_errors: list[str] = []
        first_error: Exception | None = None
        if failed:
            with ThreadPoolExecutor(max_workers=FALLBACK_WORKERS) as executor:
                for key, raw, error in executor.map(fetch_fallback, failed):
                    if error is not None:
                        fallback_errors.append(f"{key}: {error}")
                        if first_error is None:
                            first_error = error
                    else:
                        output[key] = raw

        elapsed = time.monotonic() - batch_started
        print(
            f"[{label}] batch {batch_number + 1}/{total_batches}: "
            f"total={len(batch)} curl_ok={curl_ok} fallback={len(failed)} "
            f"elapsed={elapsed:.1f}s",
            flush=True,
        )
        if fallback_errors:
            raise RuntimeError(
                f"{len(fallback_errors)} {label} item(s) failed validation after fallback; "
                f"first failure: {fallback_errors[0]}"
            ) from first_error

    return output

def _sitemap_locs(xml_content: bytes) -> list[str]:
    root = ET.fromstring(xml_content)
    return [
        _text(node).strip()
        for node in root.iter()
        if _local_name(node.tag) == "loc" and _text(node).strip()
    ]


def _collect_package_ids() -> list[str]:
    index_content = _fetch_url_urllib(SITEMAP_INDEX_URL)
    locs = _sitemap_locs(index_content)
    year_sitemaps: dict[int, list[str]] = defaultdict(list)
    for loc in locs:
        if "DCPD" not in loc.upper():
            continue
        for year in YEARS:
            if re.search(rf"(?<!\d){year}(?!\d)", loc):
                year_sitemaps[year].append(loc)
    missing_years = [year for year in YEARS if not year_sitemaps.get(year)]
    if missing_years:
        raise RuntimeError(f"DCPD sitemap index is missing year sitemaps: {missing_years}")

    package_ids: set[str] = set()
    for year in YEARS:
        for sitemap_url in sorted(set(year_sitemaps[year])):
            sitemap_content = _fetch_url_urllib(sitemap_url)
            for loc in _sitemap_locs(sitemap_content):
                match = re.search(r"(?:^|/)(DCPD-\d{9})(?:/|$)", loc)
                if match:
                    package_ids.add(match.group(1))
    if not package_ids:
        raise RuntimeError("DCPD year sitemaps contained no individual DCPD package IDs")
    return sorted(package_ids)


def build_corpus(output_path: Path = DEFAULT_OUTPUT) -> list[dict[str, str]]:
    print("[dcpd] collecting package IDs from GovInfo sitemaps", flush=True)
    package_ids = _collect_package_ids()
    print(f"[dcpd] package ID collection complete: {len(package_ids)} IDs", flush=True)
    metadata_jobs = [(package_id, METADATA_URL.format(package_id=package_id))
                     for package_id in package_ids]
    metadata: dict[str, dict[str, str]] = {}
    print(f"[dcpd] MODS metadata phase started: {len(metadata_jobs)} packages", flush=True)
    for offset in range(0, len(metadata_jobs), BATCH_SIZE):
        batch = metadata_jobs[offset:offset + BATCH_SIZE]
        raw_by_id = _download_many(batch, _valid_xml, label="mods")
        for package_id, _ in batch:
            metadata[package_id] = parse_mods_metadata(raw_by_id[package_id])
    print(f"[dcpd] MODS metadata phase complete: {len(metadata)} packages parsed", flush=True)

    admitted: list[dict[str, str]] = []
    for package_id in package_ids:
        record = metadata[package_id]
        if is_admitted_record(package_id, record["president"], record["date_issued"], record["title"]):
            admitted.append({
                "package_id": package_id,
                "date_issued": record["date_issued"],
                "quarter": quarter_for_date(record["date_issued"]),
                "president": record["president"],
                "title": record["title"],
                "mods_subjects": record["mods_subjects"],
                "matched_text_excerpts": "",
                "source_url": HTML_URL.format(package_id=package_id),
            })
    if not admitted:
        raise RuntimeError("DCPD admission rules produced an empty Obama corpus")

    html_jobs = [(row["package_id"], row["source_url"]) for row in admitted]
    print(f"[dcpd] HTML extraction phase started: {len(html_jobs)} admitted documents", flush=True)
    by_id = {row["package_id"]: row for row in admitted}
    for offset in range(0, len(html_jobs), BATCH_SIZE):
        batch = html_jobs[offset:offset + BATCH_SIZE]
        raw_by_id = _download_many(batch, _valid_html, label="html")
        for package_id, _ in batch:
            body = extract_html_text(raw_by_id[package_id])
            by_id[package_id]["matched_text_excerpts"] = extract_matching_excerpts(body)
    print(f"[dcpd] HTML extraction phase complete: {len(html_jobs)} documents processed", flush=True)

    admitted.sort(key=lambda row: (row["date_issued"], row["package_id"]))
    seen_ids = [row["package_id"] for row in admitted]
    if len(seen_ids) != len(set(seen_ids)):
        raise RuntimeError("duplicate package IDs found in admitted corpus")
    seen_quarters = {row["quarter"] for row in admitted}
    missing_quarters = sorted(set(EXPECTED_QUARTERS) - seen_quarters)
    if missing_quarters:
        raise RuntimeError(f"DCPD corpus is missing expected quarters: {missing_quarters}")

    fields = [
        "package_id", "date_issued", "quarter", "president", "title",
        "mods_subjects", "matched_text_excerpts", "source_url",
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(admitted)
    print(json.dumps({
        "package_ids_seen": len(package_ids),
        "admitted_records": len(admitted),
        "quarters": len(seen_quarters),
        "output": str(output_path),
    }, ensure_ascii=False))
    return admitted


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    build_corpus(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
