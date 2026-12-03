#!/usr/bin/env python3
"""Past-only multi-detector juncture scan for the Obama case study."""
from __future__ import annotations
import csv, hashlib, json, math, os, statistics
from collections import Counter
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"; OUT=ROOT/"outputs"
FEATURES=("event_density","formative_share","exerted_share","bidirectional_share","impact_scope_mean","actor_diversity","category_diversity")
REPLAY="python -m unittest discover -s tests -v && python scripts/run_gate.py --dry-run && python scripts/detect_juncture.py"

def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as f: return list(csv.DictReader(f))
def quantile(values,q):
    if not values: return None
    xs=sorted(float(v) for v in values); p=(len(xs)-1)*q; lo=math.floor(p); hi=math.ceil(p)
    return xs[lo] if lo==hi else xs[lo]*(hi-p)+xs[hi]*(p-lo)
def med(values): return statistics.median(values) if values else 0.0
def robust_score(value,history):
    if len(history)<8: return None
    center=med(history); scale=quantile([abs(x-center) for x in history],0.75)
    if scale is None or scale<1e-9: scale=max(quantile([abs(x) for x in history],0.75) or 0.0,1e-6)
    return min(abs(value-center)/(1.4826*scale),8.0)
def build_state_series(timeline):
    buckets={}
    for event in timeline:
        if event.get("date_precision") == "year": continue
        try: d=date.fromisoformat(event["date"][:10])
        except Exception: continue
        q=(d.month-1)//3+1; buckets.setdefault(f"{d.year}-Q{q}",[]).append(event)
    rows=[]
    scope={"personal":1,"institutional":2,"national":3,"international":4}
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
            rows.append({"quarter":key,"event_count":n,"event_density":round(n/13,6),
                "formative_share":round(kinds["formative"]/n,6) if n else 0.0,
                "exerted_share":round(kinds["exerted"]/n,6) if n else 0.0,
                "bidirectional_share":round(kinds["bidirectional"]/n,6) if n else 0.0,
                "impact_scope_mean":round(sum(scopes)/len(scopes),6) if scopes else 0.0,
                "actor_diversity":round(entropy,6),"category_diversity":round(len(cats)/n,6) if n else 0.0,
                "observation_status":"observed_events" if n else "observed_zero"})
    return rows
def slope_delta(history):
    if len(history)<8: return None
    a=history[-8:-4]; b=history[-4:]
    def slope(xs):
        n=len(xs); m=(n-1)/2; den=sum((i-m)**2 for i in range(n))
        return sum((i-m)*(v-med(xs)) for i,v in enumerate(xs))/den if den else 0.0
    return abs(slope(b)-slope(a))
def detect(rows):
    histories={f:[] for f in FEATURES}; composites=[]; slopes=[]
    ph=0.0; ph_peak=0.0; cp=0.0; cn=0.0; recovery=0; signals=[]
    for i,row in enumerate(rows):
        scores=[s for f in FEATURES if (s:=robust_score(float(row[f]),histories[f])) is not None]
        composite=sum(scores)/len(scores) if scores else None
        threshold=quantile(composites,0.95) if len(composites)>=8 else None
        anomaly=composite is not None and threshold is not None and composite>max(threshold,2.0)
        ph_hit=False; cusum_hit=False
        if composite is not None and composites:
            baseline=statistics.mean(composites)
            ph=max(0.0,ph+(composite-baseline-0.15)); ph_peak=max(ph_peak,ph)
            ph_hit=ph_peak>4.0 and ph>1.5
            if composite<=(quantile(composites,0.5) or 0): recovery+=1
            else: recovery=0
            if recovery>=2: ph=0.0; ph_peak=0.0; recovery=0
            centered=composite-(quantile(composites,0.5) or 0)
            cp=max(0.0,cp+centered-0.5); cn=min(0.0,cn+centered+0.5)
            cusum_hit=max(cp,abs(cn))>5.0
            if not anomaly and not ph_hit: cp*=0.5; cn*=0.5
        sd=slope_delta([float(x["event_density"]) for x in rows[:i]])
        sq=quantile(slopes,0.95) if len(slopes)>=8 else None
        slope_hit=sd is not None and sq is not None and sd>max(sq,0.02)
        if sd is not None: slopes.append(sd)
        hits=int(ph_hit)+int(cusum_hit)+int(slope_hit)
        label="structural_break" if anomaly and hits>=2 else ("transient_anomaly" if anomaly or hits==1 else "normal")
        signals.append({"quarter":row["quarter"],"event_count":row["event_count"],
            "composite_score":"" if composite is None else round(composite,6),
            "past_q95_threshold":"" if threshold is None else round(threshold,6),
            "page_hinkley":int(ph_hit),"cusum":int(cusum_hit),"l1_slope_break":int(slope_hit),
            "detector_hits":hits,"classification":label,"calibration_observations":len(composites)})
        for f in FEATURES: histories[f].append(float(row[f]))
        if composite is not None: composites.append(composite)
    return signals
def reverse_mine(rows,anchors):
    ix={r["quarter"]:i for i,r in enumerate(rows)}; out=[]
    for anchor in anchors:
        i=ix.get(anchor["quarter"])
        if i is None: continue
        for lag in range(1,5):
            j=i-lag
            if j<8: continue
            rank=[]
            for f in FEATURES:
                score=robust_score(float(rows[j][f]),[float(x[f]) for x in rows[j-8:j]])
                if score is not None: rank.append((score,f))
            rank.sort(reverse=True)
            out.append({"anchor_id":anchor["anchor_id"],"anchor_type":anchor["anchor_type"],
                "anchor_quarter":anchor["quarter"],"precursor_quarter":rows[j]["quarter"],
                "lag_quarters":lag,"top_features":";".join(f"{f}:{v:.3f}" for v,f in rank[:3]) or "insufficient_history"})
    return out
def cold_test_metrics(rows,signals,anchors):
    byq={s["quarter"]:s for s in signals}; ix={r["quarter"]:i for i,r in enumerate(rows)}
    cold=[a for a in anchors if a["anchor_type"]=="cold_test"]
    windows=set(); targets=set(); found=0
    for a in cold:
        i=ix.get(a["quarter"],-1)
        if i<0: continue
        targets.add(a["quarter"])
        qs=[rows[j]["quarter"] for j in range(max(0,i-4),i)]  # strictly 1–4 quarters before the anchor
        windows.update(qs)
        if any(byq[q]["classification"]!="normal" for q in qs): found+=1
    nonanchor=[s for s in signals if s["quarter"] not in windows and s["quarter"] not in targets]
    fp=sum(s["classification"]!="normal" for s in nonanchor)
    return {"cold":cold,"windows":windows,"targets":targets,"detected":found,
            "false_positive_rate":fp/len(nonanchor) if nonanchor else None}

def run():
    OUT.mkdir(exist_ok=True); timeline=read_csv(DATA/"timeline.csv"); anchors=read_csv(DATA/"anchors.csv")
    rows=build_state_series(timeline)
    with (DATA/"domain_state_series.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    signals=detect(rows); precursors=reverse_mine(rows,anchors)
    for name,records in (("juncture_signals.csv",signals),("juncture_precursors.csv",precursors)):
        fields=list(records[0]) if records else ["anchor_id"]
        with (OUT/name).open("w",encoding="utf-8",newline="") as f:
            w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(records)
    metrics=cold_test_metrics(rows,signals,anchors)
    cold=metrics["cold"]; found=metrics["detected"]; fpr=metrics["false_positive_rate"]
    report=["# Juncture Detection Report","",f"- Timeline records: {len(timeline)}",f"- Quarterly observations: {len(rows)}",
        f"- Training anchors: {sum(a['anchor_type']=='train_precutoff' for a in anchors)}",f"- Cold-test anchors: {len(cold)}",
        f"- Cold-test anchor-window detections: {found}",f"- Cold-test hit rate: {round(found/len(cold),6) if cold else 'null'}",
        f"- False-positive rate outside cold-test windows: {round(fpr,6) if fpr is not None else 'null'}","",
        "## Method","- Page-Hinkley, two-sided CUSUM, and L1 slope-change detectors run in parallel.",
        "- Expanding empirical thresholds use only quarters strictly before the quarter being scored.",
        "- Reverse mining examines the preceding one to four quarters for each anchor.",
        "- Anchors are used only for grouping and retrospective evaluation, never for signal fitting.",
        "- Zero-event quarters remain observed zeros; no forward-fill is applied.","",
        "## Limitations","All state variables used by the detector are deterministic derivatives of the event timeline. data/quantitative_observations.csv contains six documented election observations. All are marked retrospective_only and excluded from detector features: available source versions are retrospective compilations or final results and do not establish contemporaneous quarterly vintages for the historical observation dates. Metrics are retrospective screening measures, not prospective predictive probabilities.","",
        f"Replay: `{REPLAY}`",""]
    (OUT/"juncture_report.md").write_text("\n".join(report),encoding="utf-8")
    summary={"status":"evaluated" if len(cold)>=3 else "insufficient_evidence","run_id":os.getenv("GITHUB_RUN_ID","local"),
        "commit_sha":os.getenv("GATE_EVALUATED_SHA",os.getenv("GITHUB_SHA","local/unset")),"replay_command":REPLAY,
        "timeline_events":len(timeline),"quarterly_observations":len(rows),
        "training_anchor_count":sum(a["anchor_type"]=="train_precutoff" for a in anchors),
        "cold_test_anchor_count":len(cold),"cold_test_detected":found,
        "cold_test_hit_rate":round(found/len(cold),6) if cold else None,
        "cold_test_false_positive_rate":round(fpr,6) if fpr is not None else None,
        "calibration":"past-only expanding empirical quantiles","features":list(FEATURES),
        "quantitative_observations":"6 documented observations; all retrospective_only and excluded because source vintages do not establish contemporaneous quarterly availability","files":{}}
    for name in ("juncture_signals.csv","juncture_precursors.csv","juncture_report.md"):
        summary["files"][name]=hashlib.sha256((OUT/name).read_bytes()).hexdigest()
    canonical="".join(f"{name}:{digest}\n" for name,digest in sorted(summary["files"].items())).encode()
    summary["artifact_sha256"]=hashlib.sha256(canonical).hexdigest()
    summary["artifact_manifest"]="outputs/juncture_artifact_manifest.json"
    manifest={"run_id":summary["run_id"],"commit_sha":summary["commit_sha"],"replay_command":REPLAY,
              "files":summary["files"],"artifact_sha256":summary["artifact_sha256"],
              "hash_definition":"SHA-256 of the canonical sorted file-name:digest manifest for the three juncture output files."}
    (OUT/"juncture_artifact_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    (OUT/"juncture_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False)); return 0
if __name__=="__main__": raise SystemExit(run())
