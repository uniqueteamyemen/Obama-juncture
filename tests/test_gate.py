import csv
import importlib.util
import io
import re
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from dataclasses import asdict
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "gate", Path(__file__).parents[1] / "scripts" / "run_gate.py"
)
gate = importlib.util.module_from_spec(spec)
sys.modules["gate"] = gate
spec.loader.exec_module(gate)


class GateTests(unittest.TestCase):
    def event(self):
        return {
            "event_id": "T-1",
            "date": "2008-11-04",
            "date_precision": "day",
            "event_description": "Voters elected Barack Obama as President in the 2008 general election.",
            "category": "Political",
            "sub_category": "Election",
            "decision_type": "formative",
            "decision_actor": "Voters",
            "impact_scope": "national",
            "source_url": "https://www.archives.gov/electoral-college/2008",
            "source_type": "primary",
            "source_archive_url": "https://web.archive.org/web/20200101000000/https://www.archives.gov/electoral-college/2008",
            "included_reason": "National Archives electoral record documents the 2008 result.",
            "interpretation": "",
            "gate_notes": "Human-authored historical review context.",
        }

    def primary_registry(self, url=None):
        url = url or self.event()["source_url"]
        return {
            gate.normalize_url(url): {
                "source_level": "1",
                "source_type": "primary",
            }
        }

    def fetch_side_effect(self, row, body, live_status="accessible", archive_status="accessible",
                          live_final=None, archive_body=None):
        def fake(url, *args, **kwargs):
            if url == row.get("source_archive_url"):
                return archive_status, archive_body if archive_body is not None else body, (
                    "archive fixture failure" if archive_status != "accessible" else ""
                ), url
            return live_status, body, ("live fixture failure" if live_status != "accessible" else ""), (
                live_final or url
            )
        return fake

    def test_offline_never_passes(self):
        row = self.event()
        result = gate.inspect_event(row, self.primary_registry(), True)
        self.assertEqual(result.status, "gate:flagged")
        self.assertEqual(result.access, "not_checked")

    def test_semantic_mismatch_flagged(self):
        row = self.event()
        body = "Indian Health Care Improvement Act reauthorization statement."
        with patch.object(gate, "fetch_source", side_effect=self.fetch_side_effect(row, body)):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertNotEqual(result.status, "gate:passed")
        self.assertTrue(any("F7:source_text_overlap" in item for item in result.blockers))

    def test_supported_live_and_archive_sources_can_pass(self):
        row = self.event()
        body = "Voters elected Barack Obama as President in the 2008 general election. 2008 Electoral College results."
        with patch.object(gate, "fetch_source", side_effect=self.fetch_side_effect(row, body)):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(result.status, "gate:passed")
        self.assertTrue(any("archive snapshot independently screened" in item for item in result.warnings))

    def test_govinfo_live_source_uses_30s_timeout_and_preserves_dual_gate(self):
        from email.message import Message

        row = self.event()
        live_url = "https://www.govinfo.gov/app/details/BILLS-109s2259is"
        archive_url = (
            "https://web.archive.org/web/20260723173402/"
            "https://www.govinfo.gov/app/details/BILLS-109s2259is/"
        )
        row.update({
            "event_id": "EVT-0036",
            "date": "2006-02-08",
            "event_description": (
                "Senator Barack Obama introduced S.2259, the Congressional Ethics "
                "Enforcement Commission Act of 2006, in the United States Senate."
            ),
            "source_url": live_url,
            "source_archive_url": archive_url,
            "included_reason": "GovInfo records the bill introduction and Obama sponsorship.",
        })
        body = row["event_description"]

        class FakeResponse:
            status = 200

            def __init__(self, url):
                self.url = url
                self.headers = Message()
                self.headers["Content-Type"] = "text/html; charset=utf-8"

            def __enter__(self): return self
            def __exit__(self, *args): return False
            def geturl(self): return self.url
            def read(self, size=-1): return body.encode("utf-8")

        registry = self.primary_registry(live_url)
        gate.fetch_source.cache_clear()
        calls = []

        def live_and_archive_success(request, timeout):
            calls.append((request.full_url, timeout))
            return FakeResponse(request.full_url)

        with patch.object(gate, "urlopen", side_effect=live_and_archive_success), \
             patch.object(gate.time, "sleep"):
            passed = gate.inspect_event(row, registry)

        self.assertEqual(passed.status, "gate:passed")
        self.assertEqual([url for url, _ in calls], [live_url, archive_url])
        self.assertGreaterEqual(calls[0][1], 25)
        self.assertGreaterEqual(calls[1][1], 45)

        # A live-source HTTP 403/404 remains terminal; the archive is not a fallback.
        for status_code in (403, 404):
            gate.fetch_source.cache_clear()
            failed_calls = []

            def live_http_error(request, timeout):
                failed_calls.append(request.full_url)
                raise gate.HTTPError(request.full_url, status_code, "Rejected", None, None)

            with patch.object(gate, "urlopen", side_effect=live_http_error), \
                 patch.object(gate.time, "sleep"):
                rejected = gate.inspect_event(row, registry)

            self.assertEqual(rejected.status, "gate:quarantined")
            self.assertEqual(failed_calls, [live_url])

        gate.fetch_source.cache_clear()

    def test_invalid_calendar_date_rejected(self):
        self.assertFalse(gate.valid_date("2008-19-44", "day"))

    def test_day_precision_requires_canonical_iso_format(self):
        self.assertFalse(gate.valid_date("20081104", "day"))
        self.assertFalse(gate.valid_date("2008-1-04", "day"))
        self.assertTrue(gate.valid_date("2008-11-04", "day"))

    def test_numeric_identifier_is_reported_exactly(self):
        score, evidence = gate.semantic_match(
            "President signed the Patient Protection and Affordable Care Act, Public Law 111-148 in 2010.",
            "President Barack Obama signed the Patient Protection and Affordable Care Act in 2010.",
        )
        self.assertIn("111-148", evidence["missing_numeric_anchors"])
        self.assertTrue(evidence["phrase_match"])
        self.assertGreater(score, 0)

    def test_claim_has_no_event_date_requirement(self):
        row = {
            "claim_id": "C-1",
            "claim_statement": "A claim about the policy record",
            "source_url": "https://www.archives.gov/electoral-college/2008",
            "source_type": "primary",
            "falsifier": "Evidence that disproves this claim",
        }
        body = "A claim about the policy record. The policy record is documented."
        with patch.object(gate, "fetch_source", return_value=("accessible", body, "", row["source_url"])):
            result = gate.inspect_claim(row, self.primary_registry(row["source_url"]))
        self.assertNotIn("D:invalid_date_or_precision", result.issues)
        self.assertTrue(any("analytical enrichment missing (advisory)" in item for item in result.warnings))

    def test_advisory_claim_fields_do_not_block_otherwise_valid_claim(self):
        row = {
            "claim_id": "C-2",
            "claim_statement": "The policy record contains a documented federal policy decision.",
            "source_url": "https://www.archives.gov/electoral-college/2008",
            "source_type": "primary",
            "falsifier": "A primary record contradicting this policy decision.",
        }
        body = "The policy record contains a documented federal policy decision in the official record."
        with patch.object(gate, "fetch_source", return_value=("accessible", body, "", row["source_url"])):
            result = gate.inspect_claim(row, self.primary_registry(row["source_url"]))
        self.assertEqual(result.status, "gate:passed")
        self.assertTrue(result.warnings)
        self.assertFalse(result.blockers)

    def test_source_type_registry_mismatch_flagged(self):
        row = self.event()
        row["source_type"] = "secondary"
        body = "Voters elected Barack Obama as President in the 2008 general election."
        with patch.object(gate, "fetch_source", side_effect=self.fetch_side_effect(row, body)):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertNotEqual(result.status, "gate:passed")
        self.assertTrue(any("source_type does not match" in item for item in result.issues))

    def test_secondary_registry_source_cannot_pass_as_primary_evidence(self):
        row = self.event()
        row["source_type"] = "institutional_secondary"
        registry = {
            gate.normalize_url(row["source_url"]): {
                "source_level": "1",
                "source_type": "institutional_secondary",
            }
        }
        body = "Voters elected Barack Obama as President in the 2008 general election."
        with patch.object(gate, "fetch_source", side_effect=self.fetch_side_effect(row, body)):
            result = gate.inspect_event(row, registry)
        self.assertEqual(result.status, "gate:flagged")
        self.assertTrue(any("F2:secondary_source" in item for item in result.blockers))

    def test_unrelated_redirect_host_blocks_pass(self):
        row = self.event()
        body = "Voters elected Barack Obama as President in the 2008 general election."
        with patch.object(
            gate, "fetch_source",
            side_effect=self.fetch_side_effect(row, body, live_final="https://unrelated-example.net/evidence"),
        ):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(result.status, "gate:flagged")
        self.assertTrue(any("redirect changed to an unrelated host" in item for item in result.blockers))

    def test_registry_url_normalization_is_narrow(self):
        self.assertEqual(
            gate.normalize_url("https://www.archives.gov/electoral-college/2008/#results"),
            "https://www.archives.gov/electoral-college/2008",
        )
        self.assertNotEqual(
            gate.normalize_url("https://www.archives.gov/electoral-college/2008?source=a"),
            gate.normalize_url("https://www.archives.gov/electoral-college/2008?source=b"),
        )

    def test_html_extractor_omits_script_and_head_content(self):
        parser = gate.TextExtractor()
        parser.feed("<html><head>hidden title</head><body>Visible evidence<script>fake evidence</script></body></html>")
        extracted = " ".join(parser.parts)
        self.assertIn("Visible evidence", extracted)
        self.assertNotIn("hidden title", extracted)
        self.assertNotIn("fake evidence", extracted)

    def test_unreadable_source_is_quarantined(self):
        row = self.event()
        with patch.object(
            gate, "fetch_source",
            side_effect=self.fetch_side_effect(row, "", live_status="unreadable", archive_status="unreadable"),
        ):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(result.status, "gate:quarantined")

    def test_archive_url_must_point_to_the_same_source(self):
        row = self.event()
        archived_url = row["source_archive_url"]
        self.assertTrue(gate.archive_snapshot_matches(row["source_url"], archived_url))
        self.assertFalse(gate.archive_snapshot_matches(
            row["source_url"],
            "https://web.archive.org/web/20200101000000/https://example.org/different-source",
        ))

        # Wayback retries transport/TLS exceptions with the extended budget,
        # but an HTTP 404 is a definitive archive failure and is not retried.
        from email.message import Message

        class FakeResponse:
            status = 200
            headers = Message()
            headers.set_type("text/html")
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def geturl(self): return archived_url
            def read(self, size=-1):
                return (b"<html><body>This archived source contains independently verifiable "
                        b"historical evidence and enough visible text for the archive extraction contract.</body></html>")

        gate.fetch_source.cache_clear()
        attempts = []
        def network_then_success(*args, **kwargs):
            attempts.append(kwargs["timeout"])
            if len(attempts) <= 5:
                raise gate.URLError(gate.ssl.SSLError("TLS handshake timed out"))
            return FakeResponse()
        with patch.object(gate, "urlopen", side_effect=network_then_success), patch.object(gate.time, "sleep"):
            access, _, _, _ = gate.fetch_source(archived_url, timeout=20, retries=4)
        self.assertEqual(access, "accessible")
        self.assertEqual(len(attempts), 6)
        self.assertTrue(all(timeout >= 45 for timeout in attempts))

        gate.fetch_source.cache_clear()
        attempts.clear()
        def http_not_found(*args, **kwargs):
            attempts.append(kwargs["timeout"])
            raise gate.HTTPError(archived_url, 404, "Not Found", None, None)
        with patch.object(gate, "urlopen", side_effect=http_not_found), patch.object(gate.time, "sleep"):
            access, _, detail, _ = gate.fetch_source(archived_url, timeout=20, retries=4)
        self.assertEqual(access, "unavailable")
        self.assertEqual(len(attempts), 1)
        self.assertIn("404", detail)
        gate.fetch_source.cache_clear()

    def test_missing_archive_blocks_event_pass(self):
        row = self.event()
        row["source_archive_url"] = ""
        body = "Voters elected Barack Obama as President in the 2008 general election."
        with patch.object(gate, "fetch_source", return_value=("accessible", body, "", row["source_url"])):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(result.status, "gate:flagged")
        self.assertTrue(any("archive snapshot missing" in item for item in result.blockers))

        # An accessible live source still cannot pass while its required archive is unavailable.
        row = self.event()
        body = "Voters elected Barack Obama as President in the 2008 general election. 2008 Electoral College results."
        def unavailable_archive(url, *args, **kwargs):
            if url == row["source_archive_url"]:
                return "unavailable", "", "HTTP 404: Not Found", row["source_archive_url"]
            return "accessible", body, "", row["source_url"]
        with patch.object(gate, "fetch_source", side_effect=unavailable_archive):
            unavailable = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(unavailable.status, "gate:flagged")
        self.assertTrue(any("archive_snapshot_unavailable" in item for item in unavailable.blockers))

    def test_csv_overflow_columns_are_rejected(self):
        row = self.event()
        row[None] = ["unexpected-extra-column"]
        body = "Voters elected Barack Obama as President in the 2008 general election."
        with patch.object(gate, "fetch_source", side_effect=self.fetch_side_effect(row, body)):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertTrue(any("CSV row has extra columns" in item for item in result.issues))
        self.assertNotEqual(result.status, "gate:passed")

    def test_artifact_manifest_uses_evaluated_commit_and_hashes_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            output_dir = Path(tmp)
            with patch.object(gate, "OUT", output_dir), patch.dict(
                os.environ,
                {"GITHUB_RUN_ID": "test-run", "GATE_EVALUATED_SHA": "evaluated-head-sha", "GITHUB_REPOSITORY": "test-owner/test-repo"},
            ):
                gate.write_outputs([])
            manifest = json.loads((output_dir / "artifact_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(
                tuple(manifest),
                ("run_id", "commit_sha", "repository", "replay_command", "files"),
            )
            self.assertEqual(manifest["run_id"], "test-run")
            self.assertEqual(manifest["commit_sha"], "evaluated-head-sha")
            self.assertEqual(manifest["repository"], "test-owner/test-repo")
            self.assertEqual(manifest["replay_command"], gate.REPLAY_COMMAND)
            for name, digest in manifest["files"].items():
                self.assertEqual(digest, gate._sha256(output_dir / name))

            labels = json.loads((output_dir / "labels.json").read_text(encoding="utf-8"))
            self.assertEqual(tuple(labels), ("statuses", "flags"))
            with (output_dir / "gate_results.csv").open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(reader.fieldnames, list(gate.GATE_RESULTS_FIELDS))

    def test_persist_preserves_human_notes_and_replaces_prior_gate_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            (data_dir / "timeline.csv").write_text(
                "event_id,gate_status,gate_notes,source_archive_url\n"
                "T-1,passed,Human context | [Gate] old machine note,\n",
                encoding="utf-8",
            )
            (data_dir / "investigation_queue.csv").write_text("claim_id,status\n", encoding="utf-8")
            finding = gate.Finding(
                "T-1", "event", "gate:flagged",
                issues=["new source issue"], description="event", url="https://example.gov",
                access="accessible", archive_url="https://web.archive.org/web/20200101000000/https://example.gov",
            )
            with patch.object(gate, "DATA", data_dir):
                gate.persist([finding])
            content = (data_dir / "timeline.csv").read_text(encoding="utf-8")
            self.assertIn("Human context", content)
            self.assertIn("[Gate] new source issue", content)
            self.assertNotIn("old machine note", content)


    def test_official_corroboration_sources_are_registered_without_duplicate_ids(self):
        rows, _ = gate.read_csv(gate.ROOT / "reference" / "source_registry.csv")
        ids = [row["source_id"] for row in rows]
        self.assertEqual(len(ids), len(set(ids)))
        expected = {
            "SRC-008": "https://www.fec.gov/resources/cms-content/documents/tables2008.pdf",
            "SRC-009": "https://www.govinfo.gov/content/pkg/PLAW-111publ2/html/PLAW-111publ2.htm",
            "SRC-010": "https://obamawhitehouse.archives.gov/the-press-office/remarks-president-upon-signing-lilly-ledbetter-bill",
            "SRC-011": "https://www.govinfo.gov/content/pkg/PLAW-111publ148/html/PLAW-111publ148.htm",
            "SRC-012": "https://obamawhitehouse.archives.gov/realitycheck/the-press-office/2011/05/02/remarks-president-osama-bin-laden",
            "SRC-013": "https://obamawhitehouse.archives.gov/photos-and-video/video/president-obama-signs-health-reform-law",
            "SRC-014": "https://obamawhitehouse.archives.gov/the-press-office/remarks-president-and-vice-president-signing-health-insurance-reform-bill/",
        }
        actual = {row["source_id"]: row["url"] for row in rows}
        for source_id, url in expected.items():
            self.assertEqual(actual.get(source_id), url)

    def test_corrected_timeline_sources_are_registered(self):
        rows, _ = gate.read_csv(gate.ROOT / "data" / "timeline.csv")
        by_id = {row["event_id"]: row for row in rows}
        registry = gate.registry_map()
        self.assertIn(
            gate.normalize_url("https://obamawhitehouse.archives.gov/the-press-office/remarks-president-upon-signing-lilly-ledbetter-bill"),
            registry,
        )
        self.assertIn(
            gate.normalize_url("https://obamawhitehouse.archives.gov/photos-and-video/video/president-obama-signs-health-reform-law"),
            registry,
        )
        self.assertEqual(
            gate.normalize_url(by_id["EVT-0003"]["source_url"]),
            gate.normalize_url("https://obamawhitehouse.archives.gov/the-press-office/remarks-president-upon-signing-lilly-ledbetter-bill"),
        )
        self.assertEqual(
            gate.normalize_url(by_id["EVT-0004"]["source_url"]),
            gate.normalize_url("https://obamawhitehouse.archives.gov/photos-and-video/video/president-obama-signs-health-reform-law"),
        )

        self.assertEqual(
            gate.normalize_url(by_id["EVT-0005"]["source_url"]),
            gate.normalize_url("https://obamawhitehouse.archives.gov/realitycheck/the-press-office/2011/05/02/remarks-president-osama-bin-laden"),
        )


    def test_read_only_ui_contract_and_manual_dispatch_inputs(self):
        claim_template = (gate.ROOT / ".github" / "ISSUE_TEMPLATE" / "claim.yml").read_text(encoding="utf-8")
        self.assertIn("id: claimed_by", claim_template)
        self.assertIn("label: Claimed By", claim_template)
        self.assertIn("required: false", claim_template)
        self.assertIn("id: source_url", claim_template)
        self.assertIn("placeholder: https://", claim_template)
        self.assertIn("options: [primary, secondary, biography, institutional_secondary]", claim_template)

        workflow = (gate.ROOT / ".github" / "workflows" / "gate-check.yml").read_text(encoding="utf-8")
        self.assertIn("type: choice", workflow)
        self.assertIn("- dry-run", workflow)
        self.assertIn("- write", workflow)
        self.assertIn("type: boolean", workflow)
        self.assertIn("GATE_MODE", workflow)
        self.assertIn("GATE_OFFLINE", workflow)
        self.assertIn("ref: ${{ github.event.pull_request.head.sha || github.ref }}", workflow)
        for output in (
            "outputs/gate_summary.md",
            "outputs/gate_report.md",
            "outputs/gate_results.csv",
            "outputs/labels.json",
            "outputs/artifact_manifest.json",
        ):
            self.assertIn(output, workflow)


    def test_archive_snapshot_matches_preserves_query_parameters_and_percent_encoding(self):
        source = "https://www.elections.il.gov/ElectionOperations/ElectionVoteTotals.aspx?ID=oYoa3FYF460%3D&OfficeType=LpWf6lpbWOfBN3kEuxRi3A%3D%3D"
        snapshot = "https://web.archive.org/web/20261203200115/" + source
        self.assertTrue(gate.archive_snapshot_matches(source, snapshot))
        self.assertFalse(gate.archive_snapshot_matches(
            source,
            "https://web.archive.org/web/20261203200115/https://www.elections.il.gov/ElectionOperations/ElectionVoteTotals.aspx?ID=oYoa3FYF460%3D&OfficeType=DIFFERENT",
        ))
        self.assertFalse(gate.archive_snapshot_matches(
            source,
            "https://web.archive.org/web/20261203200115/https://example.org/ElectionVoteTotals.aspx?ID=oYoa3FYF460%3D&OfficeType=LpWf6lpbWOfBN3kEuxRi3A%3D%3D",
        ))


    def test_incremental_baseline_reuse_blocks_modified_nonpassed_and_offline_rows(self):
        row = self.event()
        row["gate_status"] = "flagged"
        row["gate_notes"] = "Current machine note"

        baseline = dict(row)
        baseline["gate_status"] = "passed"
        baseline["gate_notes"] = "Previously verified machine note"

        registry = self.primary_registry()
        self.assertTrue(gate._can_reuse_baseline(row, baseline, registry, offline=False))
        self.assertFalse(gate._can_reuse_baseline(row, baseline, registry, offline=True))

        modified = dict(row)
        modified["event_description"] = modified["event_description"] + " Updated wording."
        self.assertFalse(gate._can_reuse_baseline(modified, baseline, registry, offline=False))

        nonpassed = dict(baseline)
        nonpassed["gate_status"] = "flagged"
        self.assertFalse(gate._can_reuse_baseline(row, nonpassed, registry, offline=False))

    def test_per_host_locks_and_cache_clear_preserve_gate_contract(self):
        self.assertTrue(callable(getattr(gate.fetch_source, "cache_clear", None)))

        same_host_a = gate._host_lock("https://example.org/first")
        same_host_b = gate._host_lock("https://EXAMPLE.ORG/second")
        other_host = gate._host_lock("https://different.example/first")
        self.assertIs(same_host_a, same_host_b)
        self.assertIsNot(same_host_a, other_host)
        self.assertIs(
            gate._host_lock("https://web.archive.org/cdx/search"),
            gate._host_lock("https://web.archive.org/web/20200101000000/https://example.org"),
        )

        url = "https://cache-contract.example/resource"
        gate.fetch_source.cache_clear()
        with patch.object(
            gate, "_fetch_source_locked",
            return_value=("accessible", "cached test body", "", url),
        ) as fetch_locked:
            gate.fetch_source(url)
            gate.fetch_source(url)
            self.assertEqual(fetch_locked.call_count, 1)
            gate.fetch_source.cache_clear()
            gate.fetch_source(url)
            self.assertEqual(fetch_locked.call_count, 2)
        gate.fetch_source.cache_clear()

        workflow = (gate.ROOT / ".github" / "workflows" / "gate-check.yml").read_text(encoding="utf-8")
        self.assertIn("--changed-from", workflow)
        self.assertIn("fetch-depth: 0", workflow)

    def test_archive_http_503_retries_but_404_remains_terminal(self):
        from email.message import Message

        archive_url = (
            "https://web.archive.org/web/20200101000000/"
            "https://www.archives.gov/electoral-college/2008"
        )

        class FakeResponse:
            status = 200

            def __init__(self, url):
                self.url = url
                self.headers = Message()
                self.headers["Content-Type"] = "text/html; charset=utf-8"

            def __enter__(self): return self
            def __exit__(self, *args): return False
            def geturl(self): return self.url
            def read(self, size=-1):
                return (
                    b"<html><body>This archived source contains independently "
                    b"verifiable historical evidence and enough visible text "
                    b"for the archive extraction contract.</body></html>"
                )

        gate.fetch_source.cache_clear()
        attempts = []

        def transient_then_success(request, timeout):
            attempts.append(request.full_url)
            if len(attempts) <= 2:
                raise gate.HTTPError(
                    request.full_url, 503, "Service Unavailable",
                    {"Retry-After": "0"}, None,
                )
            return FakeResponse(request.full_url)

        with (
            patch.object(gate, "urlopen", side_effect=transient_then_success),
            patch.object(gate.time, "sleep") as sleep,
        ):
            access, _, detail, final_url = gate.fetch_source(archive_url, timeout=20, retries=4)

        self.assertEqual(access, "accessible", detail)
        self.assertEqual(final_url, archive_url)
        self.assertEqual(len(attempts), 3)
        sleep.assert_any_call(10)
        sleep.assert_any_call(20)

        gate.fetch_source.cache_clear()
        terminal_attempts = []

        def not_found(request, timeout):
            terminal_attempts.append(request.full_url)
            raise gate.HTTPError(request.full_url, 404, "Not Found", None, None)

        with (
            patch.object(gate, "urlopen", side_effect=not_found),
            patch.object(gate.time, "sleep"),
        ):
            access, _, detail, _ = gate.fetch_source(archive_url, timeout=20, retries=4)

        self.assertEqual(access, "unavailable")
        self.assertIn("404", detail)
        self.assertEqual(len(terminal_attempts), 1)
        gate.fetch_source.cache_clear()


    def _write_cli_fixture(self, root, event_count=4, claim_count=2):
        data_dir = root / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        events = []
        for index in range(event_count):
            row = self.event()
            row["event_id"] = f"T-{index + 1}"
            row["event_description"] = f"fixture event {index + 1}"
            row["gate_status"] = ""
            row["gate_notes"] = ""
            events.append(row)
        with (data_dir / "timeline.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(events[0]) if events else ["event_id"])
            writer.writeheader()
            writer.writerows(events)
        claims = [{
            "claim_id": f"C-{index + 1}", "claim_statement": f"fixture claim {index + 1}",
            "status": "", "source_url": "https://www.archives.gov/electoral-college/2008",
            "source_type": "primary", "falsifier": "A primary record that contradicts this claim.",
        } for index in range(claim_count)]
        with (data_dir / "investigation_queue.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(claims[0]) if claims else ["claim_id", "status"])
            writer.writeheader()
            writer.writerows(claims)
        return data_dir, events, claims

    def _run_gate_cli(self, argv, data_dir, out_dir):
        with (
            patch.object(gate, "DATA", data_dir),
            patch.object(gate, "OUT", out_dir),
            patch.object(gate, "registry_map", return_value={}),
            patch.object(gate, "inspect_event", side_effect=lambda row, registry, offline=False, create_archive=False: gate.Finding(
                row["event_id"], "event", "gate:passed", description=row["event_description"],
                url=row["source_url"], access="accessible", match_score=1.0,
                evidence="stable-event-evidence", archive_url=row.get("source_archive_url", ""),
            )),
            patch.object(gate, "inspect_claim", side_effect=lambda row, registry, offline=False: gate.Finding(
                row["claim_id"], "claim", "gate:passed", description=row["claim_statement"],
                url=row["source_url"], access="accessible", match_score=1.0, evidence="stable-claim-evidence",
            )),
            patch.object(sys, "argv", ["run_gate.py", *argv]),
        ):
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                result = gate.main()
            return result, stdout.getvalue(), stderr.getvalue()

    def test_plan_json_reports_baseline_reuse_and_offline_disables_it(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir, events, _ = self._write_cli_fixture(root, event_count=1, claim_count=2)
            out_dir = root / "outputs"
            with (
                patch.object(gate, "DATA", data_dir), patch.object(gate, "OUT", out_dir),
                patch.object(gate, "registry_map", return_value={}),
                patch.object(gate, "_load_baseline_events", return_value={"T-1": events[0]}) as load_baseline,
                patch.object(gate, "_can_reuse_baseline", return_value=True),
                patch.object(gate, "write_outputs", side_effect=AssertionError("plan must not write")),
                patch.object(gate, "persist", side_effect=AssertionError("plan must not persist")),
                patch.object(sys, "argv", ["run_gate.py", "--changed-from", "base-ref", "--plan"]),
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(gate.main(), 0)
                planned = json.loads(output.getvalue())
            self.assertEqual(planned, {"total_events": 1, "reused_events": 1, "pending_events": 0, "pending_claims": 2, "baseline_available": True})
            load_baseline.assert_called_once_with("base-ref")
            self.assertFalse(out_dir.exists())
            with (
                patch.object(gate, "DATA", data_dir), patch.object(gate, "OUT", out_dir),
                patch.object(gate, "registry_map", return_value={}),
                patch.object(gate, "_load_baseline_events") as offline_load,
                patch.object(gate, "_can_reuse_baseline", side_effect=AssertionError("offline cannot reuse")),
                patch.object(gate, "write_outputs", side_effect=AssertionError("plan must not write")),
                patch.object(gate, "persist", side_effect=AssertionError("plan must not persist")),
                patch.object(sys, "argv", ["run_gate.py", "--changed-from", "base-ref", "--offline", "--plan"]),
            ):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(gate.main(), 0)
                offline_plan = json.loads(output.getvalue())
            self.assertEqual(offline_plan["reused_events"], 0)
            self.assertEqual(offline_plan["pending_events"], 1)
            self.assertFalse(offline_plan["baseline_available"])
            offline_load.assert_not_called()
            self.assertFalse(out_dir.exists())

    def test_multi_shard_round_trip_matches_single_outputs_and_write_semantics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            single_data, _, _ = self._write_cli_fixture(root / "single")
            single_out = root / "single" / "outputs"
            result, _, _ = self._run_gate_cli(["--write"], single_data, single_out)
            self.assertEqual(result, 0)
            expected_csv = (single_out / "gate_results.csv").read_bytes()
            expected_labels = (single_out / "labels.json").read_bytes()

            shard_data, _, _ = self._write_cli_fixture(root / "sharded")
            shard_out, shard_dir = root / "sharded" / "outputs", root / "sharded" / ".gate_shards"
            shard_dir.mkdir(parents=True)
            for index in range(2):
                with patch.object(gate, "persist", side_effect=AssertionError("shard must not persist")):
                    result, _, _ = self._run_gate_cli([
                        "--write", "--shard-index", str(index), "--shard-total", "2",
                        "--shard-out", str(shard_dir / f"shard-{index}.json"),
                    ], shard_data, shard_out)
                self.assertEqual(result, 0)
                self.assertFalse(shard_out.exists())
            with patch.object(gate, "persist", wraps=gate.persist) as persist_spy:
                result, _, _ = self._run_gate_cli(["--write", "--merge-shards", str(shard_dir)], shard_data, shard_out)
                self.assertEqual(result, 0)
                persist_spy.assert_called_once()
            self.assertEqual((shard_out / "gate_results.csv").read_bytes(), expected_csv)
            self.assertEqual((shard_out / "labels.json").read_bytes(), expected_labels)
            with (shard_data / "timeline.csv").open(encoding="utf-8", newline="") as stream:
                self.assertTrue(all(row["gate_status"] == "passed" for row in csv.DictReader(stream)))
            with (shard_data / "investigation_queue.csv").open(encoding="utf-8", newline="") as stream:
                self.assertTrue(all(row["status"] == "passed" for row in csv.DictReader(stream)))

            dry_data, _, _ = self._write_cli_fixture(root / "dry-merge")
            dry_out, dry_shards = root / "dry-merge" / "outputs", root / "dry-merge" / ".gate_shards"
            dry_shards.mkdir(parents=True)
            for index in range(2):
                result, _, _ = self._run_gate_cli([
                    "--shard-index", str(index), "--shard-total", "2",
                    "--shard-out", str(dry_shards / f"shard-{index}.json"),
                ], dry_data, dry_out)
                self.assertEqual(result, 0)
            with patch.object(gate, "persist", side_effect=AssertionError("dry-run must not persist")):
                result, _, _ = self._run_gate_cli(["--dry-run", "--merge-shards", str(dry_shards)], dry_data, dry_out)
                self.assertEqual(result, 0)

    def test_merge_rejects_missing_or_duplicated_shards_with_exit_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir, events, claims = self._write_cli_fixture(root, event_count=2, claim_count=1)
            shard0 = {
                "shard_index": 0, "shard_total": 2,
                "events": {"0": asdict(gate.Finding(events[0]["event_id"], "event", "gate:passed"))},
                "claims": {"0": asdict(gate.Finding(claims[0]["claim_id"], "claim", "gate:passed"))},
            }
            missing = root / "missing"
            missing.mkdir()
            (missing / "shard-0.json").write_text(json.dumps(shard0), encoding="utf-8")
            result, _, err = self._run_gate_cli(["--merge-shards", str(missing)], data_dir, root / "out-missing")
            self.assertEqual(result, 2)
            self.assertIn("merge failed", err.lower())

            duplicate = root / "duplicate"
            duplicate.mkdir()
            (duplicate / "a.json").write_text(json.dumps(shard0), encoding="utf-8")
            another = {
                "shard_index": 0, "shard_total": 2,
                "events": {"1": asdict(gate.Finding(events[1]["event_id"], "event", "gate:passed"))},
                "claims": {},
            }
            (duplicate / "b.json").write_text(json.dumps(another), encoding="utf-8")
            result, _, err = self._run_gate_cli(["--merge-shards", str(duplicate)], data_dir, root / "out-duplicate")
            self.assertEqual(result, 2)
            self.assertIn("merge failed", err.lower())

    def test_matrix_workflow_contains_sharding_and_preserves_every_checkout_ref(self):
        workflow = (gate.ROOT / ".github" / "workflows" / "gate-check.yml").read_text(encoding="utf-8")
        for text in ("  plan-gate:", "  evidence-gate-shard:", "fail-fast: false", "--merge-shards", ".gate_shards"):
            self.assertIn(text, workflow)
        expected = "ref: ${{ github.event.pull_request.head.sha || github.ref }}"
        count = 0
        lines = workflow.splitlines()
        for index, line in enumerate(lines):
            if re.search(r"uses:\s*actions/checkout@", line):
                count += 1
                block = "\n".join(lines[index:index + 9])
                self.assertIn(expected, block)
                self.assertIn("fetch-depth: 0", block)
                self.assertNotIn("github.sha", block)
        self.assertGreaterEqual(count, 3)



    def test_partition_rejects_empty_and_duplicate_ids_before_inspection(self):
        registry = {}
        with self.assertRaisesRegex(ValueError, "empty event_id"):
            gate._partition_events([{"event_id": ""}], [], registry, None, False)
        with self.assertRaisesRegex(ValueError, "duplicate record ID"):
            gate._partition_events(
                [{"event_id": "DUP"}, {"event_id": "DUP"}], [],
                registry, None, False,
            )
        with self.assertRaisesRegex(ValueError, "duplicate record ID"):
            gate._partition_events(
                [{"event_id": "SAME"}], [{"claim_id": "SAME"}],
                registry, None, False,
            )


    def test_v3_status_events_are_screened_and_persisted_without_touching_timeline(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data_dir, _, _ = self._write_cli_fixture(root, event_count=2, claim_count=1)
            timeline_path = data_dir / "timeline.csv"
            timeline_rows, timeline_fields = gate.read_csv(timeline_path)
            for row in timeline_rows:
                row["gate_status"] = "passed"
                row["gate_notes"] = ""
            with timeline_path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=timeline_fields, lineterminator="\n")
                writer.writeheader()
                writer.writerows(timeline_rows)
            timeline_before = timeline_path.read_bytes()

            v3_path = data_dir / "v3_issue_status_events.csv"
            v3_fields = [
                "event_id","issue_id","status_transition","quarter","date","date_precision",
                "event_description","category","sub_category","source_url","source_type","included_reason",
                "decision_type","decision_actor","impact_scope","source_archive_url","gate_status","gate_notes",
            ]
            v3_row = {
                "event_id": "V3-EVT-001", "issue_id": "ISS-01", "status_transition": "open",
                "quarter": "2009-Q1", "date": "2009-01-22", "date_precision": "day",
                "event_description": "President Barack Obama signed Executive Order 13492 directing review of Guantanamo detention facilities.",
                "category": "Security", "sub_category": "Executive_Order",
                "source_url": "https://obamawhitehouse.archives.gov/the-press-office/closure-guantanamo-detention-facilities",
                "source_type": "primary", "included_reason": "The executive order records the detention review and closure directive.",
                "decision_type": "exerted", "decision_actor": "Obama", "impact_scope": "national",
                "source_archive_url": "https://web.archive.org/web/20261206170303/https://obamawhitehouse.archives.gov/the-press-office/closure-guantanamo-detention-facilities",
                "gate_status": "", "gate_notes": "",
            }
            with v3_path.open("w", encoding="utf-8", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=v3_fields, lineterminator="\n")
                writer.writeheader()
                writer.writerow(v3_row)

            out_dir = root / "outputs"
            result, _, err = self._run_gate_cli(["--write"], data_dir, out_dir)
            self.assertEqual(result, 0, err)
            self.assertEqual(timeline_path.read_bytes(), timeline_before)

            with v3_path.open(encoding="utf-8", newline="") as stream:
                persisted = list(csv.DictReader(stream))
            self.assertEqual(persisted[0]["gate_status"], "passed")

            with (out_dir / "gate_results.csv").open(encoding="utf-8", newline="") as stream:
                findings = list(csv.DictReader(stream))
            v3_findings = [row for row in findings if row["record_id"] == "V3-EVT-001"]
            self.assertEqual(len(v3_findings), 1)
            self.assertEqual(v3_findings[0]["kind"], "v3_status_event")
            self.assertEqual(v3_findings[0]["status"], "gate:passed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
