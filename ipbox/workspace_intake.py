"""Explicit consultant-created dossiers and rounds; no inferred money or outcomes."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import date

from .journey_engine import PROCESS_DEFS
from .seed import norm_company
from .storage import db
from .activity import classify
from .admin_units import inspector_affiliation, form_label


class IntakeConflict(ValueError):
    def __init__(self, message, family_id=''):
        super().__init__(message)
        self.family_id = family_id


def create_intake(payload, actor, *, scoped=False):
    if not isinstance(payload, dict):
        raise ValueError('Le formulaire transmis est invalide.')
    request_id = str(payload.get('request_id') or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,120}', request_id):
        raise ValueError('Identifiant de demande invalide. Rechargez le formulaire.')
    procedure = str(payload.get('procedure') or '').upper()
    if procedure not in {'CF', 'DIC', 'RPC', 'RESCRIT'}:
        raise ValueError('Choisissez CF, DIC, RPC ou demande d’avis / rescrit.')
    raw_years = str(payload.get('fiscal_years') or '').strip()
    if not re.fullmatch(r'20\d{2}(?:\s*[,;|+]\s*20\d{2})*', raw_years):
        raise ValueError('Indiquez les exercices concernés : 2023 ou 2023;2024, sans date ni année supposée.')
    years = ';'.join(sorted(set(re.findall(r'20\d{2}', raw_years))))
    stage = str(payload.get('stage_code') or {'CF': 'cf_start', 'DIC': 'dic_request', 'RPC': 'rpc_preparation','RESCRIT':'rescrit_preparation'}[procedure])
    stages = dict((code, label) for code, label, _ in PROCESS_DEFS[procedure]['stages'])
    if stage not in stages:
        raise ValueError('Cette étape ne correspond pas à la procédure sélectionnée.')
    event_date = str(payload.get('event_date') or '').strip()
    if event_date:
        try:
            parsed = date.fromisoformat(event_date)
            if parsed.isoformat() != event_date or not 1990 <= parsed.year <= 2100:
                raise ValueError()
        except ValueError:
            raise ValueError('Date de l’étape invalide.') from None
    fid = str(payload.get('family_id') or '').strip()
    company = str(payload.get('company') or '').strip() if not fid else ''
    siren = re.sub(r'\s+', '', str(payload.get('siren') or '')) if not fid else ''
    if not fid and (len(company) < 2 or len(company) > 250 or not norm_company(company)):
        raise ValueError('Renseignez le nom de la société.')
    if siren and not re.fullmatch(r'\d{9}', siren):
        raise ValueError('Le SIREN doit comporter 9 chiffres.')
    summary = str(payload.get('summary') or stages[stage]).strip()
    if not summary or len(summary) > 12000:
        raise ValueError('La description doit contenir de 1 à 12 000 caractères.')
    values = {'family_id': fid, 'company': company, 'siren': siren, 'procedure': procedure,
              'fiscal_years': years, 'stage_code': stage, 'event_date': event_date, 'summary': summary,
              'sie': str(payload.get('sie') or '').strip()[:250] if not fid else '',
              'inspector': str(payload.get('inspector') or '').strip()[:200],
              'region': str(payload.get('region') or '').strip()[:100] if not fid else ''}
    if values['sie']:values['sie']=form_label('sie',values['sie'])
    affiliation=inspector_affiliation(values['inspector'],payload.get('affiliation_kind'),payload.get('affiliation_service'))
    if affiliation:
        values['affiliation']=affiliation
    city=str(payload.get('city') or '').strip()[:150] if not fid else ''
    if city:values['city']=city
    activity = classify(payload['naf_code'], str(payload.get('naf_version') or 'NAFRev2')) if not fid and str(payload.get('naf_code') or '').strip() else None
    if activity:
        values.update(naf_code=activity['code'], naf_version=activity['version'])
    task=str(payload.get('deliverable') or '').strip()
    due=str(payload.get('due_date') or '').strip()
    kind=str(payload.get('due_kind') or '').strip()
    if due:
        due=date.fromisoformat(due).isoformat()
    if len(task)>300 or kind not in ('','indicative','imperative') or (kind and not due):
        raise ValueError('Vérifiez le livrable et la date de son échéance.')
    if task or due:
        values.update(deliverable=task,due_date=due,due_kind=kind)
    fingerprint = hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    actor_id = str(actor.get('id') or 'consultant')
    path = {'CF': 'control', 'DIC': 'dic', 'RPC': 'rpc','RESCRIT':'rescrit'}[procedure]
    with db() as con:
        con.execute('BEGIN IMMEDIATE')
        previous = con.execute('SELECT * FROM workspace_intakes WHERE request_id=?', (request_id,)).fetchone()
        if previous:
            if previous['payload_hash'] != fingerprint or previous['created_by'] != actor_id:
                raise IntakeConflict('Cette demande a déjà été enregistrée avec un autre contenu. Ouvrez une nouvelle étape.', previous['family_id'])
            return {'ok': True, 'family_id': previous['family_id'], 'event_id': previous['event_id'],
                    'request_id': request_id, 'replayed': True, 'procedure': procedure, 'fiscal_years': years}
        if fid:
            if not con.execute('SELECT id FROM case_families WHERE id=?', (fid,)).fetchone():
                raise ValueError('Le dossier sélectionné n’existe plus.')
            if values['inspector']:
                con.execute("UPDATE case_families SET inspector_affiliation=CASE WHEN manual_inspector=? THEN inspector_affiliation ELSE '' END,manual_inspector=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                            (values['inspector'],values['inspector'],fid))
        else:
            existing = con.execute("SELECT id,siren FROM case_families WHERE company_norm=? OR (?<>'' AND REPLACE(REPLACE(COALESCE(siren,''),' ',''),'.','')=?) OR id IN (SELECT family_id FROM entity_aliases WHERE alias_norm=?)",
                                   (norm_company(company), siren, siren, norm_company(company))).fetchall()
            for candidate in existing:
                prior_siren = re.sub(r'\D', '', str(candidate['siren'] or ''))
                different_sirens = bool(siren and prior_siren and siren != prior_siren)
                if not different_sirens:
                    raise IntakeConflict('Un dossier correspondant existe déjà. Sélectionnez-le dans « Dossier existant ».', candidate['id'])
            fid = 'FAM_' + uuid.uuid4().hex[:12].upper()
            con.execute('''INSERT INTO case_families(id,company_norm,company_display,siren,manual_sie,manual_region,manual_city,manual_inspector,naf_code,naf_version)
                           VALUES(?,?,?,?,?,?,?,?,?,?)''', (fid, norm_company(company), company, siren, values['sie'], values['region'],city,values['inspector'],
                                                        activity['code'] if activity else '',activity['version'] if activity else 'NAFRev2'))
            if scoped:
                con.execute("INSERT INTO consultant_assignments(family_id,scope_type,scope_key,consultant_name,consultant_id,updated_by) VALUES(?,'family','',?,?,?)",
                            (fid,actor['display_name'],actor_id,actor_id))
        eid = con.execute('''INSERT INTO case_events(family_id,event_date,event_type,phase,summary,source_tier,
                         confidence,fiscal_years,procedure_path,stage_code,outcome)
                         VALUES(?,?,?,?,?,'human_edit',1,?,?,?,'')''',
                          (fid, event_date, stage, stages[stage], summary, years, path, stage)).lastrowid
        if affiliation:
            con.execute('UPDATE case_families SET inspector_affiliation=? WHERE id=?',
                        (json.dumps(affiliation,ensure_ascii=False),fid))
            participants={'inspectors':[affiliation['name']], 'affiliations':[affiliation],
                          'entities':[{'kind':affiliation['kind'],'name':affiliation['service']}], 'status':'declared'}
            con.execute('UPDATE case_events SET participants_json=? WHERE id=?',
                        (json.dumps(participants,ensure_ascii=False),eid))
        if task or due:
            con.execute('INSERT INTO mission_deliverables VALUES(?,?,?,?)',(eid,task,due,kind))
        con.execute('''INSERT INTO workspace_intakes(request_id,payload_hash,family_id,event_id,created_by)
                       VALUES(?,?,?,?,?)''', (request_id, fingerprint, fid, eid, actor_id))
        con.execute('''INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES(?,?,?,?)''',
                    ('workspace_round_created', 'family', fid, json.dumps({'actor': actor_id, 'event_id': eid,
                     'procedure': procedure, 'years': years, 'stage': stage}, ensure_ascii=False)))
    return {'ok': True, 'family_id': fid, 'event_id': eid, 'request_id': request_id,
            'procedure': procedure, 'fiscal_years': years, 'replayed': False}
