#!/usr/bin/env python3
"""Fetch document-level Federal Register Presidential Documents for a separate benchmark."""
from __future__ import annotations
import csv, json, time
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"data"/"presidential_documents.csv"
API="https://www.federalregister.gov/api/v1/documents.json"
SOURCE_ID="SRC-054"
SOURCE_URL=API
START=date(1994,1,1)
END=date(2026,9,30)
USER_AGENT="Obama-Juncture-Research/2.0 (reproducible presidential-document benchmark)"

def fetch_year(year):
    year_start=max(START,date(year,1,1)); year_end=min(END,date(year,12,31))
    if year_start>year_end: return []
    documents=[]; page=1; total_pages=None
    while total_pages is None or page<=total_pages:
        params=[
            ("conditions[type][]","PRESDOCU"),
            ("conditions[publication_date][gte]",year_start.isoformat()),
            ("conditions[publication_date][lte]",year_end.isoformat()),
            ("per_page","1000"),("page",str(page)),("order","oldest"),
            ("fields[]","document_number"),("fields[]","publication_date"),
            ("fields[]","president"),("fields[]","subtype"),
            ("fields[]","title"),("fields[]","html_url"),
        ]
        url=API+"?"+urlencode(params)
        request=Request(url,headers={"User-Agent":USER_AGENT,"Accept":"application/json"})
        with urlopen(request,timeout=60) as response:
            payload=json.loads(response.read().decode("utf-8"))
        results=payload.get("results")
        if not isinstance(results,list):
            raise RuntimeError(
                f"Federal Register API response lacks results for {year}; "
                f"keys={sorted(payload)}; errors={payload.get('errors')}; message={payload.get('message')}"
            )
        documents.extend(results)
        total_pages=int(payload.get("total_pages",page))
        if total_pages>2:
            raise RuntimeError(
                f"Annual Presidential Document query for {year} exceeds 2,000 results "
                f"({total_pages} pages); split this year into smaller date ranges."
            )
        if not results: break
        page+=1
        if page<=total_pages: time.sleep(0.15)
    return documents

def fetch_all():
    documents=[]
    for year in range(1994,2027):
        year_docs=fetch_year(year)
        documents.extend(year_docs)
        print(f"Fetched {year}: {len(year_docs)} Presidential Documents",flush=True)
        time.sleep(0.1)
    return documents

def build_rows(documents,extracted_at=None):
    extracted_at=extracted_at or datetime.now(timezone.utc).replace(microsecond=0).isoformat()
    rows=[]; seen={}
    for doc in documents:
        document_id=(doc.get("document_number") or "").strip()
        if not document_id: raise RuntimeError("Federal Register Presidential Document missing document_number")
        publication_date=(doc.get("publication_date") or "").strip()
        if not publication_date: raise RuntimeError(f"Federal Register document {document_id} missing publication_date")
        published=date.fromisoformat(publication_date[:10])
        if not START<=published<=END: continue
        president_value=doc.get("president")
        if isinstance(president_value,str):
            president=president_value.strip()
            president_identifier=""
        elif isinstance(president_value,dict):
            president=(president_value.get("name") or "").strip()
            president_identifier=(president_value.get("identifier") or "").strip()
            if not president:
                raise RuntimeError(
                    f"Federal Register document {document_id} has malformed president object; "
                    f"keys={sorted(president_value)}"
                )
        else:
            raise RuntimeError(
                f"Federal Register document {document_id} has unsupported president field type: "
                f"{type(president_value).__name__}"
            )
        if not president: raise RuntimeError(f"Federal Register document {document_id} missing president attribution")
        identity=(president_identifier,president)
        candidate={
            "document_id":document_id,"president":president,
            "president_identifier":president_identifier,
            "publication_date":published.isoformat(),
            "subtype":(doc.get("subtype") or "").strip(),
            "title":(doc.get("title") or "").strip(),
            "source_url":(doc.get("html_url") or SOURCE_URL).strip(),
            "source_id":SOURCE_ID,"query_start":START.isoformat(),
            "query_end":END.isoformat(),"extracted_at":extracted_at,
        }
        if document_id in seen:
            previous_identity,previous_index=seen[document_id]
            if previous_identity!=identity:
                raise RuntimeError(f"Conflicting duplicate Federal Register document number: {document_id}")
            previous_date=date.fromisoformat(rows[previous_index]["publication_date"])
            if published<previous_date:
                rows[previous_index]=candidate
            continue
        seen[document_id]=(identity,len(rows))
        rows.append(candidate)
    rows.sort(key=lambda row:(row["publication_date"],row["document_id"]))
    if not rows:
        raise RuntimeError("Federal Register returned no Presidential Documents; refusing an empty successful benchmark.")
    return rows

def main():
    rows=build_rows(fetch_all())
    fields=[
        "document_id","president","president_identifier","publication_date","subtype","title","source_url",
        "source_id","query_start","query_end","extracted_at",
    ]
    OUT.parent.mkdir(exist_ok=True)
    with OUT.open("w",encoding="utf-8",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=fields,lineterminator="\n")
        writer.writeheader();writer.writerows(rows)
    presidents=sorted({row["president"] for row in rows})
    print(json.dumps({
        "source":"Federal Register API Presidential Documents","source_id":SOURCE_ID,
        "president_filter":None,"document_count":len(rows),"presidents":presidents,
        "first_publication_date":rows[0]["publication_date"],"last_publication_date":rows[-1]["publication_date"],
        "period_start":START.isoformat(),"period_end":END.isoformat(),
        "output":"data/presidential_documents.csv","detector_input":False,
    },ensure_ascii=False))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
