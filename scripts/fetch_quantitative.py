#!/usr/bin/env python3
"""Fetch point-in-time-safe quarterly counts of Barack Obama Federal Register Presidential Documents."""
from __future__ import annotations
import csv, json, time
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"data"/"quantitative_observations.csv"
API="https://www.federalregister.gov/api/v1/documents.json"
SOURCE_ID="SRC-054"
SOURCE_URL=API
PRESIDENT_SLUG="barack-obama"
START=date(1994,1,1)
END=date(2026,9,30)
VARIABLES=("presidential_document_count","executive_order_count","proclamation_count","presidential_memorandum_count","other_presidential_document_count")

def quarter_key(value):
    d=date.fromisoformat(value[:10])
    return f"{d.year}-Q{(d.month-1)//3+1}"
def quarter_end(key):
    year=int(key[:4]); q=int(key[-1]); month=q*3
    return date(year,month,30 if month in (6,9) else (31 if month in (3,12) else 30))
def document_class(value):
    v=(value or "").casefold().replace("_"," ").replace("-"," ")
    if "executive order" in v: return "executive_order"
    if "proclamation" in v: return "proclamation"
    if "memorandum" in v: return "presidential_memorandum"
    return "other_presidential_document"
def fetch_all():
    """Fetch one calendar year per API query so no query crosses the 2,000-result cap."""
    documents=[]
    for year in range(2009,2018):
        year_start=date(year,1,1)
        year_end=date(year,12,31)
        if year_start<START: year_start=START
        if year_end>END: year_end=END
        page=1; pages=None
        while pages is None or page<=pages:
            params=[
                ("conditions[type][]","PRESDOCU"),
                ("conditions[president][]",PRESIDENT_SLUG),
                ("conditions[publication_date][gte]",year_start.isoformat()),
                ("conditions[publication_date][lte]",year_end.isoformat()),
                ("per_page","1000"),("page",str(page)),("order","oldest"),
                ("fields[]","document_number"),("fields[]","publication_date"),
                ("fields[]","subtype"),("fields[]","title"),
            ]
            url=API+"?"+urlencode(params)
            request=Request(url,headers={"User-Agent":"Obama-Juncture-Research/1.0 (reproducible historical series)","Accept":"application/json"})
            with urlopen(request,timeout=60) as response:
                payload=json.loads(response.read().decode("utf-8"))
            results=payload.get("results")
            if not isinstance(results,list):
                raise RuntimeError(f"Federal Register API response lacks results for {year}; keys={sorted(payload)}; errors={payload.get('errors')}; message={payload.get('message')}")
            documents.extend(results)
            pages=int(payload.get("total_pages",page))
            if pages>2:
                raise RuntimeError(f"Annual Federal Register query for {year} unexpectedly exceeds 2,000 results ({pages} pages)")
            if not results: break
            page+=1
            if page<=pages: time.sleep(0.15)
        print(f"Fetched {year}: {sum(1 for d in documents if d.get('publication_date','').startswith(str(year)))} documents",flush=True)
    return documents
def build_rows(documents):
    counts=Counter()
    seen=set()
    for doc in documents:
        published=doc.get("publication_date")
        if not published: raise RuntimeError("Presidential document missing publication_date")
        d=date.fromisoformat(published[:10])
        if not START<=d<=END: continue
        number=doc.get("document_number")
        if number and number in seen: continue
        if number: seen.add(number)
        q=quarter_key(published)
        counts[(q,"presidential_document_count")]+=1
        counts[(q,document_class(doc.get("subtype")))]+=1
    rows=[]
    year=1994; quarter=1
    while (year,quarter)<=(2026,3):
        q=f"{year}-Q{quarter}"
        total=counts[(q,"presidential_document_count")]
        sub=sum(counts[(q,v)] for v in ("executive_order","proclamation","presidential_memorandum"))
        values={
            "presidential_document_count":total,
            "executive_order_count":counts[(q,"executive_order")],
            "proclamation_count":counts[(q,"proclamation")],
            "presidential_memorandum_count":counts[(q,"presidential_memorandum")],
            "other_presidential_document_count":max(0,total-sub),
        }
        asof=quarter_end(q).isoformat()+"T23:59:59Z"
        for variable in VARIABLES:
            rows.append({
                "observation_id":f"FR-{q}-{variable.upper()}",
                "period":q,"variable":variable,"value":values[variable],"unit":"documents",
                "source_id":SOURCE_ID,"source_url":SOURCE_URL,"as_of_timestamp":asof,
                "temporal_admissibility":("published_by_period_end; detector_uses_one_quarter_lag" if 2009<=year<=2017 else "published_by_period_end_structural_zero; Obama_not_in_office"),
                "used_in_detector":"true",
                "notes":("Federal Register API filter: president=barack-obama; type=PRESDOCU; grouped by publication_date; detector applies a one-quarter lag." if 2009<=year<=2017 else "Structural zero: Barack Obama was not President during this quarter; the Obama-only Federal Register filter therefore yields no Presidential Documents."),
            })
        quarter+=1
        if quarter==5: year+=1; quarter=1
    expected=131*len(VARIABLES)
    if len(rows)!=expected: raise RuntimeError(f"Expected {expected} quarterly observations, got {len(rows)}")
    if sum(1 for r in rows if r["variable"]=="presidential_document_count" and int(r["value"])>0)<20:
        raise RuntimeError("Federal Register response appears incomplete: fewer than 80 active quarters")
    return rows
def main():
    documents=fetch_all()
    rows=build_rows(documents)
    fields=["observation_id","period","variable","value","unit","source_id","source_url","as_of_timestamp","temporal_admissibility","used_in_detector","notes"]
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w",encoding="utf-8",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader();writer.writerows(rows)
    print(json.dumps({"source":"Federal Register API Obama Presidential Documents","president_filter":PRESIDENT_SLUG,"documents":len(documents),"quarterly_periods":131,
        "variables":len(VARIABLES),"observations":len(rows),"used_in_detector":True,
        "lag":"one completed quarter","first_period":"1994-Q1","last_period":"2026-Q3","fetched_years":"2009-2017","structural_zero_periods":"1994-Q1–2008-Q4 and 2017-Q2–2026-Q3"},ensure_ascii=False))
if __name__=="__main__": main()
