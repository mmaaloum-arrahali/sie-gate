"""Admin preview/apply for recurring ONELAW and LEYTON snapshots."""
from collections import Counter, defaultdict
import hashlib
import json
import re
from pathlib import Path
from .storage import ROOT, db, log
from .xlsx_engine import extract_source_records
from .scope_policy import is_ipbox_record
from .seed import norm_company, ensure_family, extract_tracker_events, reconcile_tracker_geography
from .geo import resolve_admin_geo

SOURCES = {'ONELAW_TRACKER', 'LEYTON_TRACKER'}
FIELDS = ('company','company_norm','siren','fiscal_years','status','administration','tribunal','problematic',
          'comments','lastdate','deadline','amount','amount_nature','source_quality','procedure_type','stage_code',
          'issue_outcome','claim_date','dic_date','refund_date','device')


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(',', ':'))


def _raw(item):
    if 'raw_json' not in item:
        return item
    try:
        return json.loads(item.get('raw_json') or '{}')
    except (ValueError, TypeError):
        return {}


def _key(item):
    raw = _raw(item); extra = raw.get('raw_extra') or {}; source = item.get('source_name') or item.get('source')
    ref = extra.get('ID Complet') if source == 'LEYTON_TRACKER' else extra.get('NOM DOSSIER')
    # Company is included even with a tracker reference: duplicated/mistyped IDs
    # must never move another company's record to a different family.
    company = norm_company(item.get('company') or raw.get('company') or '')
    years = ';'.join(sorted(set(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(item.get('fiscal_years') or '')))))
    identity = [source, company, str(ref).strip()] if ref else [source, company, years]
    return 'sync:'+hashlib.sha256(_json(identity).encode()).hexdigest()


def _facts(item):
    raw = _raw(item)
    return {key: str(item.get(key, raw.get(key, '')) or '').strip() for key in FIELDS}


def _plan(con, filename, content, parsed):
    parsed = parsed if parsed is not None else extract_source_records(content, filename)
    records = [r for r in parsed.get('records', []) if r.get('source') in SOURCES and is_ipbox_record(r)]
    if not records:
        raise ValueError('Aucune ligne IP BOX ONELAW / LEYTON reconnue. Aucun changement appliqué.')
    current = [dict(x) for x in con.execute("SELECT * FROM source_records WHERE source_name IN ('ONELAW_TRACKER','LEYTON_TRACKER') AND is_current=1")]
    by_key=defaultdict(list)
    for item in current:
        by_key[_key(item)].append(item)
    duplicates=Counter(_key(item) for item in records)
    operations=[]; summary={key:0 for key in ('added','updated','unchanged','conflicts','retained')}; touched=set()
    families=[dict(x) for x in con.execute('SELECT id,company_norm,company_display,siren FROM case_families')]
    aliases={x['alias_norm']:x['family_id'] for x in con.execute('SELECT alias_norm,family_id FROM entity_aliases')}
    for item in records:
        key=_key(item); matches=by_key[key]; old=matches[0] if len(matches)==1 else None
        siren_matches=[f for f in families if item.get('siren') and f.get('siren')==item['siren']]
        family_matches=siren_matches or [f for f in families if f['company_norm']==norm_company(item['company']) or f['id']==aliases.get(norm_company(item['company']))]
        old_family=next((f for f in families if old and f['id']==old['family_id']),{})
        old_siren=(old.get('siren') or old_family.get('siren') or '').strip() if old else ''
        wrong_entity=bool(old and ((item.get('siren') and old_siren and str(item['siren']).strip()!=old_siren) or (siren_matches and old['family_id'] not in {f['id'] for f in siren_matches})))
        if item.get('siren') and not siren_matches and any(f.get('siren') and str(f['siren']).strip()!=str(item['siren']).strip() for f in family_matches):wrong_entity=True
        action='conflicts' if duplicates[key]>1 or len(matches)>1 or len(family_matches)>1 or wrong_entity else 'added' if not old else 'unchanged' if _facts(old)==_facts(item) else 'updated'
        if old:touched.add(old['id'])
        summary[action]+=1
        operations.append({'action':action,'key':key,'id':old['id'] if old else None,'family_id':old['family_id'] if old else family_matches[0]['id'] if len(family_matches)==1 else None,
                           'company':item['company'],'year':item.get('fiscal_years',''),'source':item['source'],'line':item.get('source_row'),
                           'before':_facts(old) if old else {},'after':_facts(item),
                           'changes':[k for k in FIELDS if old and _facts(old)[k]!=_facts(item)[k]],'_record':item})
    names={x['source'] for x in records}
    summary['retained']=sum(1 for x in current if x['source_name'] in names and x['id'] not in touched)
    signature=hashlib.sha256(_json({'file':hashlib.sha256(content).hexdigest(),'database':current,'families':families}).encode()).hexdigest()
    return {'filename':Path(filename).name,'sha256':hashlib.sha256(content).hexdigest(),'token':signature,'summary':summary,
            'can_apply':summary['conflicts']==0,'rows':operations}


def _public(plan):
    return {**plan,'rows':[{k:v for k,v in x.items() if not k.startswith('_')} for x in plan['rows']]}


def preview_sync(filename, content, *, parsed=None):
    with db() as con:
        return _public(_plan(con,filename,content,parsed))


def apply_sync(filename, content, token, actor, *, parsed=None, source_dir=None):
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        plan=_plan(con,filename,content,parsed)
        if token!=plan['token']:
            raise ValueError('Le fichier ou le portefeuille a changé. Recalculez l’aperçu avant de confirmer.')
        if not plan['can_apply']:
            raise ValueError('Des identités de lignes sont ambiguës. Corrigez les doublons dans le fichier avant de le synchroniser.')
        folder=Path(source_dir) if source_dir else ROOT/'data'/'sources';folder.mkdir(parents=True,exist_ok=True)
        target=folder/(plan['sha256'][:12]+'_'+Path(filename).name)
        target.write_bytes(content)
        existing=con.execute('SELECT id FROM source_files WHERE sha256=?',(plan['sha256'],)).fetchone()
        try: stored=str(target.relative_to(ROOT))
        except ValueError: stored=str(target)
        sfid=existing['id'] if existing else con.execute('INSERT INTO source_files(filename,stored_path,sha256,record_count,source_type) VALUES(?,?,?,?,?)',(Path(filename).name,stored,plan['sha256'],len(plan['rows']),'tracker_sync')).lastrowid
        financial_refresh={'updated':0,'protected':0,'to_review':0}
        financial_work=[]
        for op in plan['rows']:
            if op['action']=='unchanged':continue
            item=op['_record'];fid=op['family_id'] or ensure_family(con,item['company'],item.get('siren',''))
            values=_facts(item);values.update({'family_id':fid,'source_name':item['source'],
                'source_sheet':str(item.get('source_sheet',''))+' [sync:'+op['key'][5:17]+']','source_row':item.get('source_row',0),
                'source_key':str(item.get('opportunity','')),'business_key':op['key'],'source_file_id':sfid,
                'raw_json':_json(item),'content_hash':hashlib.sha256(_json(_facts(item)).encode()).hexdigest()})
            if op['id']:
                old=dict(con.execute('SELECT * FROM source_records WHERE id=?',(op['id'],)).fetchone())
                con.execute('INSERT INTO source_record_versions(source_record_id,source_file_id,business_key,content_hash,payload_json) VALUES(?,?,?,?,?)',(op['id'],old.get('source_file_id'),old.get('business_key',''),old.get('content_hash',''),_json(old)))
                con.execute('UPDATE source_records SET '+','.join(k+'=?' for k in values)+',last_seen_at=CURRENT_TIMESTAMP WHERE id=?',tuple(values.values())+(op['id'],))
                sid=op['id']
            else:
                values['evidence_weight']=float(item.get('evidence_weight',.35));values['document_state']='tracker_only'
                geo=resolve_admin_geo(administration=item.get('administration',''),tribunal=item.get('tribunal',''))
                values.update({field:geo.get(key,'') for field,key in [('learning_region','learning_region'),('location_region','location_region'),('service_city','city'),('service_address','address'),('service_postcode','postcode'),('geo_status','geo_status')]})
                sid=con.execute('INSERT INTO source_records('+','.join(values)+') VALUES('+','.join('?' for _ in values)+')',tuple(values.values())).lastrowid
            financial_work.append((op,sid,fid,item))
            # Keep all original event IDs and any consultant edits/document links.
            # Only append genuinely new observations from the new snapshot.
            for date,kind,summary in extract_tracker_events(item.get('comments',''),item.get('lastdate',''),item.get('status','')):
                if con.execute('SELECT id FROM case_events WHERE source_record_id=? AND event_date=? AND event_type=? AND summary=?',(sid,date,kind,summary)).fetchone():continue
                con.execute('INSERT INTO case_events(family_id,event_date,event_type,phase,actor,summary,source_record_id,source_tier,confidence,fiscal_years,stage_code) VALUES(?,?,?,?,?,?,?,?,?,?,?)',(fid,date,kind,item.get('status',''),item.get('administration',''),summary,sid,item.get('source_quality','tracker_operational'),float(item.get('evidence_weight',.35)),item.get('fiscal_years',''),item.get('stage_code','')))
        from .tracker_finance import refresh_finance
        for op,sid,fid,item in financial_work:
            financial_result=refresh_finance(con,sid,fid,item)
            op['financial_refresh']=financial_result
            for key,value in financial_result.items():financial_refresh[key]+=value
        protected_geo=[dict(x) for x in con.execute("SELECT * FROM source_records WHERE geo_basis LIKE 'manual%' OR geo_source IN ('human','human_edit')")]
        reconcile_tracker_geography(con)
        geo_fields=('learning_region','location_region','service_address','service_city','service_postcode','geo_basis','geo_confidence','geo_source','geo_status')
        for record in protected_geo:
            con.execute('UPDATE source_records SET '+','.join(k+'=?' for k in geo_fields)+' WHERE id=?',tuple(record[k] for k in geo_fields)+(record['id'],))
    log('trackers_synchronized','source_file',str(sfid),{'actor':actor.get('id'),'sha256':plan['sha256'],'summary':plan['summary']})
    return {**_public(plan),'source_file_id':sfid,'applied':True,'financial_refresh':financial_refresh}
