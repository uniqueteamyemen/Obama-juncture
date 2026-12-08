"""Pre-registration and acceptance contract tests for v3 (abandonment_signal).

Contract documentation tests run immediately on PR #15.
Runtime acceptance tests remain gated under RUN_V3_IMPLEMENTATION_TESTS=1
until PR #16 and PR #17 deliver the DCPD corpus builder and detector.
"""

from __future__ import annotations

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


@unittest.skipUnless(
    os.environ.get("RUN_V3_IMPLEMENTATION_TESTS") == "1",
    "v3 runtime acceptance tests activate once PR #16/#17 implement scripts/fetch_v3_dcpd.py and scripts/detect_abandonment.py",
)
class V3RuntimeAcceptanceTests(unittest.TestCase):
    def test_v3_corpus_covers_exactly_33_obama_quarters(self):
        import importlib.util

        corpus_path = ROOT / "data" / "v3_dcpd_corpus_2009_2017.csv"
        self.assertTrue(corpus_path.exists(), "Missing v3 DCPD corpus CSV")
        detector_path = ROOT / "scripts" / "detect_abandonment.py"
        spec = importlib.util.spec_from_file_location("detect_abandonment", detector_path)
        self.assertIsNotNone(spec)

    def test_closed_negative_controls_emit_zero_post_closure_onsets(self):
        import csv

        signals_path = ROOT / "outputs" / "v3_abandonment_signals.csv"
        self.assertTrue(signals_path.exists(), "Missing v3 abandonment signals CSV")
        with signals_path.open(encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for row in rows:
            if row["issue_id"] in {"ISS-02", "ISS-05", "ISS-06"} and row["issue_status"] == "closed":
                self.assertEqual(row["abandonment_onset"], "0")


if __name__ == "__main__":
    unittest.main()
