#!/usr/bin/env python3
"""Past-only multi-detector and train-only reverse-mining engine."""
from __future__ import annotations
import csv, hashlib, json, math, os, statistics, subprocess, sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"; OUT=ROOT/"outputs"
QUANT_VARS=("presidential_document_count","executive_order_count","proclamation_count","presidential_memorandum_count","other_presidential_document_count")
FEATURES=("event_density","formative_share","exerted_share","bidirectional_share","impact_scope_mean","actor_diversity","category_diversity",
          "presidential_document_count_log1p_lag1","executive_order_count_log1p_lag1","proclamation_count_log1p_lag1","presidential_memorandum_count_log1p_lag1")
EVENT_FEATURES=("event_density","formative_share","exerted_share","bidirectional_share","impact_scope_mean","actor_diversity","category_diversity")
QUANT_FEATURE_MAP={v:f"{v}_log1p_lag1" for v in QUANT_VARS}
FEATURE_FLOORS={"event_density":1/13/1.4826,"formative_share":0.08,"exerted_share":0.08,
 "bidirectional_share":0.08,"impact_scope_mean":0.25,"actor_diversity":0.10,"category_diversity":0.10}
for _v in QUANT_VARS: FEATURE_FLOORS[QUANT_FEATURE_MAP[_v]]=0.10
REPLAY="python scripts/fetch_quantitative.py && python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run && python scripts/detect_juncture.py"

def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
def quantile(values,q):
    if not values: return None
    xs=sorted(float(v) for v in values); p=(len(xs)-1)*q; lo=math.floor(p); hi=math.ceil(p)
    return xs[lo] if lo==hi else xs[lo]*(hi-p)+xs[hi]*(p-lo)
def med(values): return statistics.median(values) if values else 0.0
def trimmed_mean(values, proportion=0.10):
    ordered=sorted(float(v) for v in values if v is not None and math.isfinite(float(v)))
    if not ordered: return 0.0
    cut=int(len(ordered)*proportion)
    retained=ordered[cut:len(ordered)-cut] if cut and len(ordered)-2*cut>0 else ordered
    return sum(retained)/len(retained)
def quarter_index(key):
    year=int(key[:4]); quarter=int(key[-1])
    return year*4+(quarter-1)
def index_quarter(index):
    year,offset=divmod(index,4)
    return f"{year:04d}-Q{offset+1}"
def previous_quarter(key): return index_quarter(quarter_index(key)-1)
def event_quarter(event):
    precision=event.get("date_precision","day"); raw=event.get("date","")
    if precision=="year": return None
    if precision=="quarter":
        if len(raw)==7 and raw[4:6]=="-Q" and raw[-1] in "1234": return raw
        return None
    if precision=="month":
        if len(raw)!=7: return None
        d=date.fromisoformat(raw+"-01")
    elif precision=="day":
        d=date.fromisoformat(raw[:10])
    else:
        return None
    return f"{d.year}-Q{(d.month-1)//3+1}"
def build_state_series(timeline,quant_observations=()):
    buckets={}
    for event in timeline:
        try: q=event_quarter(event)
        except (ValueError,TypeError): q=None
        if q: buckets.setdefault(q,[]).append(event)
    qmap={(r["period"],r["variable"]):float(r["value"]) for r in quant_observations
          if r.get("used_in_detector","").lower()=="true" and r.get("temporal_admissibility","").startswith("published_by_period_end")}
    rows=[]; scope={"personal":1,"institutional":2,"national":3,"international":4}
    for year in range(1990,2027):
        for quarter in range(1,5):
            key=f"{year}-Q{quarter}"; events=buckets.get(key,[]); n=len(events)
            kinds=Counter(e.get("decision_type","") for e in events)
            actors=Counter(e.get("decision_actor","") for e in events if e.get("decision_actor"))
            scopes=[scope[e["impact_scope"]] for e in events if e.get("impact_scope") in scope]
            cats={e.get("category","") for e in events if e.get("category")}
            total=sum(actors.values()); entropy=0.0
            for c in actors.values():
                p=c/total if total else 0
                if p: entropy-=p*math.log(p)
            row={"quarter":key,"event_count":n,"event_density":round(n/13,6),
                "formative_share":round(kinds["formative"]/n,6) if n else 0.0,
                "exerted_share":round(kinds["exerted"]/n,6) if n else 0.0,
                "bidirectional_share":round(kinds["bidirectional"]/n,6) if n else 0.0,
                "impact_scope_mean":round(sum(scopes)/len(scopes),6) if scopes else 0.0,
                "actor_diversity":round(entropy,6),"category_diversity":round(len(cats)/n,6) if n else 0.0,
                "observation_status":"observed_events" if n else "observed_zero"}
            source_q=previous_quarter(key); available=source_q in {period for period, variable in qmap}
            row["quantitative_source_period"]=source_q if available else ""
            for variable,feature in QUANT_FEATURE_MAP.items():
                value=qmap.get((source_q,variable))
                row[variable+"_lag1"]="" if value is None else round(value,6)
                row[feature]="" if value is None else round(math.log1p(value),8)
            dep=qmap.get((source_q,"presidential_document_count"))
            row["dependent_variable"]= "" if dep is None else dep
            row["quantitative_status"]="lagged_observation_available" if dep is not None else "not_available"
            rows.append(row)
    return rows
def feature_value(row,feature):
    value=row.get(feature,"")
    if value in ("",None): return None
    try:
        x=float(value)
        return x if math.isfinite(x) else None
    except (ValueError,TypeError): return None
def robust_scale(history,feature):
    values=[float(x) for x in history if x is not None and math.isfinite(float(x))]
    if len(values)<8: return None
    center=med(values); deviations=[abs(x-center) for x in values]
    mad=1.4826*med(deviations)
    q25=quantile(values,0.25); q75=quantile(values,0.75)
    iqr=((q75-q25)/1.349) if q25 is not None and q75 is not None else 0.0
    active=[x for x in values if abs(x)>1e-12]
    active_scale=0.0
    if len(active)>=8:
        ac=med(active); ad=[abs(x-ac) for x in active]
        am=1.4826*med(ad); aq25=quantile(active,0.25); aq75=quantile(active,0.75)
        active_scale=max(am,((aq75-aq25)/1.349) if aq25 is not None and aq75 is not None else 0.0)
    floor=FEATURE_FLOORS.get(feature,0.05)
    return max(mad,iqr,active_scale,floor)
def robust_score(value,history,feature="event_density"):
    valid=[float(x) for x in history if x is not None and math.isfinite(float(x))]
    if len(valid)<8: return None
    scale=robust_scale(valid,feature)
    if scale is None or scale<=0: return None
    return abs(float(value)-med(valid))/scale
def slope_delta(history):
    if len(history)<8: return None
    a=history[-8:-4]; b=history[-4:]
    def slope(xs):
        n=len(xs); m=(n-1)/2; den=sum((i-m)**2 for i in range(n))
        return sum((i-m)*(v-med(xs)) for i,v in enumerate(xs))/den if den else 0.0
    return abs(slope(b)-slope(a))
def row_has_new_signal(row,previous):
    if int(row.get("event_count",0) or 0)>0: return True
    if previous is None: return False
    for variable in QUANT_VARS:
        key=variable+"_lag1"; current=feature_value(row,key); old=feature_value(previous,key)
        if current is not None and old is not None and abs(current-old)>1e-12: return True
    return False
def detect(rows,model=None):
    histories={f:[] for f in FEATURES}; composites=[]; slopes=[]
    ph=0.0; ph_peak=0.0; cp=0.0; cn=0.0; signals=[]
    for i,row in enumerate(rows):
        previous=rows[i-1] if i else None
        active=row_has_new_signal(row,previous)
        scores=[]
        for feature in FEATURES:
            value=feature_value(row,feature)
            if value is None: continue
            score=robust_score(value,histories[feature],feature)
            if score is not None: scores.append(score)
        composite=sum(scores)/len(scores) if scores else None
        if not active: composite=0.0
        past_median=quantile(composites,0.5) if composites else None
        threshold=quantile(composites,0.95) if len(composites)>=8 else None
        above_baseline=composite is not None and past_median is not None and composite>past_median
        anomaly=bool(active and above_baseline and threshold is not None and composite>max(threshold,2.0))
        ph_hit=False; cusum_hit=False
        if not active or composite is None or (past_median is not None and composite<=past_median):
            ph=0.0; ph_peak=0.0; cp=0.0; cn=0.0
        elif composites:
            baseline=statistics.mean(composites)
            ph=max(0.0,ph+(composite-baseline-0.15)); ph_peak=max(ph_peak,ph)
            ph_hit=ph_peak>4.0 and ph>1.5
            centered=composite-(past_median or 0.0)
            cp=max(0.0,cp+centered-0.5); cn=min(0.0,cn+centered+0.5)
            cusum_hit=max(cp,abs(cn))>5.0
        sd=slope_delta([float(x["event_density"]) for x in rows[:i]])
        sq=quantile(slopes,0.95) if len(slopes)>=8 else None
        slope_hit=bool(active and sd is not None and sq is not None and sd>max(sq,0.02))
        if sd is not None: slopes.append(sd)
        hits=int(ph_hit)+int(cusum_hit)+int(slope_hit)
        label="structural_break" if anomaly and hits>=2 else ("transient_anomaly" if anomaly or hits==1 else "normal")
        rule_score,rule_hit=score_rule(row,previous,model) if model else (0.0,False)
        signals.append({"quarter":row["quarter"],"event_count":row["event_count"],
            "composite_score":"" if composite is None else round(composite,6),
            "past_median":"" if past_median is None else round(past_median,6),
            "past_q95_threshold":"" if threshold is None else round(threshold,6),
            "page_hinkley":int(ph_hit),"cusum":int(cusum_hit),"l1_slope_break":int(slope_hit),
            "detector_hits":hits,"classification":label,"learned_rule_score":round(rule_score,6),
            "learned_rule_hit":int(rule_hit),"signal_active":int(active),
            "calibration_observations":len(composites)})
        for feature in FEATURES:
            value=feature_value(row,feature)
            if value is not None: histories[feature].append(value)
        if composite is not None: composites.append(composite)
    return signals
def training_examples(rows,anchors):
    ix={r["quarter"]:i for i,r in enumerate(rows)}
    train=[a for a in anchors if a["anchor_type"]=="train_precutoff" and a["quarter"] in ix]
    positive=set(); anchor_indices=set()
    for a in train:
        i=ix[a["quarter"]]; anchor_indices.add(i)
        for lag in range(1,5):
            if i-lag>=0: positive.add(i-lag)
    cutoff=max((ix[a["quarter"]] for a in train),default=-1)
    negatives={i for i in range(cutoff+1) if i not in positive and i not in anchor_indices}
    return train,sorted(positive),sorted(negatives),cutoff
def train_precursor_rule(rows,anchors):
    train,pos_idx,neg_idx,cutoff=training_examples(rows,anchors)
    if len(pos_idx)<4 or len(neg_idx)<8:
        return {"status":"insufficient_training_samples","weights":{},"centers":{},"threshold":None,
                "positive_samples":len(pos_idx),"negative_samples":len(neg_idx),"cutoff_quarter":rows[cutoff]["quarter"] if cutoff>=0 else None}
    centers={}; effects={}
    for feature in FEATURES:
        pos=[v for i in pos_idx if (v:=feature_value(rows[i],feature)) is not None]
        neg=[v for i in neg_idx if (v:=feature_value(rows[i],feature)) is not None]
        if len(pos)<4 or len(neg)<8: continue
        scale=robust_scale(pos+neg,feature)
        if scale is None or scale<=0: continue
        pm=trimmed_mean(pos); nm=trimmed_mean(neg); effect=(pm-nm)/scale
        if abs(effect)<0.10: continue
        centers[feature]={"negative_median":med(neg),"scale":scale,"direction":1 if effect>0 else -1,"training_effect":round(effect,6)}
        effects[feature]=abs(effect)
    total=sum(effects.values())
    if total<=0:
        return {"status":"no_trainable_feature_contrast","weights":{},"centers":centers,"threshold":None,
                "positive_samples":len(pos_idx),"negative_samples":len(neg_idx),"cutoff_quarter":rows[cutoff]["quarter"]}
    weights={f:v/total for f,v in effects.items()}
    model={"status":"trained","weights":weights,"centers":centers,"threshold":None,"training_contrast":"positive_precursor_q75_vs_negative_control_median",
           "positive_samples":len(pos_idx),"negative_samples":len(neg_idx),
           "cutoff_quarter":rows[cutoff]["quarter"],"training_anchors":[a["anchor_id"] for a in train],
           "positive_quarters":[rows[i]["quarter"] for i in pos_idx]}
    scores=[]
    for i in pos_idx: scores.append((rule_score_raw(rows[i],model),1))
    for i in neg_idx: scores.append((rule_score_raw(rows[i],model),0))
    candidates=sorted({x for x,y in scores})
    thresholds=[candidates[0]-1e-9]+[(a+b)/2 for a,b in zip(candidates,candidates[1:])]+[candidates[-1]+1e-9]
    best=None
    for threshold in thresholds:
        tp=sum(1 for score,label in scores if label and score>=threshold)
        fn=len(pos_idx)-tp
        tn=sum(1 for score,label in scores if not label and score<threshold)
        fp=len(neg_idx)-tn
        balanced=0.5*((tp/(tp+fn))+(tn/(tn+fp)))
        candidate=(balanced,threshold)
        if best is None or candidate>best: best=candidate
    model["threshold"]=best[1]
    model["training_balanced_accuracy"]=round(best[0],6)
    return model
def rule_score_raw(row,model):
    if model.get("status")!="trained": return 0.0
    score=0.0
    for feature,weight in model["weights"].items():
        value=feature_value(row,feature)
        if value is None: continue
        c=model["centers"][feature]
        signed=c["direction"]*(value-c["negative_median"])/c["scale"]
        score+=weight*max(0.0,signed)
    return score
def score_rule(row,previous,model):
    if model.get("status")!="trained" or not row_has_new_signal(row,previous): return 0.0,False
    score=rule_score_raw(row,model)
    return score,score>=model["threshold"] and score>0
def reverse_mine(rows,anchors,model):
    ix={r["quarter"]:i for i,r in enumerate(rows)}; out=[]
    for anchor in anchors:
        i=ix.get(anchor["quarter"])
        if i is None: continue
        for lag in range(1,5):
            j=i-lag
            if j<0: continue
            row=rows[j]; previous=rows[j-1] if j else None
            contributions=[]
            for feature,weight in model.get("weights",{}).items():
                value=feature_value(row,feature)
                if value is None: continue
                c=model["centers"][feature]
                signed=c["direction"]*(value-c["negative_median"])/c["scale"]
                contributions.append((weight*max(0.0,signed),feature))
            contributions.sort(reverse=True)
            score,hit=score_rule(row,previous,model)
            out.append({"anchor_id":anchor["anchor_id"],"anchor_type":anchor["anchor_type"],
                "anchor_quarter":anchor["quarter"],"precursor_quarter":row["quarter"],
                "lag_quarters":lag,"top_features":";".join(f"{f}:{v:.3f}" for v,f in contributions[:3]) or "no_positive_contribution",
                "learned_rule_score":round(score,6),"learned_rule_hit":int(hit),
                "training_rule_status":model.get("status","unknown")})
    return out
def cold_test_metrics(rows,signals,anchors,model):
    byq={s["quarter"]:s for s in signals}; ix={r["quarter"]:i for i,r in enumerate(rows)}
    cold=[a for a in anchors if a["anchor_type"]=="cold_test" and a["quarter"] in ix]
    windows=set(); targets=set(); found=0
    for anchor in cold:
        i=ix[anchor["quarter"]]; targets.add(anchor["quarter"])
        qs=[rows[j]["quarter"] for j in range(max(0,i-4),i)]
        windows.update(qs)
        if any(byq[q]["learned_rule_hit"]==1 for q in qs): found+=1
    cutoff=model.get("cutoff_quarter")
    cutoff_i=ix.get(cutoff,-1)
    post=[s for s in signals if ix[s["quarter"]]>cutoff_i and s["quarter"] not in windows and s["quarter"] not in targets]
    false_positives=sum(s["learned_rule_hit"]==1 for s in post)
    return {"cold":cold,"windows":windows,"targets":targets,"detected":found,
            "false_positive_count":false_positives,"false_positive_rate":false_positives/len(post) if post else None,
            "post_training_control_quarters":len(post)}
def run():
    OUT.mkdir(exist_ok=True)
    quant_path=DATA/"quantitative_observations.csv"
    quant=read_csv(quant_path) if quant_path.exists() else []
    expected=131*len(QUANT_VARS)
    if len(quant)!=expected or not all(r.get("used_in_detector")=="true" for r in quant):
        subprocess.run([sys.executable,str(ROOT/"scripts"/"fetch_quantitative.py")],check=True)
        quant=read_csv(quant_path)
    timeline=read_csv(DATA/"timeline.csv"); anchors=read_csv(DATA/"anchors.csv")
    rows=build_state_series(timeline,quant)
    with (DATA/"domain_state_series.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    model=train_precursor_rule(rows,anchors)
    signals=detect(rows,model); precursors=reverse_mine(rows,anchors,model)
    for name,records in (("juncture_signals.csv",signals),("juncture_precursors.csv",precursors)):
        with (OUT/name).open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=list(records[0]) if records else ["anchor_id"]);w.writeheader();w.writerows(records)
    metrics=cold_test_metrics(rows,signals,anchors,model)
    cold=metrics["cold"];found=metrics["detected"];fpr=metrics["false_positive_rate"]
    zero_alerts=[s for s in signals if int(s["event_count"])==0 and s["classification"]!="normal"]
    zero_rule_hits=[s for s in signals if int(s["event_count"])==0 and s["signal_active"]==0 and int(s["learned_rule_hit"])==1]
    train_precursors=[p for p in precursors if p["anchor_type"]=="train_precutoff"]
    train_nonzero=sum(float(p["learned_rule_score"])>0 for p in train_precursors)
    train_rule_hits=sum(int(p["learned_rule_hit"]) for p in train_precursors)
    zero_quiet_alerts=[s for s in zero_alerts if int(s["signal_active"])==0]
    report=["# Juncture Detection Report","",f"- Timeline records: {len(timeline)}",f"- Quarterly observations: {len(rows)}",
        f"- Quantitative observations: {len(quant)} across {len({r['period'] for r in quant})} quarters",
        f"- Training anchors: {len(model.get('training_anchors',[]))}",f"- Cold-test anchors: {len(cold)}",
        f"- Training precursor quarters with nonzero learned scores: {train_nonzero}/{len(train_precursors)}",
        f"- Training precursor quarters above the learned-rule threshold: {train_rule_hits}/{len(train_precursors)}",
        f"- Cold-test anchors detected by learned precursor rule: {found}/{len(cold)}",
        f"- Cold-test hit rate: {round(found/len(cold),6) if cold else 'null'}",
        f"- False-positive rate outside cold-test windows after training cutoff: {round(fpr,6) if fpr is not None else 'null'}",
        f"- Zero-event anomaly classifications: {len(zero_alerts)}",f"- Zero-event quiet-quarter false alerts: {len(zero_quiet_alerts)}",
        f"- Zero-event inactive-rule false hits: {len(zero_rule_hits)}","",
        "## Method","- The quantitative dependent variable is the count of Barack Obama Presidential Documents published in the Federal Register, grouped by publication quarter and lagged one full quarter.",
        "- Quantitative observations are published-period counts; the detector uses the immediately preceding completed quarter (t-1).",
        "- Event-derived and quantitative features are calibrated using past observations only; sparse feature scales have explicit resolution floors and no 8.0 clipping.",
        "- Page-Hinkley and two-sided CUSUM reset immediately when the composite returns to or below its past median or no new event/quantitative movement is present.",
        "- Reverse mining learns feature directions, relative weights, and a threshold using train_precutoff anchors only; cold-test anchors never fit the rule.",
        "- Cold-test evaluation counts rule hits strictly in quarters 1–4 before each anchor, excluding the anchor quarter.","",
        "## Training rule",json.dumps(model,indent=2,ensure_ascii=False),"",
        "## Limitations","Federal Register Obama-document volume is an administration-level activity indicator, not a direct measure of Obama's personal decisions. It is used as a contextual quantitative dependent variable and is explicitly lagged one quarter. Event-derived features remain case-specific and are not interpreted causally.","",
        f"Replay: `{REPLAY}`",""]
    (OUT/"juncture_report.md").write_text("\n".join(report),encoding="utf-8")
    summary={"status":"evaluated" if model.get("status")=="trained" and len(cold)>=3 else "insufficient_evidence",
        "run_id":os.getenv("GITHUB_RUN_ID","local"),"commit_sha":os.getenv("GATE_EVALUATED_SHA",os.getenv("GITHUB_SHA","local/unset")),
        "replay_command":REPLAY,"timeline_events":len(timeline),"quarterly_observations":len(rows),
        "quantitative_observations":len(quant),"quantitative_periods":len({r["period"] for r in quant}),
        "quantitative_dependent_variable":"presidential_document_count","quantitative_lag":"one completed quarter",
        "training_anchor_count":sum(a["anchor_type"]=="train_precutoff" for a in anchors),
        "training_rule":model,"cold_test_anchor_count":len(cold),"cold_test_detected":found,
        "cold_test_hit_rate":round(found/len(cold),6) if cold else None,
        "cold_test_false_positive_rate":round(fpr,6) if fpr is not None else None,
        "cold_test_control_quarters":metrics["post_training_control_quarters"],
        "zero_event_anomaly_classifications":len(zero_alerts),"zero_event_inactive_rule_false_hits":len(zero_rule_hits),
        "training_precursor_nonzero_scores":train_nonzero,"training_precursor_rule_hits":train_rule_hits,
        "training_precursor_rows":len(train_precursors),"zero_event_quiet_false_alerts":len(zero_quiet_alerts),
        "features":list(FEATURES),"files":{}}
    for name in ("juncture_signals.csv","juncture_precursors.csv","juncture_report.md"):
        summary["files"][name]=hashlib.sha256((OUT/name).read_bytes()).hexdigest()
    input_paths=("data/timeline.csv","data/anchors.csv","data/quantitative_observations.csv",
                 "data/domain_state_series.csv","scripts/detect_juncture.py")
    summary["inputs"]={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in input_paths}
    canonical="".join(f"{name}:{digest}\n" for name,digest in sorted({**summary["files"],**summary["inputs"]}.items())).encode()
    summary["artifact_sha256"]=hashlib.sha256(canonical).hexdigest()
    summary["artifact_manifest"]="outputs/juncture_artifact_manifest.json"
    manifest={"run_id":summary["run_id"],"commit_sha":summary["commit_sha"],"replay_command":REPLAY,
        "inputs":summary["inputs"],"files":summary["files"],"artifact_sha256":summary["artifact_sha256"],
        "hash_definition":"SHA-256 of the canonical sorted input and output path:digest manifest."}
    (OUT/"juncture_artifact_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    (OUT/"juncture_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False));return 0
if __name__=="__main__":raise SystemExit(run())
