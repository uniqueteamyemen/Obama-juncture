"""Pre-registration and acceptance contract tests for v3 (abandonment_signal).

Contract documentation tests run on every commit.
Runtime acceptance tests are staged strictly by delivery PR:
- RUN_V3_CORPUS_TESTS=1   (enabled in CI by PR #18 once DCPD corpus lands)
- RUN_V3_DETECTOR_TESTS=1 (enabled in CI by PR #19 once abandonment detector lands)
"""

from __future__ import annotations

import csv
import importlib.util
import os
import re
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


@unittest.skipUnless(
    os.environ.get("RUN_V3_CORPUS_TESTS") == "1",
    "v3 corpus acceptance tests activate when PR #18 delivers data/v3_dcpd_corpus_2009_2017.csv",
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
    "v3 detector acceptance tests activate when PR #19 delivers scripts/detect_abandonment.py",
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


if __name__ == "__main__":
    unittest.main()
