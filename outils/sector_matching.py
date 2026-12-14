"""Audited first-pass NAF matching from cached official exact-SIREN responses.

The default command produces a plan only. --apply requires a separate SQLite
backup, rechecks source evidence, and never replaces an existing classification.
"""
from __future__ import annotations
import argparse
from collections import Counter,defaultdict
from contextlib import closing
import csv
from datetime import datetime,timezone
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from urllib.parse import parse_qs,urlsplit

ROOT=Path(__file__).resolve().parents[1]
LOCAL_KINDS={'exact_normalized_legal_name_or_registered_alias',
             'explicit_pdf_letterhead_siren', 'explicit_legal_entity_letterhead',
             'explicit_taxpayer_siren_and_official_legal_name'}


def siren(value):
    value=re.sub(r'\D','',str(value or ''))
    return value if len(value)==9 else ''


def normalized_name(value):
    text=unicodedata.normalize('NFKD',str(value or '')).encode('ascii','ignore').decode().upper()
    text=re.sub(r'\b(?:SASU|SAS|SARL|EURL|SA|SNC|SOCIETE)\b',' ',text)
    return re.sub(r'[^A-Z0-9]','',text)


def names_agree(one,two):
    def variants(text):return {normalized_name(text),normalized_name(re.sub(r'\([^)]*\)','',str(text or '')))}-{''}
    return any(a==b or min(len(a),len(b))>=5 and (a in b or b in a) for a in variants(one) for b in variants(two))


def activity(code,root=ROOT):
    code=re.sub(r'[^0-9A-Z]','',str(code or '').upper())
    if not re.fullmatch(r'\d{4}[A-Z]',code):raise ValueError('Code APE absent ou non exploitable.')
    code=code[:2]+'.'+code[2:]
    cat=json.loads((Path(root)/'seed/naf_NAFRev2.json').read_text(encoding='utf-8'))
    item=next((x for x in cat['activities'] if x['code']==code),None)
    if not item:raise ValueError('Code absent de la nomenclature NAF rév. 2.')
    division=next(x for x in cat['divisions'] if x['code']==item['division'])
    return {'code':code,'version':'NAFRev2','label':item['label'],'sector':division['label'],'division':item['division']}


def official_evidence(directory,identifier,root=ROOT):
    path=Path(directory)/('official-'+identifier+'.json')
    raw=path.read_bytes();record=json.loads(raw)
    url=urlsplit(record.get('source_url',''));query=parse_qs(url.query)
    if (url.scheme!='https' or url.hostname!='recherche-entreprises.api.gouv.fr'
            or url.path!='/search' or query.get('q')!=[identifier]
            or record.get('requested_siren')!=identifier):raise ValueError('Référence officielle non conforme au SIREN.')
    result=record.get('result') or {}
    if result.get('siren')!=identifier:raise ValueError('Aucune identité officielle exacte.')
    result_activity=activity(result.get('activite_principale'),root)
    return record,result,result_activity,hashlib.sha256(raw).hexdigest()


def build_plan(database,official_directory,supplements=(),root=ROOT):
    database=Path(database).resolve();directory=Path(official_directory).resolve()
    grouped=defaultdict(list)
    for candidate in supplements:grouped[candidate.get('family_id')].append(candidate)
    with closing(sqlite3.connect(database.as_uri()+'?mode=ro',uri=True)) as con:
        con.row_factory=sqlite3.Row
        families=[dict(row) for row in con.execute('SELECT id,company_display,siren,naf_code,naf_version FROM case_families ORDER BY company_display')]
        manual_choices={row[0] for row in con.execute("SELECT DISTINCT entity_id FROM audit_log WHERE event_type='activity_corrected' AND entity_type='family'")}
    result=[]
    for family in families:
        row={'family_id':family['id'],'company':family['company_display'],'expected_siren':family['siren'] or '',
             'expected_naf_code':family['naf_code'] or '', 'expected_naf_version':family['naf_version'] or 'NAFRev2',
             'status':'missing_identity','warnings':[]}
        result.append(row)
        if row['expected_naf_code']:
            row['status']='already_classified';continue
        if family['id'] in manual_choices:
            row['status']='manual_choice_protected';continue
        identifier=siren(family['siren']);evidence=None
        if not identifier:
            if str(family['siren'] or '').strip():row['status']='review_identity';continue
            candidates=grouped[family['id']]
            identifiers={siren(c.get('siren')) for c in candidates if siren(c.get('siren'))}
            if len(identifiers)>1:row['status']='review_identity';continue
            if len(identifiers)!=1:continue
            identifier=next(iter(identifiers));evidence=next(c for c in candidates if siren(c.get('siren'))==identifier)
            if evidence.get('match_kind') not in LOCAL_KINDS:row['status']='review_identity';continue
        row['matched_siren']=identifier
        try:record,official,a,digest=official_evidence(directory,identifier,root)
        except (OSError,ValueError,KeyError) as exc:
            row.update(status='review_official',reason=str(exc));continue
        row.update(official_company=official.get('nom_complet') or official.get('nom_raison_sociale') or '',
                   naf_code=a['code'],naf_version=a['version'],activity_label=a['label'],sector=a['sector'],division=a['division'],
                   source_url=record['source_url'],retrieved_at=record.get('retrieved_at',''),source_sha256=digest,
                   official_status=official.get('etat_administratif',''),official_updated_at=official.get('date_mise_a_jour',''))
        if evidence:
            local_name=evidence.get('match_name') or family['company_display']
            if not names_agree(family['company_display'],local_name) or not names_agree(local_name,row['official_company']):
                row['status']='review_identity';continue
            row['identity_evidence']={key:evidence.get(key) for key in ('match_kind','match_name','source_file','sheet','row','evidence_document_id','page','document_refs') if evidence.get(key) is not None}
            row['match_kind']='local_identity_and_official_siren'
        else:
            row['match_kind']='existing_siren_exact'
            if not names_agree(family['company_display'],row['official_company']):row['warnings'].append('official_name_differs_existing_identifier_preserved')
        seat=(official.get('siege') or {}).get('activite_principale')
        if seat and seat!=a['code']:row['warnings'].append('head_office_activity_differs')
        row['status']='ready'
    return {'database':str(database),'official_directory':str(directory),'created_at':datetime.now(timezone.utc).isoformat(),
            'scope':'Current or last known legal-entity APE; not historical IP BOX project activity.',
            'summary':dict(Counter(row['status'] for row in result)),'rows':result}


def apply_plan(database,plan,backup_path,root=ROOT):
    database=Path(database).resolve();backup=Path(backup_path).resolve()
    if backup==database or not backup.is_file():raise ValueError('Une sauvegarde SQLite distincte est requise.')
    with closing(sqlite3.connect(backup.as_uri()+'?mode=ro',uri=True)) as saved:
        if saved.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Sauvegarde non intègre.')
        saved.row_factory=sqlite3.Row
        saved_rows={r['id']:dict(r) for r in saved.execute('SELECT id,company_display,siren,naf_code,naf_version FROM case_families')}
    candidates=[row for row in plan['rows'] if row['status']=='ready']
    if len({row['family_id'] for row in candidates})!=len(candidates):raise ValueError('Dossier dupliqué dans le plan.')
    # Validate every source before opening a write transaction.
    proofs={}
    for row in candidates:
        if row['expected_naf_code']:raise ValueError('Une classification existante ne peut pas être remplacée par ce matching.')
        saved=saved_rows.get(row['family_id'])
        if (not saved or saved['company_display']!=row['company'] or (saved['siren'] or '')!=row['expected_siren']
                or (saved['naf_code'] or '')!=row['expected_naf_code']):raise ValueError('Dossier ou état antérieur absent de la sauvegarde.')
        record,official,a,digest=official_evidence(plan['official_directory'],row['matched_siren'],root)
        if digest!=row['source_sha256'] or a['code']!=row['naf_code'] or a['version']!=row['naf_version']:
            raise ValueError('Le code prévu ne correspond plus à sa preuve officielle.')
        if row['expected_siren']:
            if siren(row['expected_siren'])!=row['matched_siren']:raise ValueError('SIREN différent de celui du dossier.')
        else:
            evidence=row.get('identity_evidence') or {};local_name=evidence.get('match_name') or row['company']
            if (evidence.get('match_kind') not in LOCAL_KINDS
                    or not (evidence.get('source_file') or evidence.get('evidence_document_id'))
                    or not names_agree(row['company'],local_name)
                    or not names_agree(local_name,official.get('nom_complet') or official.get('nom_raison_sociale'))):
                raise ValueError('Identité locale non reliée au dossier et à son identité officielle.')
        proofs[row['family_id']]=(record,official,a,digest)
    applied=[];skipped=[];identifiers_added=0
    with closing(sqlite3.connect(database,timeout=30)) as con:
        con.row_factory=sqlite3.Row
        with con:
            con.execute('BEGIN IMMEDIATE')
            manual_choices={r[0] for r in con.execute("SELECT DISTINCT entity_id FROM audit_log WHERE event_type='activity_corrected' AND entity_type='family'")}
            for row in candidates:
                current=con.execute('SELECT company_display,siren,naf_code,naf_version FROM case_families WHERE id=?',(row['family_id'],)).fetchone()
                if (row['family_id'] in manual_choices or not current or current['company_display']!=row['company'] or (current['siren'] or '')!=row['expected_siren']
                        or (current['naf_code'] or '')!=row['expected_naf_code'] or (current['naf_version'] or 'NAFRev2')!=row['expected_naf_version']):
                    skipped.append(row['family_id']);continue
                con.execute('UPDATE case_families SET naf_code=?,naf_version=?,siren=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                            (row['naf_code'],row['naf_version'],current['siren'] or row['matched_siren'],row['family_id']))
                if not current['siren']:identifiers_added+=1
                record,official,a,digest=proofs[row['family_id']]
                payload={'actor':'consultant_assisted_matching','previous':dict(current),
                         'activity':a,
                         'match_kind':row['match_kind'],'matched_siren':row['matched_siren'],
                         'official_company':official.get('nom_complet'),'source_url':record['source_url'],
                         'retrieved_at':record.get('retrieved_at'),'source_sha256':digest,'identity_evidence':row.get('identity_evidence'),
                         'warnings':row['warnings'],'scope':plan['scope']}
                con.execute('INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES(?,?,?,?)',
                            ('activity_enriched','family',row['family_id'],json.dumps(payload,ensure_ascii=False)))
                applied.append(row['family_id'])
    return {'applied':len(applied),'identifiers_added':identifiers_added,'applied_family_ids':applied,
            'skipped_family_ids':skipped,'backup':str(backup)}


def export_plan(plan,path):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf-8')
    columns=['company','family_id','status','matched_siren','naf_code','naf_version','sector','activity_label','official_company','match_kind','source_url']
    with path.with_suffix('.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.DictWriter(stream,fieldnames=columns,extrasaction='ignore',delimiter=';');writer.writeheader()
        for row in plan['rows']:writer.writerow({key:("'"+str(row[key]) if str(row.get(key,''))[:1] in ('=','+','-','@') else row.get(key,'')) for key in columns})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database',type=Path,default=ROOT/'data/ipbox.db')
    parser.add_argument('--official-directory',type=Path)
    parser.add_argument('--supplements',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--apply',type=Path,help='Apply this previously reviewed plan; requires --backup.')
    parser.add_argument('--backup',type=Path)
    args=parser.parse_args()
    if args.apply:
        if not args.backup:parser.error('--backup est requis pour appliquer le plan.')
        plan=json.loads(args.apply.read_text(encoding='utf-8'));result=apply_plan(args.database,plan,args.backup)
        if args.output:args.output.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(result,ensure_ascii=False,indent=2));return
    if not args.official_directory or not args.output:parser.error('--official-directory et --output sont requis.')
    supplements=json.loads(args.supplements.read_text(encoding='utf-8')) if args.supplements else []
    plan=build_plan(args.database,args.official_directory,supplements);export_plan(plan,args.output)
    print(json.dumps(plan['summary'],ensure_ascii=False,indent=2))


if __name__=='__main__':main()
