"""Refresh only financial values owned by the synchronized operational source."""
from .finance import _tracker_amount_allocations, _tracker_amount_is_superseded, _period_duplicate_source_ids
from .scope_cleanup import explicit_ipbox_refund_split,SPLIT_TAG
from .scope_policy import is_ipbox_record


def refresh_finance(con,sid,fid,item):
    family_sources=[dict(x) for x in con.execute('SELECT * FROM source_records WHERE family_id=? AND is_current=1',(fid,)) if is_ipbox_record(dict(x))]
    if sid in _period_duplicate_source_ids(family_sources):
        return {'updated':0,'protected':0,'to_review':1}
    nature=str(item.get('amount_nature') or '').casefold()
    if not any(k in nature for k in ('is','rembours','gain','dégrèv','degrev','restitution')) or _tracker_amount_is_superseded(item):
        return {'updated':0,'protected':0,'to_review':1 if item.get('amount') else 0}
    allocations,warning=_tracker_amount_allocations(item.get('amount'),item.get('fiscal_years'))
    result={'updated':0,'protected':0,'to_review':0}
    owned_years=[x['fiscal_year'] for x in con.execute("SELECT fiscal_year FROM case_year_financials WHERE source_record_id=? AND source_type='tracker'",(sid,))]
    if any(year not in allocations for year in owned_years):
        return {'updated':0,'protected':0,'to_review':len(owned_years)}
    splits={}
    for record in family_sources:
        split=explicit_ipbox_refund_split(record)
        if split:splits.setdefault(split['fiscal_year'],[]).append(split)
    for year,amount in allocations.items():
        options=splits.get(str(year),[])
        split=options[0] if options and len({(x['total_amount'],x['ipbox_amount'],x['excluded_credit_amount']) for x in options})==1 else None
        split_applied=bool(split and len(allocations)==1 and not warning and abs(amount-split['total_amount'])<.01)
        if split_applied:amount=split['ipbox_amount']
        existing=con.execute('SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?',(fid,year)).fetchone()
        protected=bool(existing and (existing['source_type']!='tracker' or existing['source_record_id']!=sid or existing['source_case_id'] or existing['document_id'] or str(existing['source_quality'] or '').startswith('human')))
        if existing and SPLIT_TAG in str(existing['amount_note'] or '') and not split_applied:
            result['to_review']+=1
            continue
        if not existing:
            finid=con.execute('INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_quality,source_record_id) VALUES(?,?,?,?,?)',(fid,year,'tracker',item.get('source_quality') or 'tracker_operational',sid)).lastrowid
        else:finid=existing['id']
        if protected:
            result['protected']+=1
        else:
            status=str(item.get('status') or '').casefold();outcome=item.get('issue_outcome') or 'non_qualifie'
            accepted=any(k in status for k in ('rembours','admission totale','accept')) or outcome=='favorable'
            adverse=not accepted and (any(k in status for k in ('rejet','refus','redress')) or outcome=='defavorable')
            values={'is_gain_claimed':amount,'is_gain_at_risk':0 if accepted or adverse else amount,
                    'is_gain_accepted':amount if accepted else 0,'is_gain_refunded':amount if accepted and ('rembours' in status or item.get('refund_date')) else 0,
                    'is_gain_redressed':amount if adverse else 0,'financial_status':'cloture_favorable' if accepted else 'cloture_defavorable' if adverse else 'en_cours',
                    'issue_outcome':outcome,'procedure_type':item.get('procedure_type',''),'current_stage':item.get('stage_code',''),
                    'source_label':item.get('source',''),'amount_note':'Montant de suivi à confirmer par pièce'+(' · '+warning if warning else '')+(' · '+SPLIT_TAG if split_applied else ''),
                    'characteristics':'multi_year_unallocated' if warning else '', 'claim_date':item.get('claim_date',''),'refund_date':item.get('refund_date','')}
            con.execute('UPDATE case_year_financials SET '+','.join(k+'=?' for k in values)+',updated_at=CURRENT_TIMESTAMP WHERE id=?',tuple(values.values())+(finid,))
            result['updated']+=1
        link=con.execute("SELECT id FROM financial_sources WHERE financial_id=? AND source_record_id=? AND source_type='tracker'",(finid,sid)).fetchone()
        if link:
            con.execute("UPDATE financial_sources SET amount=?,amount_kind=?,notes=? WHERE financial_id=? AND source_record_id=? AND source_type='tracker'",(amount,nature,warning,finid,sid))
        else:
            con.execute('INSERT INTO financial_sources(financial_id,source_type,source_label,source_record_id,amount,amount_kind,notes,confidence) VALUES(?,?,?,?,?,?,?,?)',(finid,'tracker',item.get('source',''),sid,amount,nature,warning,.65))
    if not allocations and item.get('amount'):result['to_review']+=1
    # An exercise disappearing from a newer tracker is never silently erased.
    stale=con.execute('SELECT fiscal_year FROM case_year_financials WHERE source_record_id=?',(sid,)).fetchall()
    result['to_review']+=sum(1 for x in stale if x['fiscal_year'] not in allocations)
    return result
