from __future__ import annotations

"""Canonical entity / group identity layer (V8.9).

Raw source labels remain untouched.  This module only consolidates *family ids* when two
families are known aliases of the same legal dossier/entity, and separately records group
relationships for distinct entities that belong to the same group / fiscal integration.
"""

import re, json, hashlib
from typing import Any, Dict, Iterable, List, Tuple

from .storage import db, rows, log


def _norm(v: Any) -> str:
    s=str(v or '').upper().replace('’',"'")
    s=re.sub(r'\b(SAS|SARL|SA|SASU|SOCIETE|SOCIÉTÉ)\b',' ',s)
    s=re.sub(r'[^A-Z0-9]+',' ',s)
    return re.sub(r'\s+',' ',s).strip()

# These are corpus-specific *identity* mappings supported by the supplied trackers:
# same dossier / same legal entity under an abbreviated, historical or composite label.
# Distinct parent/subsidiary relationships are not merged merely because names are close.
CURATED_ALIAS_MERGES: List[Tuple[str,str,str]] = [
    ('APLUS INFORMATIQUE','APLUS','A PLUS INFORMATIQUE is the opportunity label used for the APLUS GROUPE legal row with SIREN 817399892.'),
    ('CTI SANTE','CONSEIL TECHNOLOGIE INFO SANTE','CTI SANTE is the acronym of CONSEIL TECHNOLOGIE INFO SANTE.'),
    ('DIGIXART','DIGIXART ENTERTAINMENT','Same client/dossier label; the Leyton tracker carries the legal SIREN 810166496.'),
    ('FORMI FORMATION ET MULTIMEDIA INTERACTIFS','FORMI','FORMI expands to FORMATION ET MULTIMEDIA INTERACTIFS in the other tracker.'),
    ('LEKIOSQUE','LEKIOSQUE FR','LEKIOSQUE / LEKIOSQUE.FR are the short and legal tracker labels for the same dossier.'),
    ('NIDEC','NIDEC ASI','The Leyton opportunity is labelled NIDEC while the legal entity is NIDEC ASI, SIREN 724501192.'),
    ('SKILLIANCE EVERLOG','SKILLIANCE','Same EVERLOG dossier under two formatting variants of SKILLIANCE GROUP.'),
    ('EVERLOG','SKILLIANCE','EVERLOG is the operating label carried by the SKILLIANCE GROUP (EVERLOG) dossier.'),
    ('SKILLIANCE SELECT UP','SELECT UP','Same SELECT UP dossier under the SKILLIANCE GROUP composite label.'),
    ('CBF MADIC DIGITAL','CBF','Composite parent/subsidiary dossier label; tax dossier is tracked on CBF, SIREN 501813091.'),
    ('GDLX ALX TECHNOLOGIES','GDLX','Composite fiscal-group dossier; source explicitly says GDLX is the tax-liable parent.'),
    ('SOFINOREL NCI','SOFINOREL','Composite parent/subsidiary dossier label; operational/legal row is SOFINOREL, SIREN 397529074.'),
    ('E LIBERTY','E LIBERTY SERVICES','Same operational IP BOX dossier split between short and long source labels across the supplied trackers.'),
]

# Labels that identify the tax dossier / parent tracking row rather than proving that all
# words in the label are the same legal entity. They resolve to one canonical dossier but
# remain explicitly distinct from strong same-entity aliases.
DOSSIER_ALIAS_SOURCES={
    'SKILLIANCE EVERLOG','EVERLOG','SKILLIANCE SELECT UP','CBF MADIC DIGITAL',
    'GDLX ALX TECHNOLOGIES','SOFINOREL NCI','E LIBERTY',
}

def _alias_relation(source_norm: str) -> str:
    return 'dossier_alias' if source_norm in DOSSIER_ALIAS_SOURCES else 'same_entity'

# Group registry is separate from legal-entity identity.  A family can stay distinct while
# being displayed and analysed under a common group umbrella.
GROUP_RULES = [
    {'id':'GRP_SKILLIANCE','name':'SKILLIANCE GROUP','structure_type':'economic_group','structure_status':'documented','members':['SKILLIANCE','SELECT UP'], 'related':['EVERLOG',"SELECT' UP"], 'source':'Tracker names SKILLIANCE GROUP (EVERLOG) and SELECT UP (SKILLIANCE GROUP).'},
    {'id':'GRP_EQUASENS','name':'EQUASENS / PHARMAGEST','structure_type':'economic_group','structure_status':'documented','members':['EQUASENS','PHARMAGEST','DICSIT'], 'related':['DICSIT','PHARMAGEST','EQUASENS'], 'source':'Trackers explicitly label DICSIT as GROUPE EQUASENS and EQUASENS as PHARMAGEST.'},
    {'id':'GRP_PROFIDEO','name':'PROFIDEO / MINALEA','structure_type':'economic_group','structure_status':'documented','members':['PROFIDEO','MINALEA'], 'related':['PROFIDEO','MINALEA'], 'source':'OneLaw tracker labels MINALEA (PROFIDEO).'},
    {'id':'GRP_MADIC','name':'CBF / MADIC DIGITAL','structure_type':'parent_operating','structure_status':'inferred_from_label','parent':'CBF','operating':'MADIC DIGITAL','members':['CBF'], 'related':['MADIC DIGITAL'], 'source':'Leyton opportunity: CBF - GROUPE MADIC; OneLaw: CBF (M) - MADIC DIGITAL.'},
    {'id':'GRP_GDLX','name':'GDLX / ALX TECHNOLOGIES','structure_type':'fiscal_integration','structure_status':'confirmed','parent':'GDLX','operating':'ALX TECHNOLOGIES','members':['GDLX'], 'related':['ALX TECHNOLOGIES'], 'source':'RPC source explicitly states IF comprising GDLX (parent liable for IS/IP BOX) and ALX TECHNOLOGIES (subsidiary).'},
    {'id':'GRP_SOFINOREL','name':'SOFINOREL / NCI','structure_type':'parent_operating','structure_status':'inferred_from_label','parent':'SOFINOREL','operating':'NCI','members':['SOFINOREL'], 'related':['NCI'], 'source':'OneLaw composite label SOFINOREL (M) - NCI; mother/operating roles need human confirmation beyond the label.'},
    {'id':'GRP_SEA','name':'SEA DEV / SEA TPI','structure_type':'fiscal_integration','structure_status':'confirmed','parent':'SEA DEV','operating':'SEA TPI','members':['SEA DEV'], 'related':['SEA TPI'], 'source':'RPC source explicitly states IF comprising SEA DEV (parent liable for IS/IP BOX) and SEA TPI (subsidiary).'},
    {'id':'GRP_TSS','name':'GROUPE TSS','structure_type':'group_affiliation','structure_status':'documented','members':['FELIX INFORMATIQUE'], 'related':['TSS'], 'source':'Tracker label FELIX INFORMATIQUE (GROUPE TSS).'},
    {'id':'GRP_LUCAS_G','name':'GROUPE LUCAS G','structure_type':'group_affiliation','structure_status':'documented','members':['SOFILU'], 'related':['LUCAS G'], 'source':'Documented family label SAS SOFILU / Groupe LUCAS G.'},
    {'id':'GRP_SOFINEX','name':'SOFINEX / VALOREX','structure_type':'parent_operating','structure_status':'inferred_from_label','parent':'SOFINEX','operating':'VALOREX','members':['SOFINEX VALOREX'], 'related':['SOFINEX','VALOREX'], 'source':'OneLaw composite label SOFINEX (M) - VALOREX.'},
    {'id':'GRP_ISP','name':'ISP PILOTE / ISP SYSTEM','structure_type':'parent_operating','structure_status':'inferred_from_label','parent':'ISP PILOTE','operating':'ISP SYSTEM','members':['ISP PILOTE ISP SYSTEM'], 'related':['ISP PILOTE','ISP SYSTEM'], 'source':'OneLaw composite label ISP PILOTE (M) - ISP SYSTEM.'},
    {'id':'GRP_MACHINEXT','name':'MACHINEXT / R. LAURENT','structure_type':'parent_operating','structure_status':'inferred_from_label','parent':'MACHINEXT','operating':'R. LAURENT','members':['MACHINEXT R LAURENT'], 'related':['MACHINEXT','R. LAURENT'], 'source':'OneLaw composite label MACHINEXT (M) - R. LAURENT.'},
    {'id':'GRP_PHX','name':'PHX SUPPORT / XPLORER','structure_type':'parent_operating','structure_status':'inferred_from_label','parent':'PHX SUPPORT','operating':'XPLORER','members':['PHX SUPPORT XPLORER'], 'related':['PHX SUPPORT','XPLORER'], 'source':'OneLaw composite label PHX SUPPORT (M) - XPLORER.'},
]

FK_TABLES=('cases','source_records','tracker_theme_mentions','case_events','argument_nodes','case_issues','workspace_intakes')


def _family_by_norm(con, norm: str):
    return con.execute('SELECT * FROM case_families WHERE company_norm=? LIMIT 1',(norm,)).fetchone()


PARENT_MARKER_EVIDENCE = 'User confirmed convention: literal (M) means societe mere (parent company).'


def _parse_parent_marker(label: str):
    """Read the exact user convention, without interpreting approximate M labels."""
    label = str(label or '').strip()
    markers = list(re.finditer(r'\(M\)(?=$|[\s\-/;:|\u2013\u2014])', label))
    if len(markers) != 1:
        return None
    marker = markers[0]
    parent = label[:marker.start()].strip(' \t-/:;|\u2013\u2014')
    if not _norm(parent) or '(' in parent or ')' in parent:
        return None
    suffix = label[marker.end():].strip(' \t-/:;|\u2013\u2014')
    # Preserve legal-name hyphens; only spaced dashes delimit additional labels.
    operating = [part.strip() for part in re.split(r'\s*[/;|]\s*|\s+[\-\u2013\u2014]\s+', suffix) if _norm(part)]
    if any('(' in part or ')' in part for part in operating):
        return None
    return parent, operating


def sync_parent_markers(con) -> Dict[str, Any]:
    """Apply confirmed parent-label metadata using the caller's transaction.

    Never creates/merges legal families, changes aliases, or allocates finances.
    Only exact canonical names resolve operating entities; an unresolved label
    remains a source mention. Existing custom member roles are retained.
    """
    observations = con.execute('''SELECT id family_id, company_display label FROM case_families
        UNION SELECT s.family_id, s.company FROM source_records s
        JOIN case_families f ON f.id=s.family_id WHERE s.company IS NOT NULL
        ORDER BY family_id,label''').fetchall()
    automated_sources = {r['source'] for r in GROUP_RULES}
    groups_seen = set()
    labels_seen = 0

    def member(group_id, family_id, label, role, evidence):
        if family_id is None:
            existing = con.execute('SELECT * FROM entity_group_members WHERE group_id=? AND family_id IS NULL AND member_label=?',
                                   (group_id, label)).fetchone()
        else:
            existing = con.execute('SELECT * FROM entity_group_members WHERE group_id=? AND family_id=?',
                                   (group_id, family_id)).fetchone()
        if existing:
            source = existing['source'] or ''
            if source not in automated_sources and not source.startswith(PARENT_MARKER_EVIDENCE):
                return
            con.execute('UPDATE entity_group_members SET role=?,relation=?,confidence=1.0,source=? WHERE id=?',
                        (role, 'parent_operating', evidence, existing['id']))
        else:
            con.execute('INSERT INTO entity_group_members(group_id,family_id,member_label,role,relation,confidence,source) VALUES(?,?,?,?,?,1.0,?)',
                        (group_id, family_id, label, role, 'parent_operating', evidence))

    for observation in observations:
        parsed = _parse_parent_marker(observation['label'])
        if not parsed:
            continue
        parent, operating = parsed
        parent_norm = _norm(parent)
        rule = next((r for r in GROUP_RULES if _norm(r.get('parent')) == parent_norm), None)
        existing = next((g for g in con.execute('SELECT * FROM entity_groups').fetchall()
                         if _norm(g['parent_label']) == parent_norm), None)
        group_id = existing['id'] if existing else (rule['id'] if rule else
                    'GRP_PARENT_' + hashlib.sha256(parent_norm.encode('utf-8')).hexdigest()[:16].upper())
        evidence = PARENT_MARKER_EVIDENCE + ' Source label: ' + observation['label']
        if existing and existing['structure_type'] == 'fiscal_integration' and existing['structure_status'] == 'confirmed':
            # Explicit fiscal evidence already establishes the stronger relationship.
            # The naming convention adds no tax-liability evidence of its own.
            continue
        if existing:
            # A parent marker does not establish or replace fiscal integration evidence.
            if existing['structure_type'] != 'fiscal_integration':
                con.execute('UPDATE entity_groups SET structure_type=?,structure_status=?,parent_label=?,operating_label=?,notes=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                            ('parent_operating', 'confirmed', parent, ' / '.join(operating), evidence, group_id))
        else:
            con.execute('INSERT INTO entity_groups(id,name,notes,structure_type,structure_status,parent_label,operating_label) VALUES(?,?,?,?,?,?,?)',
                        (group_id, ' / '.join([parent, *operating]), evidence, 'parent_operating', 'confirmed', parent, ' / '.join(operating)))
        # The linked dossier may be the parent or a composite parent-tracking row.
        # Never assign the parent role to a separately linked operating entity.
        tracked = con.execute('SELECT * FROM case_families WHERE id=?', (observation['family_id'],)).fetchone()
        canonical_parent = _family_by_norm(con, parent_norm)
        parent_family = canonical_parent or (tracked if _norm(tracked['company_display']) in
                                             (parent_norm, _norm(observation['label'].replace('(M)', ' '))) or
                                             _parse_parent_marker(tracked['company_display']) == parsed else None)
        member(group_id, parent_family['id'] if parent_family else None,
               parent_family['company_display'] if parent_family else parent, 'parent_company', evidence)
        for label in operating:
            operating_family = _family_by_norm(con, _norm(label))
            if operating_family and parent_family and operating_family['id'] == parent_family['id']:
                continue
            member(group_id, operating_family['id'] if operating_family else None,
                   operating_family['company_display'] if operating_family else label, 'operating_entity', evidence)
        groups_seen.add(group_id)
        labels_seen += 1
    return {'groups_confirmed': len(groups_seen), 'marker_labels': labels_seen}


def _merge_finance(con, src: str, dst: str) -> int:
    moved=0
    for fr in con.execute('SELECT * FROM case_year_financials WHERE family_id=? ORDER BY id',(src,)).fetchall():
        existing=con.execute('SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?',(dst,fr['fiscal_year'])).fetchone()
        if not existing:
            con.execute('UPDATE case_year_financials SET family_id=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(dst,fr['id'])); moved+=1; continue
        # Defensive conflict reconciliation.  Preserve the strongest amount and the most explicit metadata.
        num_fields=['ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','ipbox_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','confidence']
        text_fields=['financial_status','issue_outcome','procedure_type','current_stage','source_type','source_quality','source_label','page_ref','amount_note','characteristics','claim_date','decision_date','refund_date','risk_axis','dominant_motif','motif_status','motif_note','motif_source']
        updates={}
        for k in num_fields:
            try: updates[k]=max(float(existing[k] or 0),float(fr[k] or 0))
            except Exception: pass
        for k in text_fields:
            if (not str(existing[k] or '').strip()) and str(fr[k] or '').strip(): updates[k]=fr[k]
        if updates:
            con.execute('UPDATE case_year_financials SET '+','.join(f'{k}=?' for k in updates)+',updated_at=CURRENT_TIMESTAMP WHERE id=?',tuple(updates.values())+(existing['id'],))
        con.execute('UPDATE financial_sources SET financial_id=? WHERE financial_id=?',(existing['id'],fr['id']))
        con.execute('DELETE FROM case_year_financials WHERE id=?',(fr['id'],)); moved+=1
    return moved


def _merge_family(con, src_row, dst_row, evidence: str, relation: str='same_entity') -> Dict[str,Any]:
    src,dst=src_row['id'],dst_row['id']
    if src==dst:return {'merged':False}
    # Register both observed names before deleting the alias family.
    for n,display in [(src_row['company_norm'],src_row['company_display'])]:
        con.execute('INSERT OR REPLACE INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)',(n,dst,display,relation,1.0,evidence))
    for t in FK_TABLES:
        con.execute(f'UPDATE {t} SET family_id=? WHERE family_id=?',(dst,src))
    fin=_merge_finance(con,src,dst)
    # Prefer explicit user corrections from either side; never overwrite an existing destination edit.
    fields=['manual_procedure','manual_stage','manual_outcome','manual_region','manual_city','manual_sie','manual_inspector','manual_control_direction','manual_tribunal','user_comments','acceptance_characteristics','asset','notes']
    updates={}
    if 'naf_code' in src_row.keys() and not dst_row['naf_code'] and src_row['naf_code']:
        updates.update(naf_code=src_row['naf_code'],naf_version=src_row['naf_version'])
    for k in fields:
        if not str(dst_row[k] or '').strip() and str(src_row[k] or '').strip(): updates[k]=src_row[k]
    if updates:
        con.execute('UPDATE case_families SET '+','.join(f'{k}=?' for k in updates)+',updated_at=CURRENT_TIMESTAMP WHERE id=?',tuple(updates.values())+(dst,))
    con.execute('DELETE FROM case_families WHERE id=?',(src,))
    con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('identity_merge','family',?,?)", (dst, json.dumps({'source_family':src,'source_label':src_row['company_display'],'target_family':dst,'evidence':evidence}, ensure_ascii=False)))
    return {'merged':True,'source':src_row['company_display'],'target':dst_row['company_display'],'finance_rows':fin}


def reconcile_identity() -> Dict[str,Any]:
    """Apply deterministic alias merges + rebuild group registry. Idempotent."""
    merged=[]
    with db() as con:
        # Repair the one historical identity corruption produced by the old same-SIREN
        # importer: a later SEA TPI workbook row had overwritten SEA DEV's canonical norm.
        # This is deliberately evidence-bound (display + SIREN) rather than a fuzzy rename.
        sea=con.execute("SELECT * FROM case_families WHERE company_norm='SEA TPI' AND UPPER(company_display) LIKE 'SEA DEV%' AND REPLACE(REPLACE(COALESCE(siren,''),' ',''),'.','')='834605032' LIMIT 1").fetchone()
        if sea is not None and _family_by_norm(con,'SEA DEV') is None:
            con.execute("UPDATE case_families SET company_norm='SEA DEV',updated_at=CURRENT_TIMESTAMP WHERE id=?",(sea['id'],))
            con.execute('INSERT OR REPLACE INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)',
                        ('SEA TPI',sea['id'],'SEA TPI','same_siren_alias',1.0,'SIREN 834605032 partagé dans les trackers; SEA DEV reste l’entité fiscale canonique'))

        # Existing legal labels are always valid aliases to themselves.
        for f in con.execute('SELECT * FROM case_families').fetchall():
            con.execute('INSERT OR IGNORE INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)',(f['company_norm'],f['id'],f['company_display'],'canonical',1.0,'canonical family'))
        for src_norm,dst_norm,evidence in CURATED_ALIAS_MERGES:
            src=_family_by_norm(con,src_norm); dst=_family_by_norm(con,dst_norm)
            if src is not None and dst is not None and src['id']!=dst['id']:
                merged.append(_merge_family(con,src,dst,evidence,_alias_relation(src_norm)))
        # Repair aliases that pointed at deleted rows by matching the curated source norm to target.
        for src_norm,dst_norm,evidence in CURATED_ALIAS_MERGES:
            dst=_family_by_norm(con,dst_norm)
            if dst:
                con.execute('INSERT OR REPLACE INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)',(src_norm,dst['id'],src_norm,_alias_relation(src_norm),1.0,evidence))
        # Rebuild only our deterministic group registry.  This is presentation/aggregation metadata;
        # it never rewrites the raw source company string nor propagates outcomes between entities.
        for rule in GROUP_RULES:
            con.execute('''INSERT INTO entity_groups(id,name,notes,structure_type,structure_status,parent_label,operating_label,updated_at)
                         VALUES(?,?,?,?,?,?,?,CURRENT_TIMESTAMP)
                         ON CONFLICT(id) DO UPDATE SET name=excluded.name,notes=excluded.notes,
                         structure_type=excluded.structure_type,structure_status=excluded.structure_status,
                         parent_label=excluded.parent_label,operating_label=excluded.operating_label,
                         updated_at=CURRENT_TIMESTAMP''',(rule['id'],rule['name'],rule['source'],rule.get('structure_type','economic_group'),rule.get('structure_status','documented'),rule.get('parent',''),rule.get('operating','')))
            con.execute('DELETE FROM entity_group_members WHERE group_id=? AND (source=? OR source LIKE ?)',
                        (rule['id'],rule['source'],PARENT_MARKER_EVIDENCE + '%'))
            linked_ids=set()
            for norm in rule['members']:
                f=_family_by_norm(con,norm)
                if not f:
                    a=con.execute('SELECT f.* FROM entity_aliases a JOIN case_families f ON f.id=a.family_id WHERE a.alias_norm=? LIMIT 1',(norm,)).fetchone()
                    f=a
                if f:
                    role='parent_taxpayer' if rule.get('parent') and _norm(rule.get('parent'))==_norm(norm) else 'tracked_entity'
                    relation='fiscal_integration' if rule.get('structure_type')=='fiscal_integration' else ('parent_operating' if rule.get('structure_type')=='parent_operating' else 'group')
                    con.execute('INSERT OR IGNORE INTO entity_group_members(group_id,family_id,member_label,role,relation,confidence,source) VALUES(?,?,?,?,?,?,?)',(rule['id'],f['id'],f['company_display'],role,relation,1.0,rule['source']))
                    linked_ids.add(f['id'])
            for label in rule.get('related') or []:
                n=_norm(label)
                f=_family_by_norm(con,n)
                if not f:
                    f=con.execute('SELECT f.* FROM entity_aliases a JOIN case_families f ON f.id=a.family_id WHERE a.alias_norm=? LIMIT 1',(n,)).fetchone()
                # If the related label is already an alias of a tracked group family, do not
                # re-display it as a second "entity". If it resolves to another real family,
                # link that family explicitly. Otherwise keep only a source mention.
                if f:
                    if f['id'] in linked_ids: continue
                    role='operating_entity' if rule.get('operating') and _norm(rule.get('operating'))==n else 'tracked_entity'
                    relation='fiscal_integration' if rule.get('structure_type')=='fiscal_integration' else ('parent_operating' if role=='operating_entity' else 'group')
                    con.execute('INSERT OR IGNORE INTO entity_group_members(group_id,family_id,member_label,role,relation,confidence,source) VALUES(?,?,?,?,?,?,?)',(rule['id'],f['id'],f['company_display'],role,relation,.95,rule['source']))
                    linked_ids.add(f['id'])
                    continue
                role='operating_entity' if rule.get('operating') and _norm(rule.get('operating'))==n else 'source_mention'
                relation='fiscal_integration' if rule.get('structure_type')=='fiscal_integration' else ('parent_operating' if role=='operating_entity' else 'group_mention')
                confidence=1.0 if rule.get('structure_status')=='confirmed' else (.75 if role=='operating_entity' else .8)
                con.execute('INSERT OR IGNORE INTO entity_group_members(group_id,family_id,member_label,role,relation,confidence,source) VALUES(?,?,?,?,?,?,?)',(rule['id'],None,label,role,relation,confidence,rule['source']))
        sync_parent_markers(con)
        count=con.execute('SELECT COUNT(*) FROM case_families').fetchone()[0]
        groups=con.execute('SELECT COUNT(*) FROM entity_groups').fetchone()[0]
        same_aliases=con.execute("SELECT COUNT(*) FROM entity_aliases WHERE relation='same_entity'").fetchone()[0]
        dossier_aliases=con.execute("SELECT COUNT(*) FROM entity_aliases WHERE relation='dossier_alias'").fetchone()[0]
        siren_aliases=con.execute("SELECT COUNT(*) FROM entity_aliases WHERE relation='same_siren_alias'").fetchone()[0]
    return {'merged_count':sum(1 for x in merged if x.get('merged')),'merged':merged,'families':count,'groups':groups,'aliases':same_aliases+dossier_aliases+siren_aliases,'same_entity_aliases':same_aliases,'dossier_aliases':dossier_aliases,'same_siren_aliases':siren_aliases}


def resolve_alias_family_id(company_norm: str) -> str:
    key=_norm(company_norm)
    if not key:return ''
    r=rows('SELECT family_id FROM entity_aliases WHERE alias_norm=? LIMIT 1',(key,))
    return r[0]['family_id'] if r else ''


def group_context_map() -> Dict[str,Dict[str,Any]]:
    groups={g['id']:{**g,'members':[],'tracked_entities':[],'related_mentions':[],'related_entities':[],'parent_entity':None,'operating_entity':None} for g in rows('SELECT * FROM entity_groups ORDER BY name')}
    fmap={}
    for m in rows('SELECT * FROM entity_group_members ORDER BY group_id,CASE WHEN family_id IS NULL THEN 1 ELSE 0 END,member_label'):
        g=groups.get(m['group_id'])
        if not g:continue
        item={'family_id':m.get('family_id'),'label':m.get('member_label') or '','role':m.get('role') or 'membre','relation':m.get('relation') or 'groupe','confidence':m.get('confidence') or 0}
        if m.get('family_id'):
            g['members'].append(item)
            if item['label'] and item['label'] not in g['tracked_entities']:g['tracked_entities'].append(item['label'])
            fmap[m['family_id']]=g
        else:
            if item['label'] and item['label'] not in g['related_mentions']:g['related_mentions'].append(item['label'])
        if item['role'] in ('parent_taxpayer','parent_company') or (g.get('parent_label') and _norm(item['label'])==_norm(g.get('parent_label'))):g['parent_entity']=item
        if item['role']=='operating_entity' or (g.get('operating_label') and _norm(item['label'])==_norm(g.get('operating_label'))):g['operating_entity']=item
        # Backward-compatible combined label list, with tracked entities first.
        g['related_entities']=[*g['tracked_entities'],*g['related_mentions']]
    return fmap


def identity_quality() -> Dict[str,Any]:
    fams=rows('SELECT id,company_norm,company_display,siren FROM case_families ORDER BY company_display')
    aliases=rows("SELECT alias_norm,family_id,alias_display,relation FROM entity_aliases WHERE relation IN ('same_entity','dossier_alias','same_siren_alias') ORDER BY alias_norm")
    same_aliases=[x for x in aliases if x.get('relation')=='same_entity']
    dossier_aliases=[x for x in aliases if x.get('relation')=='dossier_alias']
    siren_aliases=[x for x in aliases if x.get('relation')=='same_siren_alias']
    groups=rows('''SELECT g.id,g.name,COUNT(DISTINCT m.family_id) linked_families,COUNT(*) members,
                          SUM(CASE WHEN m.family_id IS NULL THEN 1 ELSE 0 END) related_mentions
                   FROM entity_groups g LEFT JOIN entity_group_members m ON m.group_id=g.id GROUP BY g.id ORDER BY g.name''')
    # Remaining obvious duplicate indicator: two canonical families with identical valid SIREN.
    sirens={}; same=[]
    for f in fams:
        s=re.sub(r'\D','',str(f.get('siren') or ''))
        if len(s)==9:
            if s in sirens:same.append((sirens[s],f['company_display'],s))
            else:sirens[s]=f['company_display']
    return {'canonical_families':len(fams),'consolidated_aliases':len(aliases),'same_entity_aliases':len(same_aliases),'dossier_aliases':len(dossier_aliases),'same_siren_aliases':len(siren_aliases),'groups':len(groups),'group_rows':groups,'duplicate_siren_pairs':same,'aliases':aliases}


def self_test() -> Dict[str,Any]:
    q=identity_quality(); checks=[]
    def add(n,ok,d=''):checks.append({'name':n,'ok':bool(ok),'detail':str(d)})
    names={r['company_norm'] for r in rows('SELECT company_norm FROM case_families')}
    for src,dst,_ in CURATED_ALIAS_MERGES:
        add(f'Alias consolidé: {src} → {dst}',src not in names and dst in names, f'source_present={src in names} target_present={dst in names}')
    gm=group_context_map()
    add('Aucun SIREN canonique dupliqué',len(q['duplicate_siren_pairs'])==0,q['duplicate_siren_pairs'])
    add('Regroupements de groupe disponibles',int(q['groups'])>=10,f"{q['groups']} groupes")
    add('SKILLIANCE regroupe plusieurs entités juridiques',sum(1 for x in gm.values() if x.get('id')=='GRP_SKILLIANCE')>=2,'SKILLIANCE / SELECT UP sous une ombrelle, sans fusion juridique')
    sea=rows("SELECT company_norm,company_display,siren FROM case_families WHERE REPLACE(REPLACE(COALESCE(siren,''),' ',''),'.','')='834605032'")
    add('Un SIREN partagé ne renomme plus la famille canonique',len(sea)==1 and sea[0].get('company_norm')=='SEA DEV',sea)
    # A related source label that already resolves to a canonical family/alias must not be
    # displayed again as a second group member.
    duplicate_mentions=[]
    aliases={r['alias_norm']:r['family_id'] for r in rows('SELECT alias_norm,family_id FROM entity_aliases')}
    families={r['company_norm']:r['id'] for r in rows('SELECT id,company_norm FROM case_families')}
    for g in {x.get('id'):x for x in gm.values()}.values():
        linked={m.get('family_id') for m in g.get('members',[]) if m.get('family_id')}
        for label in g.get('related_mentions',[]):
            n=_norm(label);fid=families.get(n) or aliases.get(n)
            if fid and fid in linked: duplicate_mentions.append((g.get('name'),label))
    add('Les alias ne réapparaissent pas comme membres de groupe',not duplicate_mentions,duplicate_mentions)
    return {'ok':all(x['ok'] for x in checks),'version':'8.9.1','passed':sum(x['ok'] for x in checks),'total':len(checks),'checks':checks,'quality':q}
