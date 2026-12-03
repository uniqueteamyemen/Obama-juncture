import importlib.util, unittest
from pathlib import Path
ROOT=Path(__file__).parents[1]
spec=importlib.util.spec_from_file_location("juncture",ROOT/"scripts"/"detect_juncture.py")
j=importlib.util.module_from_spec(spec);spec.loader.exec_module(j)

class JunctureTests(unittest.TestCase):
 def test_148_quarters_and_zero_preservation(self):
  rows=j.build_state_series([])
  self.assertEqual(len(rows),148)
  self.assertEqual(rows[0]["quarter"],"1990-Q1")
  self.assertEqual(rows[-1]["quarter"],"2026-Q4")
  self.assertTrue(all(r["event_count"]==0 and r["observation_status"]=="observed_zero" for r in rows))
 def test_year_and_quarter_precision(self):
  events=[
   {"date":"1995","date_precision":"year","decision_type":"formative","decision_actor":"Obama","impact_scope":"personal","category":"Personal"},
   {"date":"1995-Q3","date_precision":"quarter","decision_type":"formative","decision_actor":"Obama","impact_scope":"personal","category":"Personal"}]
  rows=j.build_state_series(events)
  self.assertEqual(sum(r["event_count"] for r in rows),1)
  self.assertEqual(next(r for r in rows if r["quarter"]=="1995-Q3")["event_count"],1)
 def test_sparse_scale_has_resolution_floor_and_no_eight_cap(self):
  score=j.robust_score(1/13,[0.0]*20,"event_density")
  self.assertIsNotNone(score)
  self.assertGreater(score,0)
  self.assertLess(score,2.0)
  self.assertAlmostEqual(j.robust_scale([0.0]*20,"event_density"),1/13/1.4826)
 def test_quantitative_series_is_complete_and_admitted(self):
  quant=j.read_csv(ROOT/"data"/"quantitative_observations.csv")
  periods=sorted({r["period"] for r in quant})
  self.assertEqual(len(quant),131*len(j.QUANT_VARS))
  self.assertEqual(periods[0],"1994-Q1")
  self.assertEqual(periods[-1],"2026-Q3")
  self.assertEqual(len(periods),131)
  self.assertTrue(all(r["used_in_detector"]=="true" for r in quant))
  for period in periods:
   self.assertEqual({r["variable"] for r in quant if r["period"]==period},set(j.QUANT_VARS))
 def test_quantitative_features_are_lagged_exactly_one_quarter(self):
  q=[]
  for period,total in [("2000-Q1",11),("2000-Q2",22)]:
   q.append({"period":period,"variable":"presidential_document_count","value":str(total),
    "used_in_detector":"true","temporal_admissibility":"published_by_period_end; detector_uses_one_quarter_lag"})
  rows=j.build_state_series([],q)
  q2=next(r for r in rows if r["quarter"]=="2000-Q2")
  q3=next(r for r in rows if r["quarter"]=="2000-Q3")
  self.assertEqual(q2["quantitative_source_period"],"2000-Q1")
  self.assertEqual(q2["dependent_variable"],11)
  self.assertEqual(q3["quantitative_source_period"],"2000-Q2")
  self.assertEqual(q3["dependent_variable"],22)
 def test_training_windows_have_real_nonzero_events(self):
  timeline=j.read_csv(ROOT/"data"/"timeline.csv")
  anchors=j.read_csv(ROOT/"data"/"anchors.csv")
  rows=j.build_state_series(timeline,[])
  train,pos,neg,cutoff=j.training_examples(rows,anchors)
  self.assertEqual(len(train),3)
  self.assertGreater(sum(int(rows[i]["event_count"]) for i in pos),0)
  self.assertGreater(sum(int(rows[i]["event_count"]) for i in pos if rows[i]["quarter"].startswith("2006-")),0)
 def test_reverse_mine_trains_only_on_training_anchors(self):
  timeline=j.read_csv(ROOT/"data"/"timeline.csv")
  anchors=j.read_csv(ROOT/"data"/"anchors.csv")
  rows=j.build_state_series(timeline,[])
  model=j.train_precursor_rule(rows,anchors)
  self.assertEqual(model["status"],"trained")
  self.assertEqual(set(model["training_anchors"]),{a["anchor_id"] for a in anchors if a["anchor_type"]=="train_precutoff"})
  self.assertTrue(model["weights"])
  out=j.reverse_mine(rows,anchors,model)
  cold=[x for x in out if x["anchor_type"]=="cold_test"]
  self.assertTrue(cold)
  self.assertTrue(all(x["training_rule_status"]=="trained" for x in cold))
  train_rows=[x for x in out if x["anchor_type"]=="train_precutoff"]
  self.assertGreater(max(float(x["learned_rule_score"]) for x in train_rows),0.0)
 def test_zero_signal_resets_detectors_and_is_not_a_cold_test_hit(self):
  rows=j.build_state_series([])
  for r in rows:
   r["event_count"]=0
   for f in j.EVENT_FEATURES: r[f]=0.0
   for v in j.QUANT_VARS:
    r[v+"_lag1"]=""
    r[j.QUANT_FEATURE_MAP[v]]=""
  # One active event well before the cold window; then an empty, unchanged quarter.
  rows[4]["event_count"]=1
  rows[4]["event_density"]=1.0
  rows[4]["formative_share"]=1.0
  model={"status":"trained","weights":{"event_density":1.0},
   "centers":{"event_density":{"negative_median":0.0,"scale":0.1,"direction":1}},
   "threshold":0.5,"cutoff_quarter":"1991-Q1"}
  signals=j.detect(rows,model)
  zero=signals[8]
  self.assertEqual(zero["event_count"],0)
  self.assertEqual(zero["signal_active"],0)
  self.assertEqual(zero["classification"],"normal")
  self.assertEqual(zero["page_hinkley"],0)
  self.assertEqual(zero["cusum"],0)
  self.assertEqual(zero["learned_rule_hit"],0)
  self.assertTrue(all(s["classification"]=="normal" for s in signals
   if int(s["event_count"])==0 and int(s["signal_active"])==0))
  anchor=[{"anchor_id":"z","anchor_type":"cold_test","quarter":rows[10]["quarter"]}]
  metrics=j.cold_test_metrics(rows,signals,anchor,model)
  self.assertEqual(metrics["detected"],0)
 def test_no_lookahead_in_detector(self):
  rows=j.build_state_series([])
  before=j.detect(rows)
  changed=[dict(r) for r in rows]
  changed[-1]["event_density"]=99
  after=j.detect(changed)
  self.assertEqual(before[:-1],after[:-1])

if __name__=="__main__":unittest.main()
