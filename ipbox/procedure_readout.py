"""Read-only procedure interpretation by individual family and fiscal year.

No mutation of source events. Later steps can mark a DIC as apparently
superseded but never prove a legal closure without terminal documentation.
"""
from __future__ import annotations
from collections import Counter
import re
import json
from .journey_engine import build_family_journeys
from .procedure_truth import validated_document_years, normalize_procedure
from .procedure_orchestrator import orchestrate_evidence
from .scope_policy import is_ipbox_record
from .storage import rows
from .question_intelligence import question_signature

_RTS={'DIC':{'dic_request','dic_exchange','dic_response','dic_project_rejection','dic_project_response'},
      'CF':{'cf_request','cf_proposal','cf_observations','cf_admin_response','cf_rh1','cf_rh2','cf_final','cf_collection'},
      'RPC':{'rpc_preparation','rpc_filed','rpc_instruction','rpc_decision'}}
_CLOSED={'DIC':{'dic_decision'},'CF':{'cf_final','cf_collection','cf_collection_notice'},'RPC':{'rpc_decision'}}
_TECH=('Technique · originalité','Technique · nature des travaux')
_FIN=('Finance · revenus / ventilation','Finance · calculs / dépenses / Nexus','Comptabilité / traçabilité')

def _process_stage(e):
    return str(e.get('stage_code_canonical') or e.get('stage_code') or e.get('event_type') or '').strip().lower()

def procedure_readout(family_id: str, year: str='') -> dict:
    j=build_family_journeys(family_id)
    allproc=j.get('processes') or []
    docs=rows('''SELECT d.id document_id,d.filename,da.stage_code,da.structured_json,da.fiscal_years,c.procedure_type,c.validated,c.fiscal_years case_years
        FROM documents d JOIN cases c ON c.id=d.case_id
        LEFT JOIN document_analysis da ON da.document_id=d.id
        WHERE c.family_id=?''',(family_id,))
    steps = []
    if rows("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sg_steps'"):
        steps = [s for s in rows('SELECT * FROM sg_steps WHERE family_id=? ORDER BY fiscal_year,procedure_type,round_number,date,id',(family_id,)) if is_ipbox_record(s)]
    attached, rounds, pending_docs, pending_rounds = orchestrate_evidence(allproc, docs, steps, year)
    found=[]
    for p in allproc:
        typ=normalize_procedure(p.get('type'))
        if typ not in ('DIC','CF','RPC','CONTENTIEUX','RESCRIT'):continue
        pyears=[str(x) for x in (p.get('years') or []) if str(x)]
        if year and year not in pyears:continue
        evs=[e for e in p.get('events') or [] if not year or not e.get('fiscal_years')
             or year in validated_document_years(e['fiscal_years'])]
        # Deduplicate by real event id for round counts, never by stage label.
        stages=[];seen=set()
        for ev in evs:
            ident=str(ev.get('id') or '')
            if not ident or ident in seen or ev.get('synthetic_anchor'):continue
            seen.add(ident);st=_process_stage(ev)
            if st:
                stages.append({'event_id':ident,'stage':st,'date':ev.get('event_date') or '',
                    'label':str(ev.get('summary') or ev.get('phase') or '')[:230]})
        counts=Counter(s['stage'] for s in stages)
        confirmed_end=any(k in _CLOSED.get(typ,set()) for k in counts)
        has_pr=typ=='CF' and (counts.get('cf_proposal',0)>0 or any(re.search(r'\bPR\b|proposition de rectification',t.get('label') or '',flags=re.I) for t in stages))
        relevant_docs=[];theme_counts=Counter();theme_proposals=Counter()
        process_docs = attached[p['id']]
        for d in process_docs:
            relevant_docs.append({'id':d['document_id'],'filename':d['filename'],'stage':d.get('stage_code') or ''})
            try:structured=json.loads(d.get('structured_json') or '{}')
            except (ValueError,TypeError):structured={}
            # Auto extracted questions are NOT yet validated in the current corpus.
            qs=structured.get('question_requests') or {}
            for item in qs.get('questions') or []:
                for t in item.get('themes') or []:theme_proposals[t]+=1
        # Verified questions only, named by exact family/document reference.
        review_ids=[d['id'] for d in relevant_docs]
        confirmed_questions=0
        if review_ids:
            marks=','.join('?' for _ in review_ids)
            checks={x['signature']:x['verdict'] for x in rows(
                f'SELECT signature,verdict FROM document_question_reviews WHERE document_id IN ({marks})',tuple(review_ids))}
            for d in process_docs:
                try:structured=json.loads(d.get('structured_json') or '{}')
                except (ValueError,TypeError):structured={}
                for question in (structured.get('question_requests') or {}).get('questions') or []:
                    for theme in question.get('themes') or []:
                        for scheme in question.get('dispositifs') or ['PÉRIMÈTRE NON PRÉCISÉ']:
                            sig=question_signature(d['document_id'],question.get('page'),theme,scheme,question.get('passage'))
                            if checks.get(sig)=='confirmed':
                                theme_counts[theme]+=1;confirmed_questions+=1
        kind='À déterminer · demandes non vérifiées'
        technical=sum(v for k,v in theme_counts.items() if k in _TECH)
        finance=sum(v for k,v in theme_counts.items() if k in _FIN)
        if technical and finance:kind='Mixte · technique et financier (validé)'
        elif technical:kind='Technique (validé)'
        elif finance:kind='Financier (validé)'
        found.append({'process_id':p.get('id'),'type':typ,'years':pyears,'stage_occurrences':stages,
                      'rounds':len(stages),'stage_count':len(stages),'numbered_rounds':rounds[p['id']],'by_stage':dict(counts),'closed_documented':confirmed_end,
                      'closure':'clôture établie par étape terminale' if confirmed_end else 'à apprécier : aucune étape terminale confirmée',
                      'pr':has_pr,
                      'pr_nature':'Rectification proposée ; nature totale / partielle et montant à vérifier' if has_pr else '',
                      'documents':relevant_docs,'request_theme':kind,
                      'unreviewed_request_themes':dict(theme_proposals),
                      'request_confirmation_count':confirmed_questions})
    return {'family_id':family_id,'year':year,'processes':found,
            'unassigned_documents':pending_docs,'unassigned_rounds':pending_rounds,
            'method':'Étapes propres à chaque voie et chaque exercice. Une demande répétée est conservée. Les propositions techniques/financières non validées ne deviennent ni catégories définitives, ni motifs de rejet. PR = rectification proposée, et non redressement devenu définitif.'}
