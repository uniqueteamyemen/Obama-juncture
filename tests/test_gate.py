import importlib.util
import sys
import unittest
from pathlib import Path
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
            "included_reason": "National Archives electoral record documents the 2008 result.",
            "interpretation": "",
        }

    def primary_registry(self, url=None):
        url = url or self.event()["source_url"]
        return {
            gate.normalize_url(url): {
                "source_level": "1",
                "source_type": "primary",
            }
        }

    def test_offline_never_passes(self):
        row = self.event()
        result = gate.inspect_event(row, self.primary_registry(), True)
        self.assertEqual(result.status, "gate:flagged")
        self.assertEqual(result.access, "not_checked")

    def test_semantic_mismatch_flagged(self):
        row = self.event()
        with patch.object(
            gate, "fetch_source",
            return_value=("accessible", "Indian Health Care Improvement Act reauthorization statement.", "", row["source_url"]),
        ):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertNotEqual(result.status, "gate:passed")
        self.assertTrue(any("F7:source_text_overlap" in item for item in result.blockers))

    def test_supported_source_can_pass(self):
        row = self.event()
        body = "Voters elected Barack Obama as President in the 2008 general election. 2008 Electoral College results."
        with patch.object(gate, "fetch_source", return_value=("accessible", body, "", row["source_url"])):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(result.status, "gate:passed")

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
        with patch.object(
            gate, "fetch_source",
            return_value=("accessible", "A claim about the policy record. The policy record is documented.", "", row["source_url"]),
        ):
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
        with patch.object(
            gate, "fetch_source",
            return_value=("accessible", "Voters elected Barack Obama as President in the 2008 general election.", "", row["source_url"]),
        ):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertNotEqual(result.status, "gate:passed")
        self.assertTrue(any("source_type does not match" in item for item in result.issues))

    def test_secondary_registry_source_cannot_pass_as_primary_evidence(self):
        row = self.event()
        registry = {
            gate.normalize_url(row["source_url"]): {
                "source_level": "1",
                "source_type": "institutional_secondary",
            }
        }
        with patch.object(
            gate, "fetch_source",
            return_value=("accessible", "Voters elected Barack Obama as President in the 2008 general election.", "", row["source_url"]),
        ):
            result = gate.inspect_event(row, registry)
        self.assertEqual(result.status, "gate:flagged")
        self.assertTrue(any("F2:secondary_source" in item for item in result.blockers))

    def test_unrelated_redirect_host_blocks_pass(self):
        row = self.event()
        with patch.object(
            gate, "fetch_source",
            return_value=("accessible", "Voters elected Barack Obama as President in the 2008 general election.",
                          "", "https://unrelated-example.net/evidence"),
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
            return_value=("unreadable", "", "PDF extraction unavailable", row["source_url"]),
        ):
            result = gate.inspect_event(row, self.primary_registry())
        self.assertEqual(result.status, "gate:quarantined")


if __name__ == "__main__":
    unittest.main(verbosity=2)
