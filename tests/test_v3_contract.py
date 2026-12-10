"""Pre-registration and acceptance contract tests for v3 (abandonment_signal).

Contract documentation tests run on every commit.
Runtime acceptance tests are staged strictly by delivery PR:
- RUN_V3_CORPUS_TESTS=1   (enabled in CI by PR #19 once DCPD corpus lands)
- RUN_V3_DETECTOR_TESTS=1 (enabled in CI by PR #21 once abandonment detector lands)
"""

from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "docs" / "v3_preregistration.md"


class V3PreregistrationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC_PATH.read_text(encoding="utf-8")

    def test_scope_is_locked_to_obama_active_presidency_only(self):
        for required in (
            "2009-Q1",
            "2017-Q1",
            "33 quarterly periods",
            "2009-01-20 through 2017-01-19",
            "not_applicable",
            "2017-01-20",
        ):
            self.assertIn(required, self.spec)

    def test_dcpd_corpus_and_digest_exclusions_are_documented(self):
        for required in (
            "Daily Compilation of Presidential Documents",
            "DCPD_sitemap_index.xml",
            "^DCPD-\\d{9}$",
            "Barack H. Obama",
            "DIGEST",
            "CHECKLIST",
            "ACTSAPPROVED",
            "NOMINATIONS",
            "Continuation of the National Emergency",
        ):
            self.assertIn(required, self.spec)

    def test_causal_no_lookahead_and_onset_only_rules_are_specified(self):
        for required in (
            "attention_share",
            "issue_status",
            "abandonment_onset",
            "No-Lookahead",
            "No motive, bad faith, or internal intent may be inferred",
            "onset-only",
        ):
            self.assertIn(required, self.spec)

    def test_six_frozen_issues_and_split_are_preregistered(self):
        for issue_id in ("ISS-01", "ISS-02", "ISS-03", "ISS-04", "ISS-05", "ISS-06"):
            self.assertIn(issue_id, self.spec)
        self.assertEqual(len(re.findall(r"^\|\s*\*\*calibration\b", self.spec, re.M)), 2)
        self.assertEqual(len(re.findall(r"^\|\s*\*\*cold_test\b", self.spec, re.M)), 4)
        self.assertGreaterEqual(len(re.findall(r"negative control", self.spec, re.I)), 3)

    def test_v2_engine_and_data_remain_isolated_from_v3(self):
        for required in (
            "scripts/detect_juncture.py",
            "data/timeline.csv",
            "data/anchors.csv",
            "data/divergence_pairs.csv",
        ):
            self.assertIn(required, self.spec)

    def test_pr17_amendments_close_denominator_baseline_and_sample_size_gaps(self):
        for required in (
            "Amendment A1",
            "N_i[t]` and `N_total[t]",
            "Amendment A2",
            "[t_0(i), t_0(i) + 2]",
            "without zero-imputation",
            "Amendment A3",
            "S_min = 0.005",
            "n=2",
            "does **not** establish statistical generalization",
            "Amendment A4",
        ):
            self.assertIn(required, self.spec)
        self.assertNotIn("t_{\\text{close}}(i) - 1", self.spec)


class V3CorpusBuilderUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        builder_path = ROOT / "scripts" / "fetch_v3_dcpd.py"
        spec = importlib.util.spec_from_file_location("fetch_v3_dcpd", builder_path)
        if spec is None or spec.loader is None:
            raise RuntimeError("Unable to load fetch_v3_dcpd.py")
        cls.builder = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.builder)

    def test_package_id_president_and_tenure_admission_rules(self):
        admit = self.builder.is_admitted_record
        self.assertTrue(admit("DCPD-200900001", "Barack H. Obama", "2009-01-20", "Remarks by the President"))
        for package_id in (
            "DCPD-2009DIGEST",
            "DCPD-2009CHECKLIST",
            "DCPD-2009ACTSAPPROVED",
            "DCPD-2009NOMINATIONS",
            "DIGEST-200900001",
            "DCPD-200900001-extra",
        ):
            self.assertFalse(admit(package_id, "Barack H. Obama", "2009-02-01", "Remarks"))
        self.assertFalse(admit("DCPD-200900001", "George W. Bush", "2009-01-19", "Remarks"))
        self.assertFalse(admit("DCPD-200900001", "Barack H. Obama", "2009-01-19", "Remarks"))
        self.assertFalse(admit("DCPD-201700001", "Donald J. Trump", "2017-01-20", "Remarks"))
        self.assertFalse(admit("DCPD-201700001", "Barack H. Obama", "2017-01-20", "Remarks"))

    def test_only_the_exact_pro_forma_title_prefix_is_excluded(self):
        admit = self.builder.is_admitted_record
        self.assertFalse(admit(
            "DCPD-201000001", "Barack H. Obama", "2010-02-01",
            "Continuation of the National Emergency with Respect to ...",
        ))
        self.assertFalse(admit(
            "DCPD-201000001", "Barack H. Obama", "2010-02-01",
            "continuation of the national emergency in another year",
        ))
        self.assertTrue(admit(
            "DCPD-201000001", "Barack H. Obama", "2010-02-01",
            "A Continuation of the National Emergency",
        ))
        self.assertTrue(admit(
            "DCPD-201000001", "Barack H. Obama", "2010-02-01",
            "Continuation for the National Emergency",
        ))

    def test_quarter_computation_and_tenure_boundary_quarters(self):
        quarter = self.builder.quarter_for_date
        self.assertEqual(quarter("2009-01-20"), "2009-Q1")
        self.assertEqual(quarter("2009-04-01"), "2009-Q2")
        self.assertEqual(quarter("2017-01-19"), "2017-Q1")
        with self.assertRaises(ValueError):
            quarter("2017-13-01")

    def test_mods_metadata_parser_extracts_title_date_president_and_subjects(self):
        xml = b"""<?xml version="1.0" encoding="UTF-8"?>
        <mods xmlns="http://www.loc.gov/mods/v3">
          <titleInfo><title>Remarks by the President</title></titleInfo>
          <name type="personal"><namePart>Gibbs, Robert</namePart></name>
          <name type="personal"><namePart>Obama, Barack H.</namePart></name>
          <originInfo><dateIssued>2010-01-27</dateIssued></originInfo>
          <subject><level1>Government</level1><level2>Executive Branch</level2><level3>Presidential Documents</level3></subject>
        </mods>"""
        parsed = self.builder.parse_mods_metadata(xml)
        self.assertEqual(parsed["title"], "Remarks by the President")
        self.assertEqual(parsed["date_issued"], "2010-01-27")
        self.assertEqual(parsed["president"], "Barack H. Obama")
        self.assertEqual(parsed["mods_subjects"], "Government/Executive Branch/Presidential Documents")

    def test_html_text_extraction_and_bounded_boolean_component_excerpts(self):
        html = """<html><head>hidden head phrase</head><body>
        A DADT repeal item documents sexual orientation in the military.
        <script>fake guantanamo text</script><style>hidden styling</style>
        Iraq withdrawal details include combat brigades and an August schedule.
        </body></html>"""
        visible = self.builder.extract_html_text(html)
        self.assertNotIn("hidden head phrase", visible)
        self.assertNotIn("fake guantanamo text", visible)
        excerpts = self.builder.extract_matching_excerpts(visible)
        self.assertIn("repeal", excerpts.casefold())
        self.assertIn("sexual orientation", excerpts.casefold())
        self.assertIn("military", excerpts.casefold())
        self.assertIn("iraq", excerpts.casefold())
        self.assertIn("withdrawal", excerpts.casefold())
        self.assertLessEqual(len(excerpts), len(visible))

    def test_issue_register_and_status_event_csv_contracts_are_exact(self):
        register_fields = [
            "issue_id","issue_slug","issue_name","split","is_negative_control",
            "commitment_quarter","commitment_date","commitment_event_id",
            "resolution_quarter","resolution_date","resolution_event_id","expected_terminal_status",
        ]
        event_fields = [
            "event_id","issue_id","status_transition","quarter","date","date_precision",
            "event_description","category","sub_category","source_url","source_type","included_reason",
            "decision_type","decision_actor","impact_scope","source_archive_url","gate_status","gate_notes",
        ]
        with (ROOT / "data" / "v3_issue_register.csv").open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(reader.fieldnames, register_fields)
            issues = list(reader)
        self.assertEqual({row["issue_id"] for row in issues}, {f"ISS-0{i}" for i in range(1, 7)})
        expected = {
            "ISS-01": ("calibration", "false", "2009-Q1", "open"),
            "ISS-02": ("calibration", "true", "2010-Q1", "closed"),
            "ISS-03": ("cold_test", "false", "2011-Q1", "open"),
            "ISS-04": ("cold_test", "false", "2009-Q1", "closed"),
            "ISS-05": ("cold_test", "true", "2009-Q1", "closed"),
            "ISS-06": ("cold_test", "true", "2009-Q1", "closed"),
        }
        for row in issues:
            split, negative, quarter, terminal = expected[row["issue_id"]]
            self.assertEqual((row["split"], row["is_negative_control"],
                              row["commitment_quarter"], row["expected_terminal_status"]),
                             (split, negative, quarter, terminal))

        with (ROOT / "data" / "v3_issue_status_events.csv").open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            self.assertEqual(reader.fieldnames, event_fields)
            events = list(reader)
        self.assertEqual([row["event_id"] for row in events],
                         [f"V3-EVT-{i:03d}" for i in range(1, 11)])
        self.assertEqual({row["issue_id"] for row in events}, {f"ISS-0{i}" for i in range(1, 7)})
        self.assertTrue(all(row["source_url"] and row["source_archive_url"] for row in events))

    def test_issue_event_dates_and_register_links_match_the_preregistered_lifecycle(self):
        with (ROOT / "data" / "v3_issue_register.csv").open(encoding="utf-8", newline="") as stream:
            issues = {row["issue_id"]: row for row in csv.DictReader(stream)}
        with (ROOT / "data" / "v3_issue_status_events.csv").open(encoding="utf-8", newline="") as stream:
            events = {row["event_id"]: row for row in csv.DictReader(stream)}

        expected = {
            "ISS-01": ("2009-01-22", "V3-EVT-001", "", "", "open"),
            "ISS-02": ("2010-01-27", "V3-EVT-002", "2010-12-22", "V3-EVT-003", "closed"),
            "ISS-03": ("2011-03-21", "V3-EVT-004", "", "", "open"),
            "ISS-04": ("2009-01-21", "V3-EVT-005", "2015-06-02", "V3-EVT-006", "closed"),
            "ISS-05": ("2009-02-24", "V3-EVT-007", "2010-03-23", "V3-EVT-008", "closed"),
            "ISS-06": ("2009-02-27", "V3-EVT-009", "2011-12-14", "V3-EVT-010", "closed"),
        }
        for issue_id, values in expected.items():
            commitment_date, commitment_id, resolution_date, resolution_id, terminal = values
            issue = issues[issue_id]
            self.assertEqual(issue["commitment_date"], commitment_date)
            self.assertEqual(issue["commitment_event_id"], commitment_id)
            self.assertEqual(issue["resolution_date"], resolution_date)
            self.assertEqual(issue["resolution_event_id"], resolution_id)
            self.assertEqual(issue["expected_terminal_status"], terminal)
            commitment = events[commitment_id]
            self.assertEqual((commitment["issue_id"], commitment["status_transition"],
                              commitment["date"], commitment["quarter"]),
                             (issue_id, "open", commitment_date, issue["commitment_quarter"]))
            if resolution_id:
                resolution = events[resolution_id]
                self.assertEqual((resolution["issue_id"], resolution["status_transition"],
                                  resolution["date"], resolution["quarter"]),
                                 (issue_id, "closed", resolution_date, issue["resolution_quarter"]))
            else:
                self.assertEqual(issue["resolution_quarter"], "")



@unittest.skipUnless(
    os.environ.get("RUN_V3_CORPUS_TESTS") == "1",
    "v3 corpus acceptance tests activate when PR #19 delivers data/v3_dcpd_corpus_2009_2017.csv",
)
class V3CorpusAcceptanceTests(unittest.TestCase):
    def test_v3_corpus_covers_exactly_33_obama_quarters_and_enforces_admission_rules(self):
        corpus_path = ROOT / "data" / "v3_dcpd_corpus_2009_2017.csv"
        self.assertTrue(corpus_path.exists(), "Missing v3 DCPD corpus CSV")
        with corpus_path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertGreater(len(rows), 0)

        expected_quarters = {
            f"{year}-Q{q}"
            for year in range(2009, 2017)
            for q in range(1, 5)
        } | {"2017-Q1"}
        seen_quarters = set()
        for row in rows:
            self.assertRegex(row["package_id"], r"^DCPD-\d{9}$")
            self.assertEqual(row["president"], "Barack H. Obama")
            self.assertGreaterEqual(row["date_issued"], "2009-01-20")
            self.assertLessEqual(row["date_issued"], "2017-01-19")
            self.assertFalse(
                re.match(r"^Continuation of the National Emergency", row.get("title", ""), re.I),
                f"Pro-forma notice leaked into corpus: {row.get('package_id')}",
            )
            seen_quarters.add(row["quarter"])
        self.assertEqual(seen_quarters, expected_quarters)


@unittest.skipUnless(
    os.environ.get("RUN_V3_DETECTOR_TESTS") == "1",
    "v3 detector acceptance tests activate when PR #21 delivers scripts/detect_abandonment.py",
)
class V3DetectorAcceptanceTests(unittest.TestCase):
    def _load_detector(self):
        detector_path = ROOT / "scripts" / "detect_abandonment.py"
        self.assertTrue(detector_path.exists(), "Missing scripts/detect_abandonment.py")
        spec = importlib.util.spec_from_file_location("detect_abandonment", detector_path)
        self.assertIsNotNone(spec)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def test_closed_negative_controls_emit_zero_post_closure_onsets(self):
        signals_path = ROOT / "outputs" / "v3_abandonment_signals.csv"
        self.assertTrue(signals_path.exists(), "Missing v3 abandonment signals CSV")
        with signals_path.open(encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        closed_counts = {issue_id: 0 for issue_id in ("ISS-02", "ISS-05", "ISS-06")}
        for row in rows:
            issue_id = row["issue_id"]
            if issue_id in closed_counts and row["issue_status"] == "closed":
                closed_counts[issue_id] += 1
                self.assertEqual(row["abandonment_onset"], "0")
            if row.get("in_baseline_window") == "1":
                self.assertEqual(row["abandonment_onset"], "0")
        for issue_id, count in closed_counts.items():
            self.assertGreater(count, 0, f"Negative control {issue_id} never closed")

    def test_empirical_no_lookahead_future_perturbation_invariance(self):
        detector = self._load_detector()
        baseline_rows = detector.evaluate_all()
        cutoff = "2012-Q4"
        expected_prefix = [
            row for row in baseline_rows if row["quarter"] <= cutoff
        ]
        self.assertGreater(len(expected_prefix), 0)

        mutated_rows = detector.evaluate_all(max_quarter=cutoff)
        self.assertEqual(
            [row for row in mutated_rows if row["quarter"] <= cutoff],
            expected_prefix,
        )


    def _write_synthetic_inputs(self, root, shares_by_quarter, close_quarter=None):
        detector = self._load_detector()
        corpus_path = root / "synthetic_corpus.csv"
        register_path = root / "synthetic_register.csv"
        events_path = root / "synthetic_events.csv"
        corpus_fields = [
            "package_id", "date_issued", "quarter", "president", "title",
            "mods_subjects", "matched_text_excerpts", "source_url",
        ]
        with corpus_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=corpus_fields, lineterminator="\n")
            writer.writeheader()
            sequence = 0
            for quarter in detector.QUARTERS:
                year, q_number = int(quarter[:4]), int(quarter[-1])
                month = (q_number - 1) * 3 + 2
                for index in range(10):
                    sequence += 1
                    writer.writerow({
                        "package_id": f"DCPD-{200900000 + sequence:09d}",
                        "date_issued": f"{year}-{month:02d}-15",
                        "quarter": quarter,
                        "president": "Barack H. Obama",
                        "title": "Guantanamo policy statement" if index < shares_by_quarter.get(quarter, 0) else "Routine presidential statement",
                        "mods_subjects": "",
                        "matched_text_excerpts": "",
                        "source_url": "https://example.test/document",
                    })

        register_fields = [
            "issue_id", "issue_slug", "issue_name", "split", "is_negative_control",
            "commitment_quarter", "commitment_date", "commitment_event_id",
            "resolution_quarter", "resolution_date", "resolution_event_id", "expected_terminal_status",
        ]
        with register_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=register_fields, lineterminator="\n")
            writer.writeheader()
            writer.writerow({
                "issue_id": "ISS-01",
                "issue_slug": "guantanamo_closure",
                "issue_name": "Synthetic Guantanamo issue",
                "split": "calibration",
                "is_negative_control": "false",
                "commitment_quarter": "2009-Q1",
                "commitment_date": "2009-01-22",
                "commitment_event_id": "SYN-OPEN",
                "resolution_quarter": close_quarter or "",
                "resolution_date": "2009-04-15" if close_quarter else "",
                "resolution_event_id": "SYN-CLOSE" if close_quarter else "",
                "expected_terminal_status": "closed" if close_quarter else "open",
            })

        event_fields = [
            "event_id", "issue_id", "status_transition", "quarter", "date", "date_precision",
            "event_description", "category", "sub_category", "source_url", "source_type",
            "included_reason", "decision_type", "decision_actor", "impact_scope",
            "source_archive_url", "gate_status", "gate_notes",
        ]
        synthetic_events = [{
            "event_id": "SYN-OPEN", "issue_id": "ISS-01", "status_transition": "open",
            "quarter": "2009-Q1", "date": "2009-01-22", "date_precision": "day",
            "event_description": "Synthetic open commitment", "category": "Security",
            "sub_category": "Executive_Order", "source_url": "https://example.test/open",
            "source_type": "primary", "included_reason": "Synthetic commitment evidence",
            "decision_type": "exerted", "decision_actor": "Obama", "impact_scope": "national",
            "source_archive_url": "https://example.test/archive-open", "gate_status": "passed",
            "gate_notes": "",
        }]
        if close_quarter:
            synthetic_events.append({
                "event_id": "SYN-CLOSE", "issue_id": "ISS-01", "status_transition": "closed",
                "quarter": close_quarter, "date": "2009-04-15", "date_precision": "day",
                "event_description": "Synthetic early resolution", "category": "Security",
                "sub_category": "Legislation", "source_url": "https://example.test/close",
                "source_type": "primary", "included_reason": "Synthetic closure evidence",
                "decision_type": "exerted", "decision_actor": "Obama", "impact_scope": "national",
                "source_archive_url": "https://example.test/archive-close", "gate_status": "passed",
                "gate_notes": "",
            })
        with events_path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=event_fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(synthetic_events)
        return corpus_path, register_path, events_path

    def test_early_closure_before_baseline_completion_keeps_baseline_unformed(self):
        detector = self._load_detector()
        with tempfile.TemporaryDirectory() as directory:
            paths = self._write_synthetic_inputs(
                Path(directory), {"2009-Q1": 1}, close_quarter="2009-Q2"
            )
            rows = detector.evaluate_all(
                corpus_path=paths[0], register_path=paths[1], events_path=paths[2]
            )
        self.assertEqual(len(rows), 33)
        self.assertTrue(all(row["baseline_share_s0"] == "" for row in rows))
        self.assertTrue(all(row["abandonment_onset"] == "0" for row in rows))
        self.assertTrue(any(row["issue_status"] == "closed" for row in rows))

    def test_onset_only_suppression_and_rebound_rearms_a_new_episode(self):
        detector = self._load_detector()
        shares = {
            "2009-Q1": 1, "2009-Q2": 1, "2009-Q3": 1,
            "2010-Q3": 6,
        }
        with tempfile.TemporaryDirectory() as directory:
            paths = self._write_synthetic_inputs(Path(directory), shares)
            rows = detector.evaluate_all(
                corpus_path=paths[0], register_path=paths[1], events_path=paths[2]
            )
        by_quarter = {row["quarter"]: row for row in rows}
        self.assertEqual(by_quarter["2010-Q1"]["signal_state"], "abandonment_onset")
        self.assertEqual(by_quarter["2010-Q2"]["signal_state"], "sustained_low")
        self.assertEqual(by_quarter["2010-Q3"]["signal_state"], "rebound")
        self.assertEqual(by_quarter["2011-Q1"]["signal_state"], "abandonment_onset")
        self.assertEqual(by_quarter["2010-Q1"]["episode_id"], "1")
        self.assertEqual(by_quarter["2011-Q1"]["episode_id"], "2")

    def test_manifest_hashes_all_v3_artifacts_and_regeneration_is_bitwise_deterministic(self):
        detector = self._load_detector()
        manifest_path = ROOT / "outputs" / "v3_corpus_manifest.json"
        self.assertTrue(manifest_path.exists(), "Missing v3 corpus manifest")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        expected_paths = {
            path.relative_to(ROOT).as_posix()
            for path in list((ROOT / "data").glob("v3_*"))
            + [
                path for path in (ROOT / "outputs").glob("v3_*")
                if path.name != "v3_corpus_manifest.json"
            ]
        }
        self.assertEqual(set(manifest["sha256"]), expected_paths)
        for relative_path, expected_sha in manifest["sha256"].items():
            actual_sha = hashlib.sha256((ROOT / relative_path).read_bytes()).hexdigest()
            self.assertEqual(actual_sha, expected_sha, relative_path)

        generated_names = (
            "v3_abandonment_signals.csv",
            "v3_attention_matrix.csv",
            "v3_lifecycle_matrix.csv",
            "v3_corpus_manifest.json",
            "v3_abandonment_report.md",
        )
        with tempfile.TemporaryDirectory() as directory:
            regenerated = Path(directory) / "outputs"
            detector.generate_outputs(output_dir=regenerated)
            for name in generated_names:
                self.assertEqual(
                    (regenerated / name).read_bytes(),
                    (ROOT / "outputs" / name).read_bytes(),
                    f"Non-deterministic regeneration: {name}",
                )

    def test_no_lookahead_is_invariant_at_all_preregistered_cutoffs(self):
        detector = self._load_detector()
        full_rows = detector.evaluate_all()
        for cutoff in ("2009-Q3", "2010-Q4", "2012-Q4", "2015-Q2"):
            expected = [row for row in full_rows if row["quarter"] <= cutoff]
            truncated = detector.evaluate_all(max_quarter=cutoff)
            self.assertEqual(truncated, expected, f"Lookahead detected at {cutoff}")
            self.assertTrue(all(row["quarter"] <= cutoff for row in truncated))

    def test_exact_198_rows_valid_states_and_negative_control_post_closure_safety(self):
        allowed_states = {
            "not_applicable", "baseline_forming", "below_salience_floor",
            "active_monitoring", "abandonment_onset", "sustained_low", "rebound", "closed",
        }
        signals_path = ROOT / "outputs" / "v3_abandonment_signals.csv"
        with signals_path.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 198)
        for issue_id in ("ISS-01", "ISS-02", "ISS-03", "ISS-04", "ISS-05", "ISS-06"):
            self.assertEqual(sum(row["issue_id"] == issue_id for row in rows), 33)
        self.assertTrue(all(row["signal_state"] in allowed_states for row in rows))
        for issue_id in ("ISS-02", "ISS-05", "ISS-06"):
            closed_rows = [
                row for row in rows
                if row["issue_id"] == issue_id and row["issue_status"] == "closed"
            ]
            self.assertTrue(closed_rows, f"{issue_id} has no verified closed period")
            self.assertTrue(all(row["abandonment_onset"] == "0" for row in closed_rows))


if __name__ == "__main__":
    unittest.main()
