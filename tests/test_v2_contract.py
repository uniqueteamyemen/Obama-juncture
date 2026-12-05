"""Acceptance tests for the proposed v2 contracts.

Documentation tests run immediately. Runtime tests remain gated until the
separate v2 implementation PR provides the required behavior.
"""
import csv
import importlib.util
import math
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = ROOT / "docs" / "v2_spec.md"
ENGINE_PATH = ROOT / "scripts" / "detect_juncture.py"


class V2SpecificationDocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC_PATH.read_text(encoding="utf-8")

    def test_presidential_document_series_are_explicitly_separate(self):
        for required in (
            "all_presidential_document_count",
            "presidential_document_count",
            "1994-Q1",
            "2026-Q3",
            "2009-Q1",
            "2017-Q1",
            "immediately preceding completed quarter",
            "not_applicable",
        ):
            with self.subTest(required=required):
                self.assertIn(required, self.spec)

    def test_category_diversity_uses_shannon_entropy(self):
        self.assertIn("category_diversity = -Σ(p_c × ln(p_c))", self.spec)
        self.assertIn("A quarter containing one event has", self.spec)
        self.assertIn("ln(2)", self.spec)

    def test_signed_two_sided_detector_contract_is_documented(self):
        for required in (
            "signed_robust_score",
            "signed_composite",
            "C_plus(t)",
            "C_minus(t)",
            "approximately 120",
            "approximately 5",
            "actual observed movement",
            "Page-Hinkley",
            "L1-slope",
        ):
            with self.subTest(required=required):
                self.assertIn(required, self.spec)

    def test_transient_classification_uses_one_or_more_hits(self):
        self.assertIn("detector_hits >= 1", self.spec)
        self.assertNotIn("detector_hits == 1", self.spec)

    def test_divergence_pairs_schema_and_score_domain_are_documented(self):
        required_columns = (
            "pair_id,period,stated_statement,stated_date,stated_source_url,"
            "stated_archive_url,operational_action,operational_date,"
            "operational_source_url,operational_archive_url,divergence_score,falsifier"
        )
        self.assertIn(required_columns, self.spec)
        self.assertIn("{0, 1, 2}", self.spec)
        self.assertIn("lack of located evidence is not proof of non-execution", self.spec.lower())

    def test_cold_test_window_exclusions_are_documented(self):
        self.assertIn("T-4 through T-1", self.spec)
        self.assertIn("construction", self.spec.lower())
        self.assertIn("non-political institution", self.spec.lower())
        self.assertIn("MUST NOT be selected or reclassified after seeing the test result", self.spec)

    def test_runtime_acceptance_tests_have_an_explicit_activation_gate(self):
        self.assertIn('RUN_V2_IMPLEMENTATION_TESTS=1', self.spec)
        self.assertIn("RUN_V2_IMPLEMENTATION_TESTS", Path(__file__).read_text(encoding="utf-8"))


@unittest.skipUnless(
    os.environ.get("RUN_V2_IMPLEMENTATION_TESTS") == "1",
    "Enable in the v2 implementation PR with RUN_V2_IMPLEMENTATION_TESTS=1",
)
class V2RuntimeAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("juncture_v2", ENGINE_PATH)
        cls.engine = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.engine)

    @staticmethod
    def observation(period, variable, value):
        return {
            "period": period,
            "variable": variable,
            "value": str(value),
            "used_in_detector": "true",
            "temporal_admissibility": "published_by_period_end",
        }

    @staticmethod
    def quarter_row(rows, quarter):
        return next(row for row in rows if row["quarter"] == quarter)

    def test_all_presidents_and_obama_series_are_separate_and_lagged(self):
        observations = [
            self.observation("2008-Q4", "all_presidential_document_count", 120),
            self.observation("2009-Q1", "all_presidential_document_count", 130),
            self.observation("2009-Q1", "presidential_document_count", 48),
        ]
        rows = self.engine.build_state_series([], observations)

        before_obama_tenure = self.quarter_row(rows, "2009-Q1")
        first_lagged_obama_period = self.quarter_row(rows, "2009-Q2")

        self.assertEqual(
            self.engine.feature_value(
                before_obama_tenure, "all_presidential_document_count_lag1"
            ),
            120.0,
        )
        self.assertIsNone(
            self.engine.feature_value(
                before_obama_tenure, "presidential_document_count_lag1"
            )
        )
        self.assertEqual(
            self.engine.feature_value(
                first_lagged_obama_period, "all_presidential_document_count_lag1"
            ),
            130.0,
        )
        self.assertEqual(
            self.engine.feature_value(
                first_lagged_obama_period, "presidential_document_count_lag1"
            ),
            48.0,
        )

    def test_category_entropy_matches_shannon_entropy_and_actor_convention(self):
        one_event = [{
            "date": "2000-01-15",
            "date_precision": "day",
            "decision_type": "formative",
            "decision_actor": "Obama",
            "impact_scope": "personal",
            "category": "Political",
        }]
        one_row = self.quarter_row(
            self.engine.build_state_series(one_event, []), "2000-Q1"
        )
        self.assertAlmostEqual(one_row["category_diversity"], 0.0)
        self.assertAlmostEqual(one_row["actor_diversity"], 0.0)

        two_events = [
            dict(one_event[0], category="Political", decision_actor="Obama"),
            dict(one_event[0], category="Legal", decision_actor="Voters"),
        ]
        two_row = self.quarter_row(
            self.engine.build_state_series(two_events, []), "2000-Q1"
        )
        self.assertAlmostEqual(two_row["category_diversity"], math.log(2), places=6)
        self.assertAlmostEqual(two_row["actor_diversity"], math.log(2), places=6)

    def test_signed_robust_score_preserves_both_directions(self):
        history = [10, 11, 9, 12, 8, 11, 10, 9, 12, 8]
        above = self.engine.signed_robust_score(20, history, "all_presidential_document_count")
        below = self.engine.signed_robust_score(2, history, "all_presidential_document_count")
        self.assertGreater(above, 0)
        self.assertLess(below, 0)

    def test_two_sided_cusum_detects_upshift_and_persistent_downshift(self):
        def run(values):
            observations = [
                self.observation(
                    f"{2000 + i // 4:04d}-Q{(i % 4) + 1}",
                    "all_presidential_document_count",
                    value,
                )
                for i, value in enumerate(values)
            ]
            rows = self.engine.build_state_series([], observations)
            return self.engine.detect(rows)

        down = run([120] * 12 + [80, 40, 5, 5, 5])
        up = run([5] * 12 + [40, 80, 120, 120, 120])

        self.assertTrue(any(int(row["cusum_negative_hit"]) == 1 for row in down))
        self.assertTrue(any(float(row["signed_composite"]) < 0 for row in down))
        self.assertTrue(any(int(row["cusum_positive_hit"]) == 1 for row in up))
        self.assertTrue(any(float(row["signed_composite"]) > 0 for row in up))

    def test_quiet_zero_quarters_do_not_emit_anomaly_alerts(self):
        observations = []
        for i in range(20):
            period = f"{2000 + i // 4:04d}-Q{(i % 4) + 1}"
            observations.append(
                self.observation(period, "all_presidential_document_count", 0)
            )
        rows = self.engine.build_state_series([], observations)
        signals = self.engine.detect(rows)

        quiet = [row for row in signals if int(row["signal_active"]) == 0]
        self.assertTrue(quiet)
        self.assertTrue(all(row["classification"] == "normal" for row in quiet))
        self.assertTrue(all(int(row["detector_hits"]) == 0 for row in quiet))

    def test_any_detector_hit_prevents_normal_classification(self):
        self.assertEqual(
            self.engine.classify_signal(anomaly=False, detector_hits=1),
            "transient_anomaly",
        )
        self.assertEqual(
            self.engine.classify_signal(anomaly=False, detector_hits=2),
            "transient_anomaly",
        )
        self.assertEqual(
            self.engine.classify_signal(anomaly=True, detector_hits=2),
            "structural_break",
        )
        self.assertEqual(
            self.engine.classify_signal(anomaly=False, detector_hits=0),
            "normal",
        )

    def test_divergence_pairs_schema_and_scores_are_valid(self):
        path = ROOT / "data" / "divergence_pairs.csv"
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            expected = [
                "pair_id", "period", "stated_statement", "stated_date",
                "stated_source_url", "stated_archive_url", "operational_action",
                "operational_date", "operational_source_url", "operational_archive_url",
                "divergence_score", "falsifier",
            ]
            self.assertEqual(reader.fieldnames, expected)
            for row in reader:
                self.assertIn(int(row["divergence_score"]), {0, 1, 2})
                self.assertTrue(row["stated_source_url"].startswith("http"))
                self.assertTrue(row["stated_archive_url"].startswith("http"))
                self.assertTrue(row["operational_source_url"].startswith("http"))
                self.assertTrue(row["operational_archive_url"].startswith("http"))
                self.assertTrue(row["falsifier"].strip())

    def test_cold_test_timeline_exclusion_validator_rejects_ineligible_context(self):
        # The implementation PR must provide this validator and cover the policy
        # with synthetic inside-window and outside-window event fixtures.
        from scripts import detect_juncture  # noqa: F401
        self.skipTest(
            "Bind this acceptance test to the cold-window admission validator in the implementation PR"
        )


if __name__ == "__main__":
    unittest.main()
