"""User-editable, audit-safe family notes and fiscal-year operations.

Raw imported comments/financial snapshots are never overwritten or deleted here.
"""
from __future__ import annotations
import re, unicodedata, json
from difflib import SequenceMatcher
from .storage import db, rows, row, log


def initialize():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS family_excluded_years (
            family_id TEXT REFERENCES case_families(id) ON DELETE CASCADE,
            fiscal_year TEXT, PRIMARY KEY(family_id,fiscal_year))""")
        con.execute('''CREATE TABLE IF NOT EXISTS family_editor_notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            family_id TEXT NOT NULL REFERENCES case_families(id) ON DELETE CASCADE,
            fiscal_year TEXT NOT NULL DEFAULT '', text TEXT NOT NULL,
            author TEXT DEFAULT 'Consultant', is_deleted INTEGER NOT NULL DEFAULT 0,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP, updated_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
        con.execute('CREATE INDEX IF NOT EXISTS idx_editor_notes_family ON family_editor_notes(family_id,is_deleted)')


def excluded_years(fid):
    initialize()
    return {r['fiscal_year'] for r in rows('SELECT fiscal_year FROM family_excluded_years WHERE family_id=?',(fid,))}


def get_editor(fid):
    """One fiscal-year inventory for editing AND the dossier's annual view.

    A year may originate in an operational tracker, an event or a PDF before
    it has a case_year_financials row. Its financial amounts remain unknown.
    """
    initialize()
    fam=row('SELECT id,company_display,user_comments FROM case_families WHERE id=?',(fid,))
    if not fam:return None
    notes=rows('SELECT * FROM family_editor_notes WHERE family_id=? AND is_deleted=0 ORDER BY created_at DESC,id DESC',(fid,))
    financials=rows('SELECT fiscal_year,ipbox_result,is_gain_claimed,is_gain_at_risk,is_gain_redressed,is_gain_accepted,is_gain_refunded,source_quality,source_label,amount_note FROM case_year_financials WHERE family_id=? ORDER BY fiscal_year DESC',(fid,))
    by_year={str(v['fiscal_year']):{**v,'has_financial_row':True,'origins':set(['finance'])} for v in financials}
    def discover(value,origin):
        for year in re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(value or '')):
            if year not in by_year:
                by_year[year]={'fiscal_year':year,'ipbox_result':None,'is_gain_claimed':None,
                    'is_gain_at_risk':None,'is_gain_redressed':None,'is_gain_accepted':None,
                    'is_gain_refunded':None,'source_quality':'tracker_only',
                    'source_label':'Exercice connu · enjeu non renseigné',
                    'amount_note':'','has_financial_row':False,'origins':set()}
            by_year[year]['origins'].add(origin)
    for source in rows("SELECT fiscal_years,comments,source_name FROM source_records WHERE family_id=? AND (COALESCE(is_current,1)=1 OR source_name != 'SUIVI_OPERATIONNEL_PRIORITAIRE')",(fid,)):
        discover(source.get('fiscal_years'),'suivi')
    for event in rows('SELECT fiscal_years FROM case_events WHERE family_id=?',(fid,)):
        discover(event.get('fiscal_years'),'chronologie')
    for item in rows('SELECT fiscal_years FROM cases WHERE family_id=?',(fid,)):
        discover(item.get('fiscal_years'),'document')
    # The operational source may have no comment: those entries are edited as
    # events, not duplicated into an unrelated note.
    source_comments=rows("""SELECT s.id,s.fiscal_years,s.source_name,s.comments,
        cc.corrected_comment,cc.reviewed_by,cc.updated_at
        FROM source_records s LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id
        WHERE s.family_id=? AND (TRIM(COALESCE(s.comments,''))<>'' OR cc.source_record_id IS NOT NULL)
        AND (COALESCE(s.is_current,1)=1 OR s.source_name!='SUIVI_OPERATIONNEL_PRIORITAIRE')
        ORDER BY s.source_priority DESC,s.id DESC""",(fid,))
    for item in source_comments:
        item['display_comment']=item['corrected_comment'] if item.get('corrected_comment') is not None else item.get('comments') or ''
    hidden=excluded_years(fid)
    years=[]
    for year,v in sorted(by_year.items(),reverse=True):
        if year in hidden:continue
        v['origins']=sorted(v['origins'])
        years.append(v)
    return {'family':fam,'notes':notes,'years':years,'source_comments':source_comments}


def save_note(fid,payload,actor='Consultant',note_id=None):
    initialize()
    fam=row('SELECT id FROM case_families WHERE id=?',(fid,))
    if not fam:raise ValueError('Dossier introuvable')
    text=str(payload.get('text') or '').strip();year=str(payload.get('fiscal_year') or '').strip()
    if not text or len(text)>12000:raise ValueError('Le commentaire doit contenir de 1 à 12 000 caractères.')
    if year and not re.fullmatch(r'20\d\d',year):raise ValueError('Exercice invalide')
    with db() as con:
        if note_id is None:
            nid=con.execute('INSERT INTO family_editor_notes(family_id,fiscal_year,text,author) VALUES(?,?,?,?)',(fid,year,text,actor)).lastrowid
        else:
            cur=con.execute('UPDATE family_editor_notes SET text=?,fiscal_year=?,updated_at=CURRENT_TIMESTAMP WHERE id=? AND family_id=? AND is_deleted=0',(text,year,note_id,fid))
            if not cur.rowcount:raise ValueError('Commentaire introuvable')
            nid=note_id
    log('editor_note_saved','family',fid,{'note_id':nid,'year':year,'action':'update' if note_id else 'create'})
    return get_editor(fid)


def delete_note(fid,nid):
    initialize()
    with db() as con:
        cur=con.execute('UPDATE family_editor_notes SET is_deleted=1,updated_at=CURRENT_TIMESTAMP WHERE id=? AND family_id=? AND is_deleted=0',(nid,fid))
        if not cur.rowcount:raise ValueError('Commentaire introuvable')
    log('editor_note_archived','family',fid,{'note_id':nid})
    return get_editor(fid)


def add_year(fid,payload):
    if not row('SELECT id FROM case_families WHERE id=?',(fid,)):raise ValueError('Dossier introuvable')
    year=str(payload.get('year') or '').strip()
    if not re.fullmatch(r'20\d\d',year):raise ValueError('Année fiscale invalide')
    if year in excluded_years(fid):
        with db() as con:
            con.execute('DELETE FROM family_excluded_years WHERE family_id=? AND fiscal_year=?',(fid,year))
        log('editor_year_restored','family',fid,{'year':year})
        return get_editor(fid)
    if row('SELECT id FROM case_year_financials WHERE family_id=? AND fiscal_year=?',(fid,year)):
        raise ValueError('Cet exercice existe déjà. Utilisez Modifier pour le mettre à jour.')
    with db() as con:
        con.execute("""INSERT INTO case_year_financials(family_id,fiscal_year,ipbox_result,eligible_revenue,rd_expenses,nexus_ratio,is_gain_claimed,is_gain_at_risk,is_gain_redressed,is_gain_accepted,is_gain_refunded,source_type,source_quality,source_label,confidence,amount_note) VALUES(?,?,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'human_edit','human_validated','Exercice ajouté par utilisateur',1.0,?)""",(fid,year,str(payload.get('note') or '')))
    log('editor_year_added','family',fid,{'year':year})
    return get_editor(fid)


def delete_year(fid,year):
    editor=get_editor(fid)
    if not editor or year not in {x['fiscal_year'] for x in editor['years']}:
        raise ValueError('Exercice introuvable')
    with db() as con:
        con.execute('INSERT OR IGNORE INTO family_excluded_years VALUES(?,?)',(fid,year))
    log('editor_year_removed','family',fid,{'year':year})
    return get_editor(fid)


def normalize(s):
    s=unicodedata.normalize('NFKD',str(s or ''))
    s=''.join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r'[^A-Z0-9]+',' ',s.upper()).strip()


def rank_document(filename,document_text='',limit=8):
    """Display candidates; never assign a PDF automatically from ambiguous names."""
    families=rows('SELECT id,company_display,siren,company_norm FROM case_families ORDER BY company_display')
    aliases={}
    for x in rows('SELECT family_id,alias_norm,alias_display FROM entity_aliases'):
        aliases.setdefault(x['family_id'],[]).extend([str(x.get('alias_norm') or ''),str(x.get('alias_display') or '')])
    head=normalize(filename.rsplit('.',1)[0]);body=normalize(document_text[:10000]);found=[]
    for f in families:
        company=normalize(f['company_display']);siren=re.sub(r'\D','',str(f.get('siren') or ''))
        if not company:continue
        short_names=[normalize(x) for x in re.findall(r'\(([A-Z0-9-]{3,})\)',str(f['company_display']))]+[normalize(x) for x in aliases.get(f['id'],[])]
        name_hit=(len(company)>=5 and company in head) or any(len(alias)>=3 and len(alias.split())<=4 and re.search(r'\b'+re.escape(alias)+r'\b',head) for alias in short_names)
        text_hit=(len(company)>=6 and company in body)
        siren_hit=len(siren)==9 and siren in re.sub(r'\D','',document_text[:10000])
        tokens=[t for t in company.split() if len(t)>=5 and t not in ('GROUPE','GROUP','SOCIETE','SERVICES')]
        token_score=max((SequenceMatcher(None,t,head).ratio() for t in tokens),default=0)
        score=(.97 if siren_hit else .93 if name_hit else .84 if text_hit else .6 if token_score>.85 else .0)
        if score>=.6:found.append({'family_id':f['id'],'company':f['company_display'],'score':score,'basis':'SIREN reconnu' if siren_hit else 'Nom dans le fichier' if name_hit else 'Nom dans le document' if text_hit else 'Nom approchant'})
    found.sort(key=lambda x:(-x['score'],x['company']))
    return {'candidates':found[:limit],'ambiguous':len(found)>1 and found[0]['score']-found[1]['score']<.1,'needs_user_confirmation':True}


def self_test():
    initialize()
    assert normalize('É-LIBERTY SERVICES')=='E LIBERTY SERVICES'
    assert rank_document('UNMATCHED-ABACUS-XYZ.pdf')['candidates']==[]
    return True
