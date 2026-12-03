import importlib.util, unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location("juncture",Path(__file__).parents[1]/"scripts"/"detect_juncture.py")
j=importlib.util.module_from_spec(spec); spec.loader.exec_module(j)
class JunctureTests(unittest.TestCase):
 def test_148_quarters_and_zero_preservation(self):
  rows=j.build_state_series([])
  self.assertEqual(len(rows),148); self.assertEqual(rows[0]["quarter"],"1990-Q1"); self.assertEqual(rows[-1]["quarter"],"2026-Q4")
  self.assertTrue(all(r["event_count"]==0 and r["observation_status"]=="observed_zero" for r in rows))
 def test_year_precision_event_is_not_assigned_to_a_quarter(self):
  event={"date":"1995","date_precision":"year","decision_type":"formative","decision_actor":"Obama","impact_scope":"personal","category":"Personal"}
  rows=j.build_state_series([event])
  self.assertEqual(sum(r["event_count"] for r in rows),0)
 def test_past_only_calibration_minimum(self):
  self.assertIsNone(j.robust_score(9,[1,2,3,4,5,6,7]))
  self.assertIsNotNone(j.robust_score(9,[1,2,3,4,5,6,7,8]))
 def test_determinism_and_output_length(self):
  rows=j.build_state_series([]); self.assertEqual(j.detect(rows),j.detect(rows)); self.assertEqual(len(j.detect(rows)),148)
 def test_future_change_does_not_rewrite_past_signals(self):
  rows=j.build_state_series([]); before=j.detect(rows); changed=[dict(r) for r in rows]; changed[-1]["event_density"]=99
  after=j.detect(changed); self.assertEqual(before[:-1],after[:-1])
 def test_cold_test_window_excludes_anchor_quarter(self):
  rows=[{"quarter":f"2000-Q{i+1}"} for i in range(10)]
  signals=[{"quarter":r["quarter"],"classification":"normal"} for r in rows]
  signals[-1]["classification"]="structural_break"
  anchors=[{"anchor_id":"a","anchor_type":"cold_test","quarter":"2002-Q2"}]
  metrics=j.cold_test_metrics(rows,signals,anchors)
  self.assertEqual(metrics["detected"],0)
 def test_reverse_mining_does_not_use_future_quarters(self):
  rows=j.build_state_series([]); anchors=[{"anchor_id":"a","anchor_type":"cold_test","quarter":"1992-Q1"}]
  self.assertEqual(j.reverse_mine(rows,anchors),[])
if __name__=="__main__": unittest.main()
