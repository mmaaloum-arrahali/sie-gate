"""Safe, idempotent reindex of DOCUMENT PROPOSALS, not user-confirmed facts.

Usage: python outils/REINDEXER_PERIMETRES.py [--apply]
Dry-run by default. Changes document_analysis and its structured_json only.
Does not touch document_field_reviews, case_year_financials, cases or sources.
"""
import os,sys,json,sqlite3,argparse,datetime,csv
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from ipbox.document_scope import analyze_year_scope

def run(apply=False):
    database=ROOT/'data'/'ipbox.db'
    con=sqlite3.connect(str(database));con.row_factory=sqlite3.Row
    records=con.execute('SELECT d.id,d.filename,d.extraction_mode,a.fiscal_years,a.structured_json,a.review_status '
                        'FROM document_analysis a JOIN documents d ON d.id=a.document_id ORDER BY d.id').fetchall()
    changes=[]
    for d in records:
        pages=[{'page':p['page_no'],'text':p['text']} for p in con.execute('SELECT page_no,text FROM document_pages WHERE document_id=? ORDER BY page_no',(d['id'],))]
        raw_old=d['fiscal_years'] or ''
        scope=analyze_year_scope(pages,d['filename'])
        structured=json.loads(d['structured_json'] or '{}')
        text_ok=any((p.get('text') or '').strip() for p in pages)
        new=';'.join(scope['concerned_years_candidates']) if text_ok else ''
        if not text_ok:
            scope['warnings'].append('Pièce numérisée : aucun texte fiable indexé. Vérifier sur les pages et saisir manuellement.')
        if not new and text_ok:
            scope['warnings'].append('La pièce peut documenter un dossier sans nommer elle-même les exercices litigieux.')
        is_reviewed=d['review_status'] in ('human_reviewed','validated') or bool(con.execute('SELECT 1 FROM document_field_reviews WHERE document_id=? LIMIT 1',(d['id'],)).fetchone())
        if is_reviewed:
            scope['warnings'].append('Validation humaine antérieure conservée : aucune modification des champs revus.')
        structured['fiscal_scope']=scope
        structured['historical_year_proposal']=structured.get('historical_year_proposal',structured.get('fiscal_years') or raw_old)
        # The UI must never present a filename/scan guess as extracted fiscal scope.
        if not is_reviewed:structured['fiscal_years']=new
        structured['fiscal_year_basis']='Passages fiscalement contextualisés ; proposition non validée'
        structured['algorithm_version']='10.0-fiscal-scope'
        # Do not replace an existing proposal unless a new scope is explicitly
        # evidenced; old scan guesses remain for audit but are never verified.
        update_value = new if new and not is_reviewed else raw_old
        if apply:
            con.execute('UPDATE document_analysis SET fiscal_years=?,structured_json=?,updated_at=CURRENT_TIMESTAMP WHERE document_id=?',
                        (update_value,json.dumps(structured,ensure_ascii=False),d['id']))
        changes.append({'id':d['id'],'piece':d['filename'],'mode':d['extraction_mode'],'ancien_exercices':raw_old,
                        'proposition_contextualisee':new,'valeur_apres_migration':update_value,
                        'pages_preuves':';'.join(str(x['page']) for x in scope['evidence'][:12]),
                        'note':' / '.join(scope['warnings']) or 'Réviser l’affectation à partir des passages'})
    if apply:con.commit()
    con.close()
    report=ROOT/'AUDIT_QUALIFICATION_EXERCICES.csv'
    with report.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(changes[0]) if changes else [] ,delimiter=';')
        if changes:w.writeheader();w.writerows(changes)
    print(('MIGRATION' if apply else 'SIMULATION')+' : '+str(len(changes))+' analyses documentaires ; rapport : '+str(report))
    return changes

if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--apply',action='store_true');args=ap.parse_args();run(args.apply)
