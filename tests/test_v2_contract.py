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

EXPECTED_FEATURES = (
    "event_density",
    "formative_share",
    "exerted_share",
    "bidirectional_share",
    "impact_scope_mean",
    "actor_diversity",
    "category_diversity",
)


class V2SpecificationDocumentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = SPEC_PATH.read_text(encoding="utf-8")

    def test_main_engine_and_federal_register_benchmark_are_separate(self):
        for required in (
            "1990-Q1 through 2026-Q4",
            "exactly these seven features",
            "all_presidential_document_count",
            "presidential_document_count",
            "presidential_benchmark",
            "obama_comparison_series",
            "source_period",
            "2009-Q1 through 2017-Q1",
            "not_applicable",
            "Bill Clinton",
            "George W. Bush",
            "Donald Trump",
            "Joe Biden",
            "MUST NOT be used as the historical comparison baseline",
            "Adding, removing, or changing Trump/Biden records MUST NOT change",
            "detect()",
            "train_precursor_rule()",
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
            "single-entity series",
            "actual observed movement",
            "Page-Hinkley",
            "L1-slope",
        ):
            with self.subTest(required=required):
                self.assertIn(required, self.spec)

    def test_transient_classification_uses_one_or_more_hits(self):
        self.assertIn("detector_hits >= 1", self.spec)
        self.assertIn("detector_hits == 1", self.spec)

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
        self.assertIn("T-4) through (T-1", self.spec)
        self.assertIn("construction", self.spec.lower())
        self.assertIn("non-political institution", self.spec.lower())
        self.assertIn("MUST NOT be selected or reclassified after seeing the test result", self.spec)

    def test_runtime_acceptance_tests_have_an_explicit_activation_gate(self):
        self.assertIn("RUN_V2_IMPLEMENTATION_TESTS=1", self.spec)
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
    def quarter_row(rows, quarter):
        return next(row for row in rows if row["quarter"] == quarter)

    @staticmethod
    def synthetic_timeline():
        events = []
        decision_types = ("formative", "exerted", "bidirectional")
        actors = ("Obama", "Congress", "Courts")
        scopes = ("personal", "institutional", "national")
        categories = ("Political", "Legal", "Economic")
        for index in range(40):
            year = 1990 + index // 4
            quarter = index % 4 + 1
            month = (quarter - 1) * 3 + 1
            events.append({
                "date": f"{year}-{month:02d}-15",
                "date_precision": "day",
                "decision_type": decision_types[index % len(decision_types)],
                "decision_actor": actors[index % len(actors)],
                "impact_scope": scopes[index % len(scopes)],
                "category": categories[index % len(categories)],
            })
        return events

    def test_features_are_exactly_the_seven_obama_event_features(self):
        self.assertEqual(tuple(self.engine.FEATURES), EXPECTED_FEATURES)
        rows = self.engine.build_state_series(self.synthetic_timeline())
        self.assertEqual(len(rows), 148)
        self.assertEqual(rows[0]["quarter"], "1990-Q1")
        self.assertEqual(rows[-1]["quarter"], "2026-Q4")

    def test_federal_register_series_cannot_change_detection_or_training(self):
        rows = self.engine.build_state_series(self.synthetic_timeline())
        injected_rows = []
        for index, row in enumerate(rows):
            changed = dict(row)
            changed.update({
                "all_presidential_document_count": float(index * 17),
                "all_presidential_document_count_lag1": float(index * 17),
                "all_presidential_document_count_log1p_lag1": math.log1p(index * 17),
                "presidential_document_count": float(index * 3),
                "presidential_document_count_lag1": float(index * 3),
                "presidential_document_count_log1p_lag1": math.log1p(index * 3),
            })
            injected_rows.append(changed)

        anchors = [
            {"anchor_id": "TR-01", "anchor_type": "train_precutoff", "quarter": "2000-Q1"},
            {"anchor_id": "TR-02", "anchor_type": "train_precutoff", "quarter": "2005-Q1"},
        ]

        self.assertEqual(self.engine.detect(rows), self.engine.detect(injected_rows))
        self.assertEqual(
            self.engine.train_precursor_rule(rows, anchors),
            self.engine.train_precursor_rule(injected_rows, anchors),
        )

    def test_presidential_benchmark_is_tenure_limited_and_has_no_lookahead(self):
        pre_future_records = [
            {"document_id": "CL-001", "president": "Bill Clinton", "publication_date": "1996-03-12"},
            {"document_id": "BW-001", "president": "George W. Bush", "publication_date": "2004-03-12"},
            {"document_id": "BW-END", "president": "George W. Bush", "publication_date": "2009-01-19"},
            {"document_id": "OB-BEFORE", "president": "Barack Obama", "publication_date": "2009-01-19"},
            {"document_id": "OB-START", "president": "Barack Obama", "publication_date": "2009-01-21"},
            {"document_id": "OB-2016Q4", "president": "Barack Obama", "publication_date": "2016-10-03"},
            {"document_id": "OB-END", "president": "Barack Obama", "publication_date": "2017-01-19"},
            {"document_id": "OB-AFTER", "president": "Barack Obama", "publication_date": "2017-01-20"},
            {"document_id": "OB-START", "president": "Barack Obama", "publication_date": "2009-01-21"},
        ]
        future_records = pre_future_records + [
            {"document_id": "TR-START", "president": "Donald Trump", "publication_date": "2017-01-23"},
            {"document_id": "TR-2017Q2", "president": "Donald Trump", "publication_date": "2017-04-05"},
            {"document_id": "BI-2021", "president": "Joe Biden", "publication_date": "2021-02-03"},
        ]
        benchmark_without_future = self.engine.build_presidential_benchmark(pre_future_records)
        benchmark_with_future = self.engine.build_presidential_benchmark(future_records)
        for collection in ("obama_series", "obama_comparison_series", "pre_2009_baseline"):
            self.assertEqual(benchmark_without_future[collection],benchmark_with_future[collection])
        obama={row["period"]:row for row in benchmark_with_future["obama_series"]}
        self.assertEqual(obama["2009-Q1"]["presidential_document_count"],1)
        self.assertEqual(obama["2017-Q1"]["presidential_document_count"],1)
        for outside_period in ("1990-Q1","2008-Q4","2017-Q2","2026-Q3"):
            self.assertIsNone(obama[outside_period]["presidential_document_count"])
            self.assertEqual(obama[outside_period]["status"],"not_applicable")
        comparison={row["period"]:row for row in benchmark_with_future["obama_comparison_series"]}
        self.assertEqual(comparison["2009-Q2"]["source_period"],"2009-Q1")
        self.assertEqual(comparison["2009-Q2"]["presidential_document_count"],1)
        self.assertEqual(comparison["2017-Q1"]["source_period"],"2016-Q4")
        self.assertEqual(comparison["2017-Q1"]["presidential_document_count"],1)
        baseline=benchmark_with_future["pre_2009_baseline"]
        self.assertEqual({row["president"] for row in baseline},{"Bill Clinton","George W. Bush"})
        baseline_ids={row["document_id"] for row in baseline}
        self.assertIn("BW-END",baseline_ids)
        self.assertNotIn("OB-BEFORE",baseline_ids)
        self.assertNotIn("OB-AFTER",baseline_ids)
        self.assertTrue(all(row["publication_date"]<"2009-01-20" for row in baseline))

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
            self.engine.build_state_series(one_event), "2000-Q1"
        )
        self.assertAlmostEqual(one_row["category_diversity"], 0.0)
        self.assertAlmostEqual(one_row["actor_diversity"], 0.0)

        two_events = [
            dict(one_event[0], category="Political", decision_actor="Obama"),
            dict(one_event[0], category="Legal", decision_actor="Voters"),
        ]
        two_row = self.quarter_row(
            self.engine.build_state_series(two_events), "2000-Q1"
        )
        self.assertAlmostEqual(two_row["category_diversity"], math.log(2), places=6)
        self.assertAlmostEqual(two_row["actor_diversity"], math.log(2), places=6)

    def test_signed_robust_score_preserves_both_directions_for_one_entity(self):
        history = [10, 11, 9, 12, 8, 11, 10, 9, 12, 8]
        above = self.engine.signed_robust_score(
            20, history, "single_entity_activity"
        )
        below = self.engine.signed_robust_score(
            2, history, "single_entity_activity"
        )
        self.assertGreater(above, 0)
        self.assertLess(below, 0)

    def test_two_sided_cusum_detects_upshift_and_persistent_downshift_for_one_entity(self):
        def run_single_entity(values):
            history = []
            signed_scores = []
            for value in values:
                score = self.engine.signed_robust_score(
                    value, history, "single_entity_activity"
                )
                if score is not None:
                    signed_scores.append(score)
                history.append(value)
            return self.engine.two_sided_cusum(
                signed_scores, k=0.5, h=5.0
            )

        down = run_single_entity([120] * 12 + [80, 40, 5, 5, 5])
        up = run_single_entity([5] * 12 + [40, 80, 120, 120, 120])

        self.assertTrue(any(row["negative_hit"] for row in down))
        self.assertTrue(any(row["C_minus"] > 0 for row in down))
        self.assertTrue(any(row["positive_hit"] for row in up))
        self.assertTrue(any(row["C_plus"] > 0 for row in up))

    def test_quiet_zero_event_quarters_do_not_emit_anomaly_alerts(self):
        rows = self.engine.build_state_series([])
        signals = self.engine.detect(rows)

        self.assertTrue(signals)
        self.assertTrue(all(int(row["signal_active"]) == 0 for row in signals))
        self.assertTrue(all(row["classification"] == "normal" for row in signals))
        self.assertTrue(all(int(row["detector_hits"]) == 0 for row in signals))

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


if __name__ == "__main__":
    unittest.main()
