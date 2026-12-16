"""Deterministic exchange-source comparisons, never a model's independent review."""
import json
import re
import argparse
from datetime import datetime
from server import research_store as store
from server.fundamental import DB,ROOT,workbench,document_text
from tools.epc_backfill import Acquisition

OUTPUT=ROOT/'runtime/historical/epc-corroboration.json'


def normalized(value):return re.sub(r'[^a-z0-9]','',value.lower())


def exchange_time(value):
    return datetime.strptime(value,'%d-%b-%Y %H:%M:%S').replace(tzinfo=__import__('zoneinfo').ZoneInfo('Asia/Kolkata')).isoformat()


def exact_document_match(original,other,amount=None):
    """Only complete original text or every original page matched in order.

    Shared boilerplate, filenames, semantic similarity or a shared amount alone
    cannot establish identity. Failing this comparison is not a disproof.
    """
    body,pages=original;other_body,other_pages=other
    a,b=normalized(body),normalized(other_body)
    if len(a)>=150 and a in b:return 'complete_original_text_contained'
    wanted=[normalized(p) for p in pages if normalized(p)]
    actual=[normalized(p) for p in other_pages if normalized(p)]
    cursor=0
    for page in wanted:
        found=next((i for i in range(cursor,len(actual)) if actual[i]==page),None)
        if found is None:break
        cursor=found+1
    else:
        if wanted and sum(map(len,wanted))>=150:return 'every_original_page_equal_in_order'
    return None


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--financial-only',action='store_true');args=parser.parse_args()
    value=workbench();rows=value['events'];manifest=json.loads((ROOT/'runtime/historical/epc-verification-sources.json').read_text())
    acq=Acquisition(DB);metadata={};sources={};actions={}
    with store.connect(DB,readonly=True) as db:
        for s in manifest['sources']:
            if s['kind']=='exchange_calendar':continue
            v=json.loads(bytes(db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(s['sha256'],)).fetchone()[0]))
            sources[(s['company'],s['kind'])]=s
            (metadata if s['kind']=='exchange_announcements' else actions)[s['company']]=v
    result={'version':'exchange-corroboration-v1','built_at':store.stamp(),'source_manifest_sha256':store.fingerprint(manifest),
      'events':[],'errors':[],'financial_sources':[],'not_independent_financial_review':True,'attachment_request_bound':90}
    if OUTPUT.exists():
        result['previous_payload_sha256']=store.artifact(DB,'signaldesk:corroboration-ledger',OUTPUT.read_bytes(),'application/json')
        if args.financial_only:result['events']=json.loads(OUTPUT.read_text())['events']
    cache={};requests=0
    def attachment(url,company):
        nonlocal requests
        if url in cache:return cache[url]
        if requests>=90:raise ValueError('Explicit 90 attachment request bound reached')
        requests+=1
        body,ctype,reused=acq.fetch(url,reuse=True)
        sid='exchange-copy-'+store.fingerprint([url,store.fingerprint(body)])[:22]
        with store.connect(DB,readonly=True) as db:
            existing=db.execute('SELECT metadata FROM research_sources WHERE id=?',(sid,)).fetchone()
        metadata=json.loads(existing[0]) if existing else {'company':company,'collection_purpose':'existing_record_corroboration'}
        sha=store.source(DB,sid,'exchange_corroboration_attachment',url,body,metadata,ctype)
        parsed=document_text(body,ctype)
        cache[url]=({'id':sid,'sha256':sha,'url':url,'reused':reused},parsed)
        return cache[url]
    selected=[r for r in rows if r['eligibility']=='provisional']
    selected.sort(key=lambda r:(bool(r['features']['missing']) or any(f.startswith('stale_') for f in r['flags']),r['event']['public_at'],r['id']))
    if args.financial_only:selected=[]
    with store.connect(DB,readonly=True) as db:
        for r in selected:
            e=r['event'];company=e['company']
            if company not in metadata:continue
            entry={'event_id':r['id'],'company':company,'pdf_day':e['pdf_date'],'event_source_sha256':e['source_sha256'],
                   'source_event_binding':store.fingerprint({k:e[k] for k in ('source_sha256','company','pdf_date','order_value_cr')}),
                   'exchange_identity_corroborated':False,'candidate_records':[]}
            try:
                original=db.execute('SELECT a.content,a.content_type FROM research_sources s JOIN research_artifacts a USING(sha256) WHERE s.id=?',(e['source_id'],)).fetchone()
                original=document_text(bytes(original[0]),original[1])
                if len(original[1])>=12 and bytes(db.execute('SELECT content FROM research_artifacts WHERE sha256=?',(e['source_sha256'],)).fetchone()[0]).startswith(b'%PDF'):
                    raise ValueError('Bounded PDF text may be incomplete; full-document identity review required')
                candidates=[a for a in metadata[company] if a.get('symbol')==company and a.get('an_dt') and exchange_time(a['an_dt'])[:10]==e['pdf_date'] and re.search(r'press release|orders?|contracts?|award',a.get('desc','')+' '+a.get('attchmntText',''),re.I)]
                for item in candidates[:3]:
                    record={'exchange_record_id':str(item.get('seq_id')),'metadata_source_sha256':sources[(company,'exchange_announcements')]['sha256'],
                            'metadata_source_url':sources[(company,'exchange_announcements')]['url'],'exchange_published_at':exchange_time(item.get('exchdisstime') or item['an_dt']),
                            'title':item.get('attchmntText'),'attachment_url':item.get('attchmntFile')}
                    try:
                        source,other=attachment(item['attchmntFile'],company)
                        record.update(attachment=source,content_match=exact_document_match(original,other,e['order_value_cr']))
                        if record['content_match']:
                            entry['exchange_identity_corroborated']=True;entry['matched_record']=record
                    except Exception as error:record['error']=str(error)[:300]
                    entry['candidate_records'].append(record)
                o=r['outcomes'].get('1D')
                if o and company in actions:
                    overlaps=[a for a in actions[company] if a.get('symbol')==company and a.get('exDate') and o['entry_day']<=datetime.strptime(a['exDate'],'%d-%b-%Y').date().isoformat()<=o['exit_day']]
                    entry['corporate_action_window']={'entry_day':o['entry_day'],'exit_day':o['exit_day'],'observed_actions':overlaps,
                        'no_action_in_reported_window':not overlaps,'source_sha256':sources[(company,'exchange_corporate_actions')]['sha256'],
                        'source_url':sources[(company,'exchange_corporate_actions')]['url'],'adjusted_price_series_verified':False,
                        'caveat':'Official query response, not a guarantee of complete revision history or adjusted series.'}
            except Exception as error:entry['error']=str(error)[:400]
            result['events'].append(entry)
            OUTPUT.write_text(json.dumps(result,indent=2),encoding='utf-8')
            print(company,e['pdf_date'],'exact exchange match',entry['exchange_identity_corroborated'],flush=True)
    if args.financial_only:
        grouped={}
        for r in rows:
            if r['eligibility']!='provisional' or r['features']['missing'] or any(f.startswith('stale_') for f in r['flags']):continue
            for f in r['facts'].values():grouped.setdefault((f['company'],f['public_at'][:10],f['source_sha256']),{})[f['id']]=f
        for (company,day,sha),group in grouped.items():
            batch={'company':company,'public_day':day,'issuer_source_sha256':sha,'facts':[],'candidate_records':[]}
            # Issuer CMS posting can lag the original filing. Search at most
            # seven earlier calendar days; never rewrite fact availability from
            # this candidate search or from a filename.
            candidates=[a for a in metadata.get(company,[]) if a.get('symbol')==company and a.get('an_dt') and 0<=(datetime.fromisoformat(day).date()-datetime.fromisoformat(exchange_time(a['an_dt'])).date()).days<=7 and re.search(r'press release|financial results|outcome of.{0,8}board|outcome of.{0,5}meeting|investor presentation',a.get('desc','')+' '+a.get('attchmntText',''),re.I)]
            candidates.sort(key=lambda a:exchange_time(a['an_dt']),reverse=True)
            for item in candidates[:3]:
                try:
                    source,parsed=attachment(item['attchmntFile'],company)
                    text=normalized(parsed[0]);matches=[f['id'] for f in group.values() if len(normalized(f['evidence']))>=10 and normalized(f['evidence']) in text]
                    batch['candidate_records'].append({'attachment':source,'exchange_record_id':str(item.get('seq_id')),
                      'exchange_published_at':exchange_time(item.get('exchdisstime') or item['an_dt']),
                      'metadata_source_sha256':sources[(company,'exchange_announcements')]['sha256'],'exact_quoted_fact_ids':matches})
                except Exception as error:batch['candidate_records'].append({'url':item.get('attchmntFile'),'error':str(error)[:300]})
            batch['facts']=[{'id':f['id'],'metric':f.get('reported_metric',f['metric']),'value':f['value'],'period_end':f['period_end'],'evidence':f['evidence']} for f in group.values()]
            result['financial_sources'].append(batch)
            OUTPUT.write_text(json.dumps(result,indent=2),encoding='utf-8')
            print('financial-source comparison',company,day,len(batch['candidate_records']),flush=True)
    result['attachment_requests']=requests
    OUTPUT.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({'events_checked':len(result['events']),'exact_exchange_matches':sum(e['exchange_identity_corroborated'] for e in result['events']),'attachment_requests':requests}))


if __name__=='__main__':main()
