"""Evidence-led quality checks. No mutations and no guessed tax/legal conclusions.

A signal is not a verdict: each finding preserves family/year/source and a
machine-actionable correction target. Can be called by --verify and Quality UI.
"""
from __future__ import annotations
import re
from collections import defaultdict
from datetime import datetime
from .storage import db
from .canonical import key_text

DATE_RX=re.compile(r'(?:19|20|21)\d{2}-\d\d-\d\d')

def valid_date(v):
    if not v:return True
    if not DATE_RX.fullmatch(str(v).strip()):return False
    try:
        return 1990<=datetime.strptime(v,'%Y-%m-%d').year<=2100
    except (ValueError,TypeError):return False

def run(limit=100):
    with db() as con:
        con.execute('PRAGMA foreign_keys=ON')
        fk_enabled=int(con.execute('PRAGMA foreign_keys').fetchone()[0])
        fk_violations=[tuple(r) for r in con.execute('PRAGMA foreign_key_check')]
        families={r['id']:r['company_display'] for r in con.execute('SELECT id,company_display FROM case_families')}
        ev=[dict(r) for r in con.execute('SELECT * FROM case_events ORDER BY family_id,event_date,id')]
        docs=[dict(r) for r in con.execute('''SELECT d.id,d.case_id,d.filename,d.page_count,d.analysis_status,d.extraction_mode,
           COUNT(p.id) pages,SUM(CASE WHEN LENGTH(TRIM(COALESCE(p.text,''))) >= 100 THEN 1 ELSE 0 END) readable
           FROM documents d LEFT JOIN document_pages p ON p.document_id=d.id GROUP BY d.id''')]
        finance=[dict(r) for r in con.execute('SELECT * FROM case_year_financials')]
        sources=[dict(r) for r in con.execute('SELECT id,family_id,fiscal_years,status,source_name,source_quality,lastdate,administration FROM source_records WHERE is_current=1')]
        case_to_fam={r['id']:r['family_id'] for r in con.execute('SELECT id,family_id FROM cases')}
    items=[]
    def add(code,severity,fid,detail,source='',year='',suggestion=''):
        items.append({'code':code,'severity':severity,'family_id':fid or '', 'company':families.get(fid,fid or ''),
                      'fiscal_year':year,'detail':detail,'source':str(source),'suggestion':suggestion})
    by_fact=defaultdict(list)
    for e in ev:
        if not valid_date(e['event_date']):
            add('DATE_INVALIDE','critical',e['family_id'],f"Date non interprétable : {e['event_date']}",f"event:{e['id']}",suggestion='Vérifier la date du document et distinguer échéance/fait réalisé')
        text=key_text(e['summary']);date=e['event_date'] or ''
        if text and valid_date(date) and date:
            by_fact[(e['family_id'],date,text)].append(e)
    for (fid,date,text),group in by_fact.items():
        if len(group)<2:continue
        cats={str(e['event_type'] or '') for e in group}
        add('FAIT_MULTISOURCE','review' if len(cats)==1 else 'critical',fid,
            f"{len(group)} occurrences d'un même fait daté ; {len(cats)} types source(s) distincts. Ne pas supprimer la preuve brute.",
            'events:'+','.join(str(e['id']) for e in group),suggestion='Afficher un fait canonique avec toutes ses sources et arbitrer la classification')
    for d in docs:
        fid=case_to_fam.get(d['case_id'])
        if d['analysis_status']=='ready' and not (d['readable'] or 0):
            add('DOCUMENT_PRET_SANS_TEXTE','critical',fid,'Marqué ready sans page textuelle exploitable',f"document:{d['id']}",suggestion='Passer en référence seule ou indexer les pages avant toute analyse')
        if (d['readable'] or 0)==0:
            add('DOCUMENT_SANS_PREUVE_INDEXEE','review',fid,'PDF consultable mais texte non indexé',f"document:{d['id']}",suggestion='OCR local puis revue des citations et exercices')
    by_year=defaultdict(list)
    for f in finance:
        by_year[(f['family_id'],f['fiscal_year'])].append(f)
        if not any(f.get(k) is not None and float(f[k])!=0 for k in ('ipbox_result','eligible_revenue','rd_expenses','nexus_ratio','normal_tax_rate','is_gain_claimed','is_gain_at_risk','is_gain_redressed','is_gain_accepted','is_gain_refunded')):
            add('MONTANT_ZERO_SANS_PREUVE','review',f['family_id'],'Toutes les colonnes chiffrées sont vides ou nulles ; 0 € ne prouve pas une absence d’enjeu',f"finance:{f['id']}",f['fiscal_year'], 'Qualifier inconnu / zéro prouvé à partir d’une pièce')
        amount=lambda k: float(f.get(k) or 0)
        claimed,at_risk,red=amount('is_gain_claimed'),amount('is_gain_at_risk'),amount('is_gain_redressed')
        if claimed>0 and abs(claimed-at_risk)<.01 and abs(claimed-red)<.01:
            add('MONTANTS_CHEVAUCHANTS','review',f['family_id'],'Réclamé = à risque = redressé : vérifier qu’il s’agit de sous-ensembles et non de trois montants cumulables',f"finance:{f['id']}",f['fiscal_year'],'Conserver un enjeu principal et les états en sous-ensemble')
        if f.get('ipbox_tax_rate')==10 and not f.get('document_id'):
            add('TAUX_IPBOX_NON_SOURCE','info',f['family_id'],'Taux 10 % renseigné par défaut ; ce n’est pas une mesure documentaire',f"finance:{f['id']}",f['fiscal_year'],'Afficher taux théorique, non taux vérifié')
    for (fid,y),fr in by_year.items():
        if len(fr)>1:
            add('PLUSIEURS_LIGNES_FINANCIERES','critical',fid,f'{len(fr)} lignes pour le même couple dossier/exercice',','.join(str(x['id']) for x in fr),y,'Réconcilier les sources financières avant de sommer')
    # An exposure without page-level evidence may still be valid tracker data; it must not
    # receive the same evidence quality as a confirmed amount from an administrative act.
    indexed={case_to_fam.get(d['case_id']) for d in docs if (d.get('readable') or 0)>0}
    for (fid,y),fr in by_year.items():
        if fid not in indexed and any(float(r.get('is_gain_claimed') or 0)>0 for r in fr):
            add('ENJEU_SANS_PIECE_LISIBLE','review',fid,'Enjeu suivi sans document indexé permettant un contrôle indépendant',','.join('finance:'+str(r['id']) for r in fr),y,'Ne pas présenter le montant comme vérifié par pièce')
    by_fy=defaultdict(set)
    for s in sources:
        for y in re.findall(r'(?<!\d)20\d{2}(?!\d)',str(s.get('fiscal_years') or '')):
            if s.get('status'):by_fy[(s['family_id'],y)].add(key_text(s['status']))
    for (fid,y),statuses in by_fy.items():
        # No speculative ranking: the issue is reviewable; do not arbitrarily choose
        # the latest date over a formally documented judicial act.
        if any('favor' in x or 'accept' in x for x in statuses) and any('cours' in x or 'instruction' in x for x in statuses):
            add('ISSUES_SOURCES_DIVERGENTES','critical',fid,'Suivis favorables et en cours pour le même exercice',','.join(statuses),y,'Demander pièce/décision : conserver statuts des sources distincts')
    priorities={'critical':0,'review':1,'info':2}
    items.sort(key=lambda a:(priorities[a['severity']],a['code'],a['company'],a['fiscal_year']))
    counts={x:sum(i['severity']==x for i in items) for x in ('critical','review','info')}
    codes={k:sum(i['code']==k for i in items) for k in sorted({i['code'] for i in items})}
    return {'ok':bool(fk_enabled) and not fk_violations,'foreign_keys_enabled':bool(fk_enabled),
            'foreign_key_violations':len(fk_violations),'totals':counts,'by_code':codes,
            'items':items[:max(0,min(2000,int(limit)))], 'total_items':len(items),
            'method':'Alertes de conformité et de couverture; aucune correction juridique ou montant effectué automatiquement.'}
