#!/usr/bin/env python3
"""Past-only multi-detector and train-only reverse-mining engine."""
from __future__ import annotations
import csv, hashlib, json, math, os, statistics, subprocess, sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/"data"; OUT=ROOT/"outputs"
EVENT_FEATURES=("event_density","formative_share","exerted_share","bidirectional_share",
                "impact_scope_mean","actor_diversity","category_diversity")
FEATURES=EVENT_FEATURES
FEATURE_FLOORS={"event_density":1/13/1.4826,"formative_share":0.08,"exerted_share":0.08,
 "bidirectional_share":0.08,"impact_scope_mean":0.25,"actor_diversity":0.10,"category_diversity":0.10}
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
    """Build the Obama-event state only; Federal Register data is never admitted here."""
    if quant_observations:
        raise ValueError("Federal Register observations belong to presidential_benchmark, not domain_state_series")
    buckets={}
    for event in timeline:
        event_id=event.get("event_id","<unknown>")
        category=(event.get("category") or "").strip()
        if not category:
            raise ValueError(f"Admitted timeline event {event_id} has no valid category")
        try: q=event_quarter(event)
        except (ValueError,TypeError): q=None
        if q: buckets.setdefault(q,[]).append(event)
    rows=[]; scope={"personal":1,"institutional":2,"national":3,"international":4}
    for year in range(1990,2027):
        for quarter in range(1,5):
            key=f"{year}-Q{quarter}"; events=buckets.get(key,[]); n=len(events)
            kinds=Counter(e.get("decision_type","") for e in events)
            actors=Counter((e.get("decision_actor") or "").strip() for e in events if (e.get("decision_actor") or "").strip())
            scopes=[scope[e["impact_scope"]] for e in events if e.get("impact_scope") in scope]
            categories=Counter((e.get("category") or "").strip() for e in events)
            actor_total=sum(actors.values()); actor_entropy=0.0
            for count in actors.values():
                p=count/actor_total if actor_total else 0.0
                if p: actor_entropy-=p*math.log(p)
            category_total=sum(categories.values()); category_entropy=0.0
            for count in categories.values():
                p=count/category_total if category_total else 0.0
                if p: category_entropy-=p*math.log(p)
            rows.append({
                "quarter":key,"event_count":n,"event_density":round(n/13,6),
                "formative_share":round(kinds["formative"]/n,6) if n else 0.0,
                "exerted_share":round(kinds["exerted"]/n,6) if n else 0.0,
                "bidirectional_share":round(kinds["bidirectional"]/n,6) if n else 0.0,
                "impact_scope_mean":round(sum(scopes)/len(scopes),6) if scopes else 0.0,
                "actor_diversity":round(actor_entropy,6),
                "category_diversity":round(category_entropy,6),
                "observation_status":"observed_events" if n else "observed_zero",
            })
    return rows

def quarter_bounds(key):
    year=int(key[:4]); quarter=int(key[-1]); month=1+(quarter-1)*3
    start=date(year,month,1); end_month=month+2
    if end_month==12: end=date(year,12,31)
    else: end=date(year,end_month+1,1)-date.resolution
    return start,end

def quarter_overlaps_tenure(key,start_date,end_date):
    start,end=quarter_bounds(key)
    return start<=end_date and end>=start_date

def normalize_president(value):
    name=" ".join((value or "").replace(".","").split())
    folded=name.casefold()
    if not name: raise ValueError("Federal Register presidential document has no president attribution")
    if "clinton" in folded: return "Bill Clinton"
    if "george w bush" in folded or folded in {"george bush","george walker bush"}: return "George W. Bush"
    if "obama" in folded: return "Barack Obama"
    if "trump" in folded: return "Donald Trump"
    if "biden" in folded: return "Joe Biden"
    return name

def build_presidential_benchmark(records):
    """Build a separate Federal Register benchmark from document-level, point-in-time records."""
    coverage_start=date(1994,1,1); coverage_end=date(2026,9,30)
    tenures={
        "Bill Clinton":(date(1993,1,20),date(2001,1,19)),
        "George W. Bush":(date(2001,1,20),date(2009,1,19)),
        "Barack Obama":(date(2009,1,20),date(2017,1,19)),
    }
    documents=[]; seen={}
    for raw in records:
        document_id=(raw.get("document_id") or raw.get("document_number") or "").strip()
        if not document_id: raise ValueError("Federal Register presidential document missing document identifier")
        published_raw=(raw.get("publication_date") or "").strip()
        if not published_raw: raise ValueError(f"Federal Register document {document_id} missing publication_date")
        published=date.fromisoformat(published_raw[:10])
        if not coverage_start<=published<=coverage_end: continue
        president=normalize_president(raw.get("president"))
        identity=(president,published.isoformat())
        if document_id in seen:
            if seen[document_id]!=identity:
                raise ValueError(f"Conflicting duplicate Federal Register document identifier: {document_id}")
            continue
        seen[document_id]=identity
        documents.append({
            "document_id":document_id,"president":president,
            "publication_date":published.isoformat(),
            "period":f"{published.year}-Q{(published.month-1)//3+1}",
            "subtype":(raw.get("subtype") or "").strip(),
            "title":(raw.get("title") or "").strip(),
            "source_url":(raw.get("source_url") or "").strip(),
            "source_id":(raw.get("source_id") or "SRC-054").strip(),
        })

    all_counts=Counter(); obama_counts=Counter()
    for doc in documents:
        president=doc["president"]; period=doc["period"]
        all_counts[period]+=1
        published=date.fromisoformat(doc["publication_date"])
        if president=="Barack Obama":
            start,end=tenures["Barack Obama"]
            if start<=published<=end: obama_counts[period]+=1

    obama_series=[]
    for year in range(1990,2027):
        for quarter in range(1,5):
            period=f"{year}-Q{quarter}"
            in_tenure=quarter_overlaps_tenure(period,*tenures["Barack Obama"])
            obama_series.append({
                "period":period,
                "presidential_document_count":obama_counts[period] if in_tenure else None,
                "status":"observed" if in_tenure else "not_applicable",
            })
    obama_by_period={row["period"]:row for row in obama_series}
    obama_comparison_series=[]
    for year in range(1990,2027):
        for quarter in range(1,5):
            period=f"{year}-Q{quarter}"
            applicable=quarter_overlaps_tenure(period,*tenures["Barack Obama"])
            source_period=previous_quarter(period)
            source=obama_by_period.get(source_period)
            valid=bool(applicable and source and source["status"]=="observed")
            obama_comparison_series.append({
                "period":period,
                "source_period":source_period if valid else "",
                "presidential_document_count":source["presidential_document_count"] if valid else None,
                "status":"observed_lagged" if valid else "not_applicable",
            })

    pre_2009_baseline=[]
    for doc in documents:
        president=doc["president"]
        if president not in ("Bill Clinton","George W. Bush"): continue
        published=date.fromisoformat(doc["publication_date"])
        start,end=tenures[president]
        if start<=published<=end:
            pre_2009_baseline.append({
                "document_id":doc["document_id"],"president":president,
                "publication_date":doc["publication_date"],"period":doc["period"],
                "document_count":1,"source_url":doc["source_url"],
            })

    all_presidents_descriptive=[]
    year=1994; quarter=1
    while (year,quarter)<=(2026,3):
        period=f"{year}-Q{quarter}"
        all_presidents_descriptive.append({
            "period":period,"all_presidential_document_count":all_counts[period],
        })
        quarter+=1
        if quarter==5: year+=1; quarter=1

    return {
        "obama_series":obama_series,
        "obama_comparison_series":obama_comparison_series,
        "pre_2009_baseline":pre_2009_baseline,
        "all_presidents_descriptive":all_presidents_descriptive,
        "unique_document_count":len(documents),
    }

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
    score=signed_robust_score(value,history,feature)
    return None if score is None else abs(score)

def signed_robust_score(value,history,feature="event_density"):
    valid=[float(x) for x in history if x is not None and math.isfinite(float(x))]
    if len(valid)<8: return None
    scale=robust_scale(valid,feature)
    if scale is None or scale<=0: return None
    return (float(value)-med(valid))/scale

def two_sided_cusum(values,k=0.5,h=5.0,initial_c_plus=0.0,initial_c_minus=0.0):
    """Return independent positive and negative CUSUM channels for signed inputs."""
    if k<0 or h<=0:
        raise ValueError("CUSUM allowance must be non-negative and threshold must be positive")
    c_plus=float(initial_c_plus); c_minus=float(initial_c_minus); output=[]
    for index,value in enumerate(values):
        if value is None or not math.isfinite(float(value)):
            output.append({"index":index,"signed_value":None,"C_plus":c_plus,"C_minus":c_minus,
                           "positive_hit":False,"negative_hit":False})
            continue
        z=float(value)
        c_plus=max(0.0,c_plus+z-k)
        c_minus=max(0.0,c_minus-z-k)
        output.append({"index":index,"signed_value":z,"C_plus":c_plus,"C_minus":c_minus,
                       "positive_hit":c_plus>=h,"negative_hit":c_minus>=h})
    return output

def slope_delta(history):
    """Signed change in local slope: positive accelerates upward, negative downward."""
    if len(history)<8: return None
    a=history[-8:-4]; b=history[-4:]
    def slope(xs):
        n=len(xs); m=(n-1)/2; den=sum((i-m)**2 for i in range(n))
        return sum((i-m)*(v-med(xs)) for i,v in enumerate(xs))/den if den else 0.0
    return slope(b)-slope(a)

def row_has_new_signal(row,previous=None):
    """Only a quarter containing an admitted event can activate the event-only engine."""
    return int(row.get("event_count",0) or 0)>0

def classify_signal(anomaly,detector_hits):
    hits=int(detector_hits)
    if bool(anomaly) and hits>=2: return "structural_break"
    if bool(anomaly) or hits>=1: return "transient_anomaly"
    return "normal"

def detect(rows,model=None):
    histories={feature:[] for feature in FEATURES}
    signed_composites=[]; absolute_composites=[]; slope_history=[]; signals=[]
    ph_positive=0.0; ph_negative=0.0; c_plus=0.0; c_minus=0.0
    for index,row in enumerate(rows):
        previous=rows[index-1] if index else None
        active=row_has_new_signal(row,previous)
        scores=[]
        for feature in FEATURES:
            value=feature_value(row,feature)
            if value is None: continue
            score=signed_robust_score(value,histories[feature],feature)
            if score is not None: scores.append(score)
        signed_composite=sum(scores)/len(scores) if scores else None
        absolute_composite=abs(signed_composite) if signed_composite is not None else None
        past_median=quantile(absolute_composites,0.5) if absolute_composites else None
        threshold=quantile(absolute_composites,0.95) if len(absolute_composites)>=8 else None
        anomaly=bool(active and absolute_composite is not None and threshold is not None
                     and absolute_composite>max(threshold,2.0))

        ph_positive_hit=False; ph_negative_hit=False
        cusum_positive_hit=False; cusum_negative_hit=False
        centered=None
        if active and signed_composite is not None:
            baseline=statistics.mean(signed_composites) if signed_composites else 0.0
            centered=signed_composite-baseline
            ph_positive=max(0.0,ph_positive+centered-0.15)
            ph_negative=max(0.0,ph_negative-centered-0.15)
            ph_positive_hit=bool(centered>0 and ph_positive>4.0)
            ph_negative_hit=bool(centered<0 and ph_negative>4.0)
            state=two_sided_cusum([centered],k=0.5,h=5.0,
                                  initial_c_plus=c_plus,initial_c_minus=c_minus)[-1]
            c_plus=state["C_plus"]; c_minus=state["C_minus"]
            cusum_positive_hit=bool(centered>0 and state["positive_hit"])
            cusum_negative_hit=bool(centered<0 and state["negative_hit"])
        else:
            # An inactive quarter breaks the event sequence; old detector memory cannot fire later.
            ph_positive=0.0; ph_negative=0.0
            c_plus=0.0; c_minus=0.0
        ph_hit=ph_positive_hit or ph_negative_hit
        cusum_hit=cusum_positive_hit or cusum_negative_hit

        past_slopes=[abs(value) for value in slope_history]
        slope_delta_value=slope_delta([float(item["event_density"]) for item in rows[:index+1]])
        slope_threshold=quantile(past_slopes,0.95) if len(past_slopes)>=8 else None
        slope_positive_hit=bool(active and slope_delta_value is not None and slope_threshold is not None
                                and slope_delta_value>max(slope_threshold,0.02))
        slope_negative_hit=bool(active and slope_delta_value is not None and slope_threshold is not None
                                and slope_delta_value<-max(slope_threshold,0.02))
        slope_hit=slope_positive_hit or slope_negative_hit
        if active and slope_delta_value is not None: slope_history.append(slope_delta_value)

        hits=int(ph_hit)+int(cusum_hit)+int(slope_hit)
        label=classify_signal(anomaly,hits)
        rule_score,rule_hit=score_rule(row,previous,model) if model else (0.0,False)
        signals.append({
            "quarter":row["quarter"],"event_count":row["event_count"],
            "composite_score":"" if absolute_composite is None else round(absolute_composite,6),
            "signed_composite":"" if signed_composite is None else round(signed_composite,6),
            "centered_composite":"" if centered is None else round(centered,6),
            "past_median":"" if past_median is None else round(past_median,6),
            "past_q95_threshold":"" if threshold is None else round(threshold,6),
            "page_hinkley":int(ph_hit),
            "page_hinkley_positive":int(ph_positive_hit),
            "page_hinkley_negative":int(ph_negative_hit),
            "cusum":int(cusum_hit),
            "cusum_positive_hit":int(cusum_positive_hit),
            "cusum_negative_hit":int(cusum_negative_hit),
            "C_plus":round(c_plus,6),"C_minus":round(c_minus,6),
            "l1_slope_break":int(slope_hit),
            "l1_slope_positive_hit":int(slope_positive_hit),
            "l1_slope_negative_hit":int(slope_negative_hit),
            "l1_slope_delta":"" if slope_delta_value is None else round(slope_delta_value,6),
            "anomaly":int(anomaly),"detector_hits":hits,"classification":label,
            "learned_rule_score":round(rule_score,6),"learned_rule_hit":int(rule_hit),
            "signal_active":int(active),"calibration_observations":len(signed_composites),
        })
        for feature in FEATURES:
            value=feature_value(row,feature)
            if value is not None: histories[feature].append(value)
        if signed_composite is not None:
            signed_composites.append(signed_composite)
            absolute_composites.append(abs(signed_composite))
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
def write_csv(path,records,fieldnames=None):
    path.parent.mkdir(parents=True,exist_ok=True)
    columns=fieldnames or (list(records[0]) if records else [])
    with path.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=columns,extrasaction="raise")
        writer.writeheader();writer.writerows(records)

def run():
    OUT.mkdir(exist_ok=True)
    timeline=read_csv(DATA/"timeline.csv"); anchors=read_csv(DATA/"anchors.csv")
    run_id=os.getenv("GITHUB_RUN_ID","local")
    commit_sha=os.getenv("GATE_EVALUATED_SHA",os.getenv("GITHUB_SHA","local/unset"))
    # Do not inherit provenance files from an earlier CI execution.
    for stale_name in ("juncture_summary.json","juncture_artifact_manifest.json"):
        stale_path=OUT/stale_name
        if stale_path.exists():
            stale_path.unlink()
    documents_path=DATA/"presidential_documents.csv"
    if not documents_path.exists():
        raise RuntimeError("Missing data/presidential_documents.csv; run scripts/fetch_quantitative.py first")
    documents=read_csv(documents_path)
    benchmark=build_presidential_benchmark(documents)

    rows=build_state_series(timeline)
    write_csv(DATA/"domain_state_series.csv",rows)
    write_csv(DATA/"presidential_benchmark_obama.csv",benchmark["obama_series"])
    write_csv(DATA/"presidential_benchmark_obama_comparison.csv",benchmark["obama_comparison_series"])
    write_csv(DATA/"presidential_benchmark_pre_2009.csv",benchmark["pre_2009_baseline"],[
        "document_id","president","publication_date","period","document_count","source_url"
    ])
    write_csv(DATA/"presidential_benchmark_all_presidents.csv",benchmark["all_presidents_descriptive"])

    model=train_precursor_rule(rows,anchors)
    signals=detect(rows,model); precursors=reverse_mine(rows,anchors,model)
    for name,records in (("juncture_signals.csv",signals),("juncture_precursors.csv",precursors)):
        write_csv(OUT/name,records)
    metrics=cold_test_metrics(rows,signals,anchors,model)
    cold=metrics["cold"]; found=metrics["detected"]; fpr=metrics["false_positive_rate"]
    zero_alerts=[signal for signal in signals if int(signal["event_count"])==0 and signal["classification"]!="normal"]
    zero_rule_hits=[signal for signal in signals if int(signal["event_count"])==0 and signal["signal_active"]==0 and int(signal["learned_rule_hit"])==1]
    train_precursors=[item for item in precursors if item["anchor_type"]=="train_precutoff"]
    train_nonzero=sum(float(item["learned_rule_score"])>0 for item in train_precursors)
    train_rule_hits=sum(int(item["learned_rule_hit"]) for item in train_precursors)
    zero_quiet_alerts=[signal for signal in zero_alerts if int(signal["signal_active"])==0]
    observed_obama_docs=sum(int(row["presidential_document_count"] or 0)
                            for row in benchmark["obama_series"] if row["status"]=="observed")
    report=[
        "# Juncture Detection Report","",
        f"- Timeline records: {len(timeline)}",
        f"- Quarterly observations: {len(rows)}",
        f"- Main-engine features: {', '.join(FEATURES)}",
        "- Main-engine Federal Register features: 0",
        f"- Federal Register documents retained in separate benchmark: {len(documents)}",
        f"- Obama presidential documents in tenure: {observed_obama_docs}",
        f"- Pre-2009 Clinton/Bush benchmark documents: {len(benchmark['pre_2009_baseline'])}",
        f"- Training anchors: {len(model.get('training_anchors',[]))}",
        f"- Cold-test anchors: {len(cold)}",
        f"- Training precursor quarters with nonzero learned scores: {train_nonzero}/{len(train_precursors)}",
        f"- Training precursor quarters above the learned-rule threshold: {train_rule_hits}/{len(train_precursors)}",
        f"- Cold-test anchors detected by learned precursor rule: {found}/{len(cold)}",
        f"- Cold-test hit rate: {round(found/len(cold),6) if cold else 'null'}",
        f"- False-positive rate outside cold-test windows after training cutoff: {round(fpr,6) if fpr is not None else 'null'}",
        f"- Zero-event anomaly classifications: {len(zero_alerts)}",
        f"- Zero-event quiet-quarter alerts: {len(zero_quiet_alerts)}",
        f"- Zero-event inactive-rule hits: {len(zero_rule_hits)}","",
        "## Method",
        "- Main detector and precursor-rule training use only the seven Obama-event-derived features.",
        "- Federal Register documents are deduplicated by document identifier, attributed by publication date and president, and persisted in separate benchmark files.",
        "- Obama presidential-document counts are restricted to 2009-01-20 through 2017-01-19; values outside the tenure are not_applicable.",
        "- Obama point-in-time comparisons use the immediately preceding completed quarter and do not use the evaluated quarter.",
        "- The pre-2009 comparison cohort contains only Bill Clinton and George W. Bush records inside their completed tenures.",
        "- Detector features, robust scales, and precursor-rule parameters use past observations only; cold-test anchors never fit the rule.",
        "- Signed robust scores preserve direction; independent positive/negative CUSUM channels accumulate only when an observed event-feature change occurs.",
        "- Consecutive quiet zero-event quarters have no active signal; a real transition from nonzero event features to zero remains an observed change.","",
        "## Training rule",json.dumps(model,indent=2,ensure_ascii=False),"",
        "## Limitations",
        "Federal Register benchmark data is descriptive and is never interpreted as a direct measure of Obama's personal influence or included in the main event detector.","",
        f"Replay: {REPLAY}","",
    ]
    (OUT/"juncture_report.md").write_text("\n".join(report),encoding="utf-8")
    summary={
        "status":"evaluated" if model.get("status")=="trained" and len(cold)>=3 else "insufficient_evidence",
        "run_id":run_id,
        "commit_sha":commit_sha,
        "replay_command":REPLAY,
        "timeline_events":len(timeline),
        "quarterly_observations":len(rows),
        "domain_state_series_fields":list(rows[0]) if rows else [],
        "main_engine_features":list(FEATURES),
        "presidential_documents":len(documents),
        "obama_documents_in_tenure":observed_obama_docs,
        "pre_2009_baseline_documents":len(benchmark["pre_2009_baseline"]),
        "presidential_benchmark_periods":len(benchmark["all_presidents_descriptive"]),
        "training_anchor_count":sum(anchor["anchor_type"]=="train_precutoff" for anchor in anchors),
        "training_rule":model,
        "cold_test_anchor_count":len(cold),
        "cold_test_detected":found,
        "cold_test_hit_rate":round(found/len(cold),6) if cold else None,
        "cold_test_false_positive_rate":round(fpr,6) if fpr is not None else None,
        "cold_test_control_quarters":metrics["post_training_control_quarters"],
        "zero_event_anomaly_classifications":len(zero_alerts),
        "zero_event_inactive_rule_false_hits":len(zero_rule_hits),
        "training_precursor_nonzero_scores":train_nonzero,
        "training_precursor_rule_hits":train_rule_hits,
        "training_precursor_rows":len(train_precursors),
        "zero_event_quiet_false_alerts":len(zero_quiet_alerts),
        "files":{},
    }
    output_names=(
        "juncture_signals.csv","juncture_precursors.csv","juncture_report.md",
        "presidential_benchmark_obama.csv","presidential_benchmark_obama_comparison.csv",
        "presidential_benchmark_pre_2009.csv","presidential_benchmark_all_presidents.csv",
    )
    for name in output_names:
        path=(OUT/name) if name.startswith("juncture_") else (DATA/name)
        summary["files"][name]=hashlib.sha256(path.read_bytes()).hexdigest()
    input_paths=(
        "data/timeline.csv","data/anchors.csv","data/presidential_documents.csv",
        "data/domain_state_series.csv","scripts/detect_juncture.py",
    )
    summary["inputs"]={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in input_paths}
    canonical="".join(f"{name}:{digest}\n" for name,digest in sorted({**summary["files"],**summary["inputs"]}.items())).encode()
    summary["artifact_sha256"]=hashlib.sha256(canonical).hexdigest()
    summary["artifact_manifest"]="outputs/juncture_artifact_manifest.json"
    manifest={
        "run_id":summary["run_id"],"commit_sha":summary["commit_sha"],"replay_command":REPLAY,
        "inputs":summary["inputs"],"files":summary["files"],"artifact_sha256":summary["artifact_sha256"],
        "hash_definition":"SHA-256 of the canonical sorted input and output path:digest manifest.",
    }
    (OUT/"juncture_artifact_manifest.json").write_text(json.dumps(manifest,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    (OUT/"juncture_summary.json").write_text(json.dumps(summary,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")
    manifest_check=json.loads((OUT/"juncture_artifact_manifest.json").read_text(encoding="utf-8"))
    if summary["run_id"] != run_id or summary["commit_sha"] != commit_sha:
        raise RuntimeError("Juncture summary provenance does not match the evaluated run and commit")
    if manifest_check.get("run_id") != run_id or manifest_check.get("commit_sha") != commit_sha:
        raise RuntimeError("Juncture artifact manifest provenance mismatch")
    print(json.dumps(summary,ensure_ascii=False))
    return 0

if __name__=="__main__":raise SystemExit(run())

if __name__=="__main__":raise SystemExit(run())
