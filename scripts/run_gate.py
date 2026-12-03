#!/usr/bin/env python3
"""Evidence Gate: schema, source provenance, HTTP access and deterministic content matching."""
from __future__ import annotations
import argparse, csv, json, re, sys, time, html
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT=Path(__file__).resolve().parents[1]; DATA=ROOT/'data'; OUT=ROOT/'outputs'
ALLOWED={
'date_precision':{'day','month','quarter','year','approximate'},
'decision_type':{'formative','exerted','bidirectional'},
'decision_actor':{'Obama','Obama+others','External','Congress','Court','Foreign_Leader','Voters'},
'impact_scope':{'personal','institutional','national','international'},
'category':{'Political','Economic','Social','Security','Legal','Personal'},
'sub_category':{'Speech','Policy','Appointment','Crisis','Legislation','Election','Military_Action','Agreement','Statement','Operation','Withdrawal','Executive_Order','External_Event','Publication','Marriage','Judicial'},
'source_type':{'primary','secondary','archive','biography','institutional_secondary'}}
BANNED_CAUSAL=('أدى إلى','بسبب','نتج عنه','ساهم في','led to','caused by','resulted in','contributed to')
BANNED_EVAL=('فشل','نجح','كارثي','عبقري','failed','succeeded','catastrophic','brilliant')
TRUSTED_SUFFIXES=('.gov','.mil','.edu','.int','.un.org','.archives.gov','.eeoc.gov','.presidency.ucsb.edu')
STOP={'president','presidential','the','and','for','during','with','from','that','this','was','were','his','her','their','united','states','على','في','من','إلى','عن','الذي','التي','الرئيس','باراك','أوباما'}
@dataclass
class Finding:
    id:str; kind:str; status:str; issues:list[str]=field(default_factory=list); warnings:list[str]=field(default_factory=list)
    description:str=''; url:str=''; access:str='not_checked'; match_score:float|None=None; evidence:str=''; archive_url:str=''
class TextExtractor(HTMLParser):
    def __init__(self): super().__init__(); self.parts=[]; self.skip=0
    def handle_starttag(self,tag,attrs):
        if tag in {'script','style','noscript','svg'}: self.skip+=1
    def handle_endtag(self,tag):
        if tag in {'script','style','noscript','svg'} and self.skip: self.skip-=1
    def handle_data(self,data):
        if not self.skip: self.parts.append(data)
def read_csv(path):
    if not path.exists(): return [],[]
    with path.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f); return list(rd),list(rd.fieldnames or [])
def valid_date(v,p):
    v=(v or '').strip()
    try:
        if p=='day':
            if not re.fullmatch(r'\\d{4}-\\d{2}-\\d{2}',v): return False
            date.fromisoformat(v); return True
        if p=='month': return bool(re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',v))
        if p=='quarter': return bool(re.fullmatch(r'\d{4}-Q[1-4]',v))
        if p=='year': return bool(re.fullmatch(r'\d{4}',v))
        if p=='approximate': return bool(v)
    except ValueError: return False
    return False
def tokens(s):
    return {x.casefold() for x in re.findall(r'[A-Za-z][A-Za-z0-9-]{2,}|[\u0600-\u06ff]{3,}|\b\d+(?:-\d+)?\b',s or '') if x.casefold() not in STOP}
def fetch_source(url,timeout=12,max_bytes=2_000_000):
    p=urlparse(url or '')
    if p.scheme not in ('http','https') or not p.hostname: return 'invalid','','invalid HTTP(S) URL'
    try:
        req=Request(url,headers={'User-Agent':'Obama-Juncture-Evidence-Gate/3.0','Accept':'text/html,text/plain,application/pdf;q=0.8'})
        with urlopen(req,timeout=timeout) as r:
            status=getattr(r,'status',200)
            if status<200 or status>=300: return 'unavailable','','HTTP '+str(status)
            ctype=r.headers.get_content_type()
            if ctype=='application/pdf': return 'unreadable','','PDF retrieved but text extraction is not enabled'
            raw=r.read(max_bytes+1)
            if len(raw)>max_bytes: return 'unreadable','','source exceeds 2 MB extraction limit'
            charset=r.headers.get_content_charset() or 'utf-8'
            text=raw.decode(charset,errors='replace')
            if 'html' in ctype:
                parser=TextExtractor(); parser.feed(text); text=' '.join(parser.parts)
            return 'accessible',html.unescape(re.sub(r'\s+',' ',text))[:1_000_000],''
    except Exception as e: return 'unavailable','',f'{type(e).__name__}: {e}'
def registry_map():
    rows,_=read_csv(ROOT/'reference'/'source_registry.csv'); return {r.get('url','').strip():r for r in rows if r.get('url','').strip()}
def source_trust(url,reg):
    host=(urlparse(url).hostname or '').lower(); entry=reg.get(url)
    if entry:
        level=str(entry.get('source_level','')).strip(); typ=str(entry.get('source_type','')).strip()
        if level=='1' and typ in {'primary','archive'}: return 'registered_primary',''
        if level in {'1','2'} and typ in {'institutional_secondary','biography','secondary'}: return 'registered_secondary','source registered as secondary/institutional context; do not treat as primary evidence'
        return 'unverified','registry metadata does not establish a trusted source class'
    if any(host==s.lstrip('.') or host.endswith(s) for s in TRUSTED_SUFFIXES): return 'institutional_unregistered','institutional domain but absent from source registry'
    return 'unverified','source domain is not in the registry or trusted institutional suffix list'
def semantic_match(description,source_text):
    required=tokens(description); present=tokens(source_text); matched=sorted(required & present)
    score=len(matched)/len(required) if required else 0.0
    numeric=re.findall(r'\b\d+(?:-\d+)?\b',description or '')
    source_numbers=re.findall(r'\b\d+(?:-\d+)?\b',source_text or '')
    missing_numbers=sorted({n for n in numeric if n not in source_numbers})
    # Prefer a contiguous 3-6 word phrase from the record as a stronger event-identity anchor.
    words=re.findall(r'[A-Za-z][A-Za-z0-9-]*',description or '')
    source_fold=(source_text or '').casefold(); phrase=''; excerpt=''
    for size in (6,5,4,3):
        for i in range(max(0,len(words)-size+1)):
            candidate=' '.join(words[i:i+size])
            if len(tokens(candidate))>=3 and candidate.casefold() in source_fold:
                phrase=candidate; pos=source_fold.find(candidate.casefold())
                excerpt=(source_text[max(0,pos-100):min(len(source_text),pos+len(candidate)+180)]).strip()
                break
        if phrase: break
    evidence='matched: '+', '.join(matched[:24])+' | missing: '+', '.join(sorted(required-present)[:24])+' | missing numeric anchors: '+', '.join(missing_numbers)
    if phrase: evidence+=' | named phrase matched: '+phrase+' | source excerpt: '+excerpt
    return score,evidence,missing_numbers,bool(phrase)

def inspect_event(row,reg,offline=False):
    issues=[]; warnings=[]; rid=(row.get('event_id') or '').strip(); desc=(row.get('event_description') or '').strip(); url=(row.get('source_url') or '').strip()
    if not rid: issues.append('event_id missing')
    if not desc: issues.append('event_description missing')
    if any(x.casefold() in desc.casefold() for x in BANNED_CAUSAL): issues.append('F1a:causal_wording')
    if any(x.casefold() in desc.casefold() for x in BANNED_EVAL): issues.append('F1b:evaluative_wording')
    if not valid_date(row.get('date',''),(row.get('date_precision') or '').strip()): issues.append('D:invalid_date_or_precision')
    for k,vals in ALLOWED.items():
        if (row.get(k) or '').strip() not in vals: issues.append('C:invalid_'+k)
    if (row.get('interpretation') or '').strip(): issues.append('R6:interpretation_not_empty')
    if len((row.get('included_reason') or '').strip())<16: warnings.append('F4:weak_included_reason')
    if not url: issues.append('source_url missing')
    trust,trust_note=source_trust(url,reg) if url else ('unverified','source URL missing')
    registered_type=(reg.get(url,{}).get('source_type') or '').strip() if url else ''
    declared_type=(row.get('source_type') or '').strip()
    if registered_type and declared_type and registered_type != declared_type: issues.append('source_type does not match source registry')
    if declared_type not in ALLOWED['source_type']: issues.append('invalid/missing source_type')
    if trust in {'unverified'}: warnings.append('F2:unverified_source_domain: '+trust_note)
    elif trust=='registered_secondary': warnings.append('F2:secondary_source: '+trust_note)
    elif trust=='institutional_unregistered': warnings.append('source is institutional but not registered: '+trust_note)
    if offline:
        access='not_checked'; warnings.append('URL/content checks skipped (offline); record cannot pass')
    else:
        access,body,detail=fetch_source(url)
        if access!='accessible': issues.append('source_access_'+access+': '+detail)
        else:
            score,evidence,missing_numbers,phrase_match=semantic_match(desc+' '+((row.get('date') or '')[:4]),body)
            if missing_numbers and not phrase_match: issues.append('source missing exact numeric anchors and named phrase: '+', '.join(missing_numbers))
            if score<0.65: warnings.append(f'F7:low_source_text_overlap:{score:.2f}')
            if score<0.65: issues.append('semantic source support insufficient; manual review required')
    if offline: status='gate:flagged'
    elif access!='accessible': status='gate:quarantined'
    elif issues or warnings: status='gate:flagged'
    else: status='gate:passed'
    return Finding(rid,'event',status,issues,warnings,desc,url,access,locals().get('score'),locals().get('evidence',''))
def inspect_claim(row,reg,offline=False):
    issues=[]; warnings=[]; rid=(row.get('claim_id') or '').strip(); desc=(row.get('claim_statement') or '').strip(); url=(row.get('source_url') or '').strip()
    if not rid: issues.append('claim_id missing')
    if not desc: issues.append('claim_statement missing')
    if any(x.casefold() in desc.casefold() for x in BANNED_CAUSAL): issues.append('F1a:causal_wording')
    if any(x.casefold() in desc.casefold() for x in BANNED_EVAL): issues.append('F1b:evaluative_wording')
    if len((row.get('falsifier') or '').strip())<8: issues.append('falsifier missing/too short')
    optional=['dependent_variable','time_window','counterfactual_hook','expected_outcome_if_supported','expected_outcome_if_refuted']
    missing=[x for x in optional if not (row.get(x) or '').strip()]
    if missing: warnings.append('analytical enrichment missing (non-blocking): '+', '.join(missing))
    if not url: issues.append('source_url missing')
    trust,tn=source_trust(url,reg) if url else ('unverified','source URL missing')
    registered_type=(reg.get(url,{}).get('source_type') or '').strip() if url else ''
    declared_type=(row.get('source_type') or '').strip()
    if registered_type and declared_type and registered_type != declared_type: issues.append('source_type does not match source registry')
    if declared_type not in ALLOWED['source_type']: issues.append('invalid/missing source_type')
    if trust in {'unverified','registered_secondary'}: warnings.append('source trust review: '+tn)
    if offline: access='not_checked'; warnings.append('URL/content checks skipped (offline); record cannot pass')
    else:
        access,body,detail=fetch_source(url)
        if access!='accessible': issues.append('source_access_'+access+': '+detail)
        else:
            score,evidence,missing_numbers,phrase_match=semantic_match(desc,body)
            if missing_numbers and not phrase_match: issues.append('source missing exact numeric anchors and named phrase: '+', '.join(missing_numbers))
            if score<0.65: issues.append('semantic source support insufficient; manual review required'); warnings.append(f'F7:low_source_text_overlap:{score:.2f}')
    status='gate:flagged' if offline else ('gate:quarantined' if access!='accessible' else ('gate:flagged' if issues or warnings else 'gate:passed'))
    return Finding(rid,'claim',status,issues,warnings,desc,url,access,locals().get('score'),locals().get('evidence',''))
def write_outputs(results):
    OUT.mkdir(exist_ok=True); counts=Counter(r.status for r in results); total=len(results); passed=counts['gate:passed']
    now=time.strftime('%Y-%m-%d %H:%M:%S UTC',time.gmtime()); flags=Counter(x for r in results for x in r.issues+r.warnings)
    lines=['# Evidence Gate Summary','',f'Generated: {now}',f'Records: {total}',f'Passed: {passed}/{total} ({passed/total if total else 0:.1%})','','## Status distribution','| Status | Count |','|---|---:|']
    lines += [f'| {k} | {v} |' for k,v in sorted(counts.items())]
    lines += ['','## Findings','| Record | Kind | Status | Issues / warnings |','|---|---|---|---|']
    for r in results: lines.append(f'| {r.id or "MISSING"} | {r.kind} | {r.status} | {"; ".join(r.issues+r.warnings) or "—"} |')
    lines += ['','## Interpretation boundary','- passed means schema/date/wording, trusted source classification, HTTP access, and deterministic text-overlap checks passed.','- Text overlap is not proof of historical truth; human source adjudication and corroboration remain separate.','- Offline records are never passed. Claims are never promoted into timeline.']
    (OUT/'gate_summary.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    report=['# Evidence Gate Detailed Report','',f'Generated: {now}']
    for r in results:
        report += ['',f'## {r.id or "MISSING"} — {r.kind} — {r.status}',f'- Description: {r.description}',f'- Source: {r.url or "NOT_FOUND"}',f'- HTTP status: {r.access}',f'- Text overlap: {r.match_score if r.match_score is not None else "NOT_CHECKED"}',f'- Evidence: {r.evidence or "NOT_CHECKED"}',f'- Issues: {"; ".join(r.issues) or "None"}',f'- Warnings: {"; ".join(r.warnings) or "None"}']
    (OUT/'gate_report.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    with (OUT/'gate_results.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['record_id','kind','status','source_access','match_score','issues','warnings','source_url','evidence']); w.writeheader()
        for r in results: w.writerow({'record_id':r.id,'kind':r.kind,'status':r.status,'source_access':r.access,'match_score':r.match_score if r.match_score is not None else '', 'issues':'; '.join(r.issues),'warnings':'; '.join(r.warnings),'source_url':r.url,'evidence':r.evidence})
    (OUT/'labels.json').write_text(json.dumps({'statuses':dict(counts),'flags':dict(flags)},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def persist(results):
    lookup={(r.kind,r.id):r for r in results}
    for file,kind,idcol in [('timeline.csv','event','event_id'),('investigation_queue.csv','claim','claim_id')]:
        path=DATA/file; rows,fields=read_csv(path)
        if not fields: continue
        if kind=='event':
            for c in ['gate_status','gate_notes']:
                if c not in fields: fields.append(c)
        elif 'status' not in fields: fields.append('status')
        for row in rows:
            r=lookup.get((kind,(row.get(idcol) or '').strip()))
            if not r: continue
            if kind=='event': row['gate_status']=r.status.removeprefix('gate:'); row['gate_notes']='; '.join(r.issues+r.warnings)
            else: row['status']=r.status.removeprefix('gate:')
        with path.open('w',encoding='utf-8',newline='') as f:
            w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n'); w.writeheader(); w.writerows(rows)
def main():
    ap=argparse.ArgumentParser(); mode=ap.add_mutually_exclusive_group(); mode.add_argument('--write',action='store_true'); mode.add_argument('--dry-run',action='store_true'); ap.add_argument('--offline',action='store_true'); a=ap.parse_args()
    ev,_=read_csv(DATA/'timeline.csv'); cl,_=read_csv(DATA/'investigation_queue.csv'); reg=registry_map()
    results=[inspect_event(x,reg,a.offline) for x in ev]+[inspect_claim(x,reg,a.offline) for x in cl]
    ids=[r.id for r in results if r.id]; dups=[x for x,n in Counter(ids).items() if n>1]
    if dups: print('Duplicate record IDs: '+', '.join(dups),file=sys.stderr); return 2
    write_outputs(results)
    if a.write: persist(results)
    counts=Counter(r.status for r in results); print(json.dumps({'records':len(results),'statuses':dict(counts),'mode':'write' if a.write else 'dry-run'},ensure_ascii=False))
    # strict gate: any non-passed record blocks CI
    return 1 if any(r.status!='gate:passed' for r in results) else 0
if __name__=='__main__': sys.exit(main())
