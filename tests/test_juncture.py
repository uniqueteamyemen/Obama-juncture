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
 def test_presidential_document_source_is_complete_and_attributed(self):
  fetch_spec=importlib.util.spec_from_file_location("fr_fetcher",ROOT/"scripts"/"fetch_quantitative.py")
  fetcher=importlib.util.module_from_spec(fetch_spec)
  fetch_spec.loader.exec_module(fetcher)
  api_records=[
   {"document_number":"TEST-STR","publication_date":"2010-02-01","president":"Barack Obama","html_url":"https://www.federalregister.gov/documents/test-str"},
   {"document_number":"TEST-OBJ","publication_date":"2010-02-02","president":{"identifier":"barack-obama","name":"Barack Obama"},"html_url":"https://www.federalregister.gov/documents/test-obj"}]
  parsed=fetcher.build_rows(api_records,extracted_at="2026-12-05T00:00:00+00:00")
  self.assertEqual({row["president"] for row in parsed},{"Barack Obama"})
  self.assertEqual({row["president_identifier"] for row in parsed},{"","barack-obama"})
  duplicate_records=[
   {"document_number":"DUP-01","publication_date":"2010-02-03",
    "president":{"identifier":"barack-obama","name":"Barack Obama"},
    "subtype":"Notice","title":"Later copy","html_url":"https://example.test/later"},
   {"document_number":"DUP-01","publication_date":"2010-02-01",
    "president":{"identifier":"barack-obama","name":"Barack Obama"},
    "subtype":"Executive Order","title":"Earliest copy","html_url":"https://example.test/earliest"}]
  deduplicated=fetcher.build_rows(duplicate_records,extracted_at="2026-12-05T00:00:00+00:00")
  self.assertEqual(len(deduplicated),1)
  self.assertEqual(deduplicated[0]["publication_date"],"2010-02-01")
  self.assertEqual(deduplicated[0]["title"],"Earliest copy")
  conflicting_records=[
   {"document_number":"DUP-02","publication_date":"2010-02-01",
    "president":{"identifier":"barack-obama","name":"Barack Obama"}},
   {"document_number":"DUP-02","publication_date":"2010-02-02",
    "president":{"identifier":"donald-trump","name":"Donald Trump"}}]
  with self.assertRaisesRegex(RuntimeError,"Conflicting duplicate"):
   fetcher.build_rows(conflicting_records,extracted_at="2026-12-05T00:00:00+00:00")
  documents=j.read_csv(ROOT/"data"/"presidential_documents.csv")
  self.assertGreater(len(documents),0)
  self.assertEqual(len({r["document_id"] for r in documents}),len(documents))
  self.assertTrue(all(r["president"] and r["publication_date"] and r["source_id"]=="SRC-054" for r in documents))
  dates=[r["publication_date"] for r in documents]
  self.assertGreaterEqual(min(dates),"1994-01-01")
  self.assertLessEqual(max(dates),"2026-09-30")
  benchmark=j.build_presidential_benchmark(documents)
  self.assertEqual(len(benchmark["all_presidents_descriptive"]),131)
  self.assertEqual(len(benchmark["obama_series"]),148)
  self.assertEqual(len(benchmark["obama_comparison_series"]),148)
  self.assertTrue(all(r["president"] in {"Bill Clinton","George W. Bush"} for r in benchmark["pre_2009_baseline"]))
 def test_presidential_benchmark_lag_is_separate_from_engine_state(self):
  documents=[
   {"document_id":"OB-1","president":"Barack Obama","publication_date":"2010-02-01"},
   {"document_id":"OB-2","president":"Barack Obama","publication_date":"2010-04-01"}]
  benchmark=j.build_presidential_benchmark(documents)
  q2=next(r for r in benchmark["obama_comparison_series"] if r["period"]=="2010-Q2")
  q3=next(r for r in benchmark["obama_comparison_series"] if r["period"]=="2010-Q3")
  self.assertEqual(q2["source_period"],"2010-Q1")
  self.assertEqual(q2["presidential_document_count"],1)
  self.assertEqual(q3["source_period"],"2010-Q2")
  self.assertEqual(q3["presidential_document_count"],1)
  state=j.build_state_series([])
  self.assertTrue(all(not any(token in key for token in ("presidential_document_count","executive_order_count","proclamation_count")) for row in state for key in row))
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
  self.assertEqual(zero["C_plus"],0.0)
  self.assertEqual(zero["C_minus"],0.0)
  self.assertEqual(zero["l1_slope_break"],0)
  self.assertEqual(zero["learned_rule_hit"],0)
  zero_rows=[s for s in signals if int(s["event_count"])==0]
  self.assertTrue(all(s["classification"]=="normal" and s["signal_active"]==0
   and s["page_hinkley"]==0 and s["cusum"]==0 and s["l1_slope_break"]==0
   and s["learned_rule_hit"]==0 and s["C_plus"]==0.0 and s["C_minus"]==0.0
   for s in zero_rows))
  self.assertTrue(all(
   (not s["page_hinkley_positive"] or float(s["centered_composite"])>0)
   and (not s["page_hinkley_negative"] or float(s["centered_composite"])<0)
   and (not s["cusum_positive_hit"] or float(s["centered_composite"])>0)
   and (not s["cusum_negative_hit"] or float(s["centered_composite"])<0)
   and (not s["l1_slope_positive_hit"] or float(s["l1_slope_delta"])>0)
   and (not s["l1_slope_negative_hit"] or float(s["l1_slope_delta"])<0)
   for s in signals))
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
