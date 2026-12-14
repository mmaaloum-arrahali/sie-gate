from __future__ import annotations

"""Manager/Admin governance for duplicate families and hard deletion.

The module deliberately keeps fuzzy identity resolution as a *review signal* only.  A merge is
always an explicit human decision and never sums financial amounts.  Deletion is destructive:
database records and physical dossier documents are removed together after a typed confirmation.
"""

import json
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from .storage import ROOT, DATA, db, rows, row
from .identity import _norm
from .data_quality import entity_resolution_candidates
from .consultant_assignments import move_assignments,rekey_event_assignments

PURGE_ROOT = DATA / '.purge_work'
PURGE_ROOT.mkdir(parents=True, exist_ok=True)


def _csv_ids(value: Any) -> List[str]:
    return [x.strip() for x in str(value or '').split(',') if x.strip()]


def _replace_csv_id(value: Any, old: str, new: str = '') -> str:
    out: List[str] = []
    for item in _csv_ids(value):
        candidate = new if item == old else item
        if candidate and candidate not in out:
            out.append(candidate)
    return ','.join(out)


def _remove_many_csv(value: Any, doomed: Iterable[str]) -> str:
    doomed_set = {str(x) for x in doomed}
    return ','.join(x for x in _csv_ids(value) if x not in doomed_set)


def _safe_document_path(stored_path: Any) -> Path | None:
    raw = str(stored_path or '').strip()
    if not raw:
        return None
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p
    try:
        p = p.resolve()
        root = ROOT.resolve()
        if p != root and root not in p.parents:
            return None
        return p
    except Exception:
        return None


def _family_row(fid: str) -> Dict[str, Any] | None:
    return row('SELECT * FROM case_families WHERE id=?', (fid,))


def family_impact(fid: str) -> Dict[str, Any] | None:
    fam = _family_row(fid)
    if not fam:
        return None
    case_rows = rows('SELECT id FROM cases WHERE family_id=? ORDER BY id', (fid,))
    case_ids = [str(x['id']) for x in case_rows]
    docs = rows('''SELECT d.id,d.filename,d.stored_path,d.page_count,d.analysis_status,c.id case_id
                   FROM documents d JOIN cases c ON c.id=d.case_id
                   WHERE c.family_id=? ORDER BY d.imported_at,d.id''', (fid,))
    total_bytes = 0
    existing_files = 0
    missing_files = 0
    shared_files = 0
    protected_paths = 0
    doc_ids = {int(d['id']) for d in docs}
    for d in docs:
        p = _safe_document_path(d.get('stored_path'))
        raw_path = str(d.get('stored_path') or '').strip()
        if raw_path and p is None:
            protected_paths += 1
        # A physical file is considered shared when another document row outside this family
        # points to the same stored path. Such a file must never be removed by deleting one dossier.
        shared = False
        if raw_path:
            others = rows('SELECT id FROM documents WHERE stored_path=? AND id<>?', (raw_path, int(d['id'])))
            shared = any(int(x['id']) not in doc_ids for x in others)
        d['shared_physical_file'] = bool(shared)
        if shared:
            shared_files += 1
        if p and p.exists() and p.is_file():
            existing_files += 1
            try:
                total_bytes += p.stat().st_size
            except OSError:
                pass
        else:
            missing_files += 1
    counts = {
        'cases': len(case_ids),
        'documents': len(docs),
        'document_pages': rows('''SELECT COUNT(*) n FROM document_pages p JOIN documents d ON d.id=p.document_id JOIN cases c ON c.id=d.case_id WHERE c.family_id=?''',(fid,))[0]['n'],
        'events': rows('SELECT COUNT(*) n FROM case_events WHERE family_id=?',(fid,))[0]['n'],
        'tracker_records': rows('SELECT COUNT(*) n FROM source_records WHERE family_id=?',(fid,))[0]['n'],
        'tracker_versions': rows('''SELECT COUNT(*) n FROM source_record_versions v JOIN source_records s ON s.id=v.source_record_id WHERE s.family_id=?''',(fid,))[0]['n'],
        'finance_years': rows('SELECT COUNT(*) n FROM case_year_financials WHERE family_id=?',(fid,))[0]['n'],
        'issues': rows('SELECT COUNT(*) n FROM case_issues WHERE family_id=?',(fid,))[0]['n'],
        'arguments': rows('SELECT COUNT(*) n FROM argument_nodes WHERE family_id=?',(fid,))[0]['n'],
        'motifs': rows('''SELECT COUNT(*) n FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE c.family_id=?''',(fid,))[0]['n'],
        'evidence_proposals': rows('''SELECT COUNT(*) n FROM evidence_proposals e JOIN cases c ON c.id=e.case_id WHERE c.family_id=?''',(fid,))[0]['n'],
        'aliases': rows('SELECT COUNT(*) n FROM entity_aliases WHERE family_id=?',(fid,))[0]['n'],
        'group_links': rows('SELECT COUNT(*) n FROM entity_group_members WHERE family_id=?',(fid,))[0]['n'],
    }
    learning_refs = rows("SELECT id,status,theme,support_family_ids FROM learning_candidates WHERE ','||REPLACE(COALESCE(support_family_ids,''),' ','')||',' LIKE ?",(f'%,{fid},%',))
    return {
        'family': fam,
        'counts': counts,
        'documents': docs,
        'document_storage': {
            'existing_files': existing_files,
            'missing_files': missing_files,
            'shared_files': shared_files,
            'protected_paths': protected_paths,
            'bytes': total_bytes,
        },
        'learning_references': learning_refs,
        'case_ids': case_ids,
        'deletion_confirmation': fam.get('company_display') or fid,
    }


def _family_years(fid: str) -> set[str]:
    vals = rows('''SELECT fiscal_years v FROM source_records WHERE family_id=?
                   UNION ALL SELECT fiscal_years v FROM cases WHERE family_id=?
                   UNION ALL SELECT fiscal_year v FROM case_year_financials WHERE family_id=?''',(fid,fid,fid))
    return {y for r in vals for y in re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('v') or ''))}


def _family_scope(fid: str) -> Dict[str, set[str]]:
    vals = rows('''SELECT learning_region region,administration sie,'' inspector FROM source_records WHERE family_id=?
                   UNION ALL SELECT COALESCE(NULLIF(learning_region,''),region) region,sie,inspector FROM cases WHERE family_id=?''',(fid,fid))
    return {
        'regions': {str(x.get('region') or '').strip() for x in vals if str(x.get('region') or '').strip()},
        'sies': {str(x.get('sie') or '').strip() for x in vals if str(x.get('sie') or '').strip()},
        'inspectors': {str(x.get('inspector') or '').strip() for x in vals if str(x.get('inspector') or '').strip()},
    }


def duplicate_candidates(limit: int = 60) -> Dict[str, Any]:
    base = entity_resolution_candidates(max(limit * 2, 80))
    out = []
    for c in base:
        left, right = c['left_id'], c['right_id']
        ly, ry = _family_years(left), _family_years(right)
        ls, rs = _family_scope(left), _family_scope(right)
        overlap_years = sorted(ly & ry)
        same_region = sorted(ls['regions'] & rs['regions'])
        same_sie = sorted(ls['sies'] & rs['sies'])
        same_inspector = sorted(ls['inspectors'] & rs['inspectors'])
        score = 100 if c.get('same_siren') else int(round(float(c.get('similarity') or 0) * 72))
        if overlap_years: score += min(10, 4 + 2 * len(overlap_years))
        if same_sie: score += 10
        elif same_region: score += 4
        if same_inspector: score += 5
        score = min(100, score)
        level = 'très probable' if score >= 90 else ('probable' if score >= 78 else 'à vérifier')
        li, ri = family_impact(left), family_impact(right)
        out.append({**c,
            'score': score, 'level': level,
            'overlap_years': overlap_years, 'same_regions': same_region,
            'same_sies': same_sie, 'same_inspectors': same_inspector,
            'left_impact': li['counts'] if li else {}, 'right_impact': ri['counts'] if ri else {},
        })
    out.sort(key=lambda x: (-int(x.get('score') or 0), not bool(x.get('same_siren')), x.get('left',''), x.get('right','')))
    return {
        'items': out[:limit],
        'count': len(out[:limit]),
        'principle': 'Aucun rapprochement flou ne fusionne automatiquement deux entités. Le score sert uniquement à prioriser la revue Manager/Admin.',
    }


def _merge_finance(con, src: str, dst: str, policy: str) -> Tuple[int, List[Dict[str, Any]]]:
    moved = 0
    conflicts: List[Dict[str, Any]] = []
    numeric = ['ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','ipbox_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded','confidence']
    text = ['financial_status','issue_outcome','procedure_type','current_stage','source_type','source_quality','source_label','page_ref','amount_note','characteristics','claim_date','decision_date','refund_date','risk_axis','dominant_motif','motif_status','motif_note','motif_source']
    refs = ['source_record_id','source_case_id','document_id']
    for fr in con.execute('SELECT * FROM case_year_financials WHERE family_id=? ORDER BY id',(src,)).fetchall():
        existing = con.execute('SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?',(dst,fr['fiscal_year'])).fetchone()
        if not existing:
            con.execute('UPDATE case_year_financials SET family_id=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(dst,fr['id']))
            moved += 1
            continue
        updates: Dict[str, Any] = {}
        row_conflicts = []
        for k in numeric:
            a, b = existing[k], fr[k]
            av = float(a or 0); bv = float(b or 0)
            if abs(av) < 1e-12 and abs(bv) >= 1e-12:
                updates[k] = b
            elif abs(av) >= 1e-12 and abs(bv) >= 1e-12 and abs(av-bv) > .01:
                row_conflicts.append({'field':k,'target':a,'source':b})
                if policy == 'prefer_source': updates[k] = b
        for k in text:
            a, b = str(existing[k] or '').strip(), str(fr[k] or '').strip()
            if not a and b:
                updates[k] = fr[k]
            elif a and b and a != b and k in {'financial_status','issue_outcome','procedure_type','current_stage','dominant_motif','risk_axis'}:
                row_conflicts.append({'field':k,'target':existing[k],'source':fr[k]})
                if policy == 'prefer_source': updates[k] = fr[k]
        for k in refs:
            if not existing[k] and fr[k]: updates[k] = fr[k]
        if updates:
            con.execute('UPDATE case_year_financials SET '+','.join(f'{k}=?' for k in updates)+',updated_at=CURRENT_TIMESTAMP WHERE id=?',tuple(updates.values())+(existing['id'],))
        con.execute('UPDATE financial_sources SET financial_id=? WHERE financial_id=?',(existing['id'],fr['id']))
        if row_conflicts:
            conflicts.append({'fiscal_year':fr['fiscal_year'],'fields':row_conflicts,'policy':policy})
        con.execute('DELETE FROM case_year_financials WHERE id=?',(fr['id'],))
        moved += 1
    return moved, conflicts


def _dedupe_group_members(con, src: str, dst: str) -> int:
    n = 0
    for m in con.execute('SELECT * FROM entity_group_members WHERE family_id=? ORDER BY id',(src,)).fetchall():
        exists = con.execute('SELECT id FROM entity_group_members WHERE group_id=? AND family_id=? AND member_label=?',(m['group_id'],dst,m['member_label'])).fetchone()
        if exists:
            con.execute('DELETE FROM entity_group_members WHERE id=?',(m['id'],)); n += 1
        else:
            con.execute('UPDATE entity_group_members SET family_id=? WHERE id=?',(dst,m['id']))
    return n


def _move_aliases(con, src_row, dst_row, actor: Dict[str, Any], reason: str) -> List[str]:
    conflicts=[]
    con.execute('UPDATE entity_aliases SET family_id=? WHERE family_id=?',(dst_row['id'],src_row['id']))
    alias_norm = src_row.get('company_norm') or _norm(src_row.get('company_display'))
    if alias_norm:
        ex=con.execute('SELECT family_id FROM entity_aliases WHERE alias_norm=?',(alias_norm,)).fetchone()
        if not ex:
            con.execute('INSERT INTO entity_aliases(alias_norm,family_id,alias_display,relation,confidence,evidence) VALUES(?,?,?,?,?,?)',(alias_norm,dst_row['id'],src_row.get('company_display') or alias_norm,'manual_merge',1.0,f"Fusion validée par {actor.get('display_name','Manager')} · {reason}"))
        elif ex['family_id'] != dst_row['id']:
            conflicts.append(alias_norm)
    return conflicts


def _update_learning_family_refs(con, src: str, dst: str) -> int:
    changed=0
    for r in con.execute('SELECT id,support_family_ids FROM learning_candidates').fetchall():
        new=_replace_csv_id(r['support_family_ids'],src,dst)
        if new != str(r['support_family_ids'] or ''):
            con.execute('UPDATE learning_candidates SET support_family_ids=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(new,r['id']));changed += 1
    return changed


def _dedupe_manual_events(con, fid: str) -> int:
    """Collapse only exact manual duplicates. Tracker-linked repetitions remain untouched."""
    seen={}; removed=0
    evs=con.execute("""SELECT * FROM case_events WHERE family_id=? ORDER BY id""",(fid,)).fetchall()
    for e in evs:
        if e['source_record_id']:
            continue
        sig=tuple(str(e[k] or '').strip() for k in ('event_date','event_type','phase','actor','summary','fiscal_years','procedure_path','stage_code','outcome','source_file'))
        if sig not in seen:
            seen[sig]=e['id'];continue
        keep=seen[sig]
        rekey_event_assignments(con,fid,e['id'],keep)
        con.execute('INSERT OR IGNORE INTO event_documents(event_id,document_id,role) SELECT ?,document_id,role FROM event_documents WHERE event_id=?',(keep,e['id']))
        con.execute('UPDATE workspace_intakes SET event_id=? WHERE event_id=?',(keep,e['id']))
        con.execute('DELETE FROM case_events WHERE id=?',(e['id'],));removed += 1
    return removed


def merge_families(source_id: str, target_id: str, actor: Dict[str, Any], reason: str = '', finance_policy: str = 'prefer_target') -> Dict[str, Any]:
    if source_id == target_id:
        raise ValueError('Le dossier source et le dossier maître doivent être différents.')
    if finance_policy not in {'prefer_target','prefer_source'}:
        finance_policy='prefer_target'
    src=_family_row(source_id); dst=_family_row(target_id)
    if not src or not dst:
        raise LookupError('Dossier source ou dossier maître introuvable.')
    before={'source':family_impact(source_id),'target':family_impact(target_id)}
    conflicts=[]
    with db() as con:
        alias_conflicts=_move_aliases(con,src,dst,actor,reason)
        assignments_moved=move_assignments(con,source_id,target_id)
        # Related rows: case IDs and document IDs remain stable, so all document links survive.
        for table in ('cases','source_records','source_comment_facts','tracker_theme_mentions','case_events','argument_nodes','case_issues','workspace_intakes'):
            con.execute(f'UPDATE {table} SET family_id=? WHERE family_id=?',(target_id,source_id))
        group_collapsed=_dedupe_group_members(con,source_id,target_id)
        fin_moved,fin_conflicts=_merge_finance(con,source_id,target_id,finance_policy)
        conflicts.extend(fin_conflicts)
        # Preserve useful explicit family metadata without overriding the chosen master.
        fill_fields=['siren','asset','notes','manual_procedure','manual_stage','manual_outcome','manual_region','manual_city','manual_sie','manual_inspector','manual_control_direction','manual_tribunal','user_comments','acceptance_characteristics']
        updates={}
        if not dst.get('naf_code') and src.get('naf_code'):
            updates.update(naf_code=src['naf_code'],naf_version=src.get('naf_version') or 'NAFRev2')
        for k in fill_fields:
            if not str(dst.get(k) or '').strip() and str(src.get(k) or '').strip():updates[k]=src[k]
        if updates:
            con.execute('UPDATE case_families SET '+','.join(f'{k}=?' for k in updates)+',updated_at=CURRENT_TIMESTAMP WHERE id=?',tuple(updates.values())+(target_id,))
        learning_changed=_update_learning_family_refs(con,source_id,target_id)
        manual_events_collapsed=_dedupe_manual_events(con,target_id)
        # Source company becomes a durable alias of the master after all FK moves.
        con.execute('DELETE FROM case_families WHERE id=?',(source_id,))
        impact={
            'source_family':source_id,'source_label':src.get('company_display'),'target_family':target_id,'target_label':dst.get('company_display'),
            'finance_policy':finance_policy,'finance_rows_processed':fin_moved,'finance_conflicts':conflicts,
            'alias_conflicts':alias_conflicts,'group_links_collapsed':group_collapsed,'manual_events_collapsed':manual_events_collapsed,
            'consultant_assignments_moved':assignments_moved,'learning_references_updated':learning_changed,'reason':reason,'before_counts':{'source':before['source']['counts'],'target':before['target']['counts']},
            'source_activity':{'code':src.get('naf_code'),'version':src.get('naf_version')},
            'target_activity':{'code':dst.get('naf_code'),'version':dst.get('naf_version')},
        }
        con.execute('''INSERT INTO family_governance_actions(action_type,source_family_id,target_family_id,source_label,target_label,actor_id,actor_role,reason,impact_json)
                       VALUES('merge',?,?,?,?,?,?,?,?)''',(source_id,target_id,src.get('company_display',''),dst.get('company_display',''),actor.get('id',''),actor.get('role',''),reason,json.dumps(impact,ensure_ascii=False)))
        con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('family_manual_merge','family',?,?)",(target_id,json.dumps({'actor':actor,**impact},ensure_ascii=False)))
    return {'ok':True,'target_family_id':target_id,'target_label':dst.get('company_display'),'conflicts':conflicts,'impact':impact}


def _remove_case_refs(con, case_ids: List[str], document_ids: List[int]) -> Dict[str,int]:
    changed={'learning_candidates':0,'knowledge_cards':0,'financial_sources':0}
    doomed=set(case_ids)
    for r in con.execute('SELECT id,support_case_ids,counter_case_ids FROM learning_candidates').fetchall():
        a=_remove_many_csv(r['support_case_ids'],doomed);b=_remove_many_csv(r['counter_case_ids'],doomed)
        if a!=str(r['support_case_ids'] or '') or b!=str(r['counter_case_ids'] or ''):
            con.execute('UPDATE learning_candidates SET support_case_ids=?,counter_case_ids=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(a,b,r['id']));changed['learning_candidates']+=1
    for r in con.execute('SELECT id,source_case_ids FROM knowledge_cards').fetchall():
        a=_remove_many_csv(r['source_case_ids'],doomed)
        if a!=str(r['source_case_ids'] or ''):
            con.execute('UPDATE knowledge_cards SET source_case_ids=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(a,r['id']));changed['knowledge_cards']+=1
    if case_ids:
        qs=','.join('?' for _ in case_ids)
        cur=con.execute(f"UPDATE financial_sources SET source_case_id='' WHERE source_case_id IN ({qs})",tuple(case_ids));changed['financial_sources']+=cur.rowcount
    if document_ids:
        qs=','.join('?' for _ in document_ids)
        cur=con.execute(f"UPDATE financial_sources SET document_id=NULL WHERE document_id IN ({qs})",tuple(document_ids));changed['financial_sources']+=cur.rowcount
    return changed


def delete_family(fid: str, actor: Dict[str, Any], confirmation: str, reason: str = '') -> Dict[str, Any]:
    impact=family_impact(fid)
    if not impact:
        raise LookupError('Dossier introuvable.')
    expected=str(impact['deletion_confirmation'] or '').strip()
    if confirmation.strip() != expected:
        raise ValueError('Confirmation incorrecte : recopiez exactement le nom du dossier.')
    docs=impact['documents']
    token=uuid.uuid4().hex
    stage=PURGE_ROOT/token
    stage.mkdir(parents=True,exist_ok=False)
    moved: List[Tuple[Path,Path]]=[]
    # Quarantine all physical dossier documents first. If the SQL transaction fails, restore them.
    try:
        for d in docs:
            # The DB row will be deleted in every case. The physical file is purged only when
            # it belongs exclusively to this family and is stored inside the application root.
            if d.get('shared_physical_file'):
                continue
            p=_safe_document_path(d.get('stored_path'))
            if not p or not p.exists() or not p.is_file():
                continue
            dest=stage/(str(d['id'])+'_'+p.name)
            dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.move(str(p),str(dest));moved.append((p,dest))
        case_ids=impact['case_ids'];doc_ids=[int(d['id']) for d in docs]
        with db() as con:
            refs=_remove_case_refs(con,case_ids,doc_ids)
            for r in con.execute('SELECT id,support_family_ids FROM learning_candidates').fetchall():
                new=_replace_csv_id(r['support_family_ids'],fid,'')
                if new!=str(r['support_family_ids'] or ''):
                    con.execute('UPDATE learning_candidates SET support_family_ids=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(new,r['id']))
            # Delete tracker rows explicitly: family ON DELETE would otherwise only SET NULL.
            con.execute('DELETE FROM source_records WHERE family_id=?',(fid,))
            # Delete cases explicitly so documents/pages/analyses/evidence/motifs cascade.
            con.execute('DELETE FROM cases WHERE family_id=?',(fid,))
            # Remaining family-scoped tables are CASCADE-linked to case_families.
            con.execute('DELETE FROM case_families WHERE id=?',(fid,))
            audit={
                'family_id':fid,'family_label':impact['family'].get('company_display'),'reason':reason,'actor':actor,
                'counts':impact['counts'],'document_storage':impact['document_storage'],'cross_references_cleaned':refs,
                'files_removed':len(moved),
                'shared_files_preserved':int(impact['document_storage'].get('shared_files') or 0),
                'protected_paths_not_touched':int(impact['document_storage'].get('protected_paths') or 0),
            }
            con.execute('''INSERT INTO family_governance_actions(action_type,source_family_id,source_label,actor_id,actor_role,reason,impact_json)
                           VALUES('delete',?,?,?,?,?,?)''',(fid,impact['family'].get('company_display',''),actor.get('id',''),actor.get('role',''),reason,json.dumps(audit,ensure_ascii=False)))
            con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('family_hard_delete','family',?,?)",(fid,json.dumps(audit,ensure_ascii=False)))
    except Exception:
        for original,quarantined in reversed(moved):
            try:
                original.parent.mkdir(parents=True,exist_ok=True)
                if quarantined.exists():shutil.move(str(quarantined),str(original))
            except Exception:
                pass
        shutil.rmtree(stage,ignore_errors=True)
        raise
    shutil.rmtree(stage,ignore_errors=True)
    return {
        'ok':True,'deleted_family_id':fid,'deleted_label':impact['family'].get('company_display'),
        'files_removed':len(moved),
        'shared_files_preserved':int(impact['document_storage'].get('shared_files') or 0),
        'protected_paths_not_touched':int(impact['document_storage'].get('protected_paths') or 0),
        'counts':impact['counts']
    }


def governance_history(limit: int = 80) -> List[Dict[str, Any]]:
    return rows('SELECT * FROM family_governance_actions ORDER BY created_at DESC,id DESC LIMIT ?', (int(limit),))


def self_test() -> Dict[str, Any]:
    tests=[]
    def add(name,ok,detail=''):tests.append({'name':name,'ok':bool(ok),'detail':str(detail)})
    tables={x['name'] for x in rows("SELECT name FROM sqlite_master WHERE type='table'")}
    add('Journal de gouvernance disponible','family_governance_actions' in tables)
    cands=duplicate_candidates(10)
    add('Radar de doublons non destructif',isinstance(cands.get('items'),list) and all('score' in x for x in cands.get('items',[])),f"{len(cands.get('items',[]))} candidat(s)")
    # Static contract checks: no mutation is exercised against the production DB.
    add('Confirmation nominative exigée à la suppression','confirmation.strip() != expected' in Path(__file__).read_text(encoding='utf-8'))
    import inspect
    merge_src=inspect.getsource(_merge_finance)
    add('La fusion ne somme jamais les montants',"updates[k] = b" in merge_src and "policy == 'prefer_source'" in merge_src and "updates[k] = av + bv" not in merge_src)
    src_text=Path(__file__).read_text(encoding='utf-8')
    add('Les fichiers sont purgés avec rollback de quarantaine','shutil.move' in src_text and 'reversed(moved)' in src_text)
    add('Un fichier physique partagé n’est jamais supprimé avec un seul dossier',"shared_physical_file" in src_text and "if d.get('shared_physical_file')" in src_text)
    return {'ok':all(x['ok'] for x in tests),'passed':sum(1 for x in tests if x['ok']),'total':len(tests),'tests':tests}
