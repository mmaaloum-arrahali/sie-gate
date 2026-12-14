from __future__ import annotations
from collections import Counter, defaultdict
from datetime import datetime
import math,re,statistics,unicodedata

from .storage import rows
from .analytics import normalize_unit

POSITIVE_WORDS=(
    'rembours', 'clos - accepte', 'clos - accepté', 'admission totale',
    'controle fiscal (accepte)', 'contrôle fiscal (accepté)',
)
NEGATIVE_WORDS=(
    'rejet rpc', 'rejet -', 'redressement', 'refus', 'mise en recouvrement',
)


def _ascii(s):
    return ''.join(c for c in unicodedata.normalize('NFKD',str(s or '')) if not unicodedata.combining(c)).lower()


def _status_direction(status):
    s=_ascii(status)
    if any(_ascii(k) in s for k in POSITIVE_WORDS): return 1
    if any(_ascii(k) in s for k in NEGATIVE_WORDS): return -1
    # TA/contentieux alone is not a substantive outcome.
    return 0


def _case_direction(outcome):
    o=(outcome or '').lower()
    if o in {'favorable','favorable_partiel'}: return 1
    if o=='defavorable': return -1
    return 0


def _dates_in_text(value):
    s=str(value or '')
    out=[]
    for y,m,d in re.findall(r'\b(20\d{2})[-/.](\d{1,2})[-/.](\d{1,2})\b',s):
        try: out.append(datetime(int(y),int(m),int(d)).date())
        except: pass
    for d,m,y in re.findall(r'\b(\d{1,2})[-/.](\d{1,2})[-/.](20\d{2})\b',s):
        try: out.append(datetime(int(y),int(m),int(d)).date())
        except: pass
    return out


def _best_date(*values):
    ds=[]
    for v in values:
        if not v: continue
        ds.extend(_dates_in_text(v))
    return max(ds).isoformat() if ds else ''


def _amount(value):
    s=str(value or '').replace('\xa0',' ')
    # Keep amounts rather than years/dates; this is only an operational magnitude.
    vals=[]
    for raw in re.findall(r'(?<!\d)(\d{1,3}(?:[ .]\d{3})+(?:[,.]\d+)?|\d{4,}(?:[,.]\d+)?)\s*€?',s):
        try:
            v=float(raw.replace(' ','').replace('.','').replace(',','.'))
            if 1000 <= v <= 1_000_000_000: vals.append(v)
        except: pass
    return max(vals) if vals else 0.0


def _quantiles(values):
    a=sorted(v for v in values if v>0)
    if not a:return (0.0,0.0)
    def q(p):
        if len(a)==1:return a[0]
        pos=(len(a)-1)*p;lo=int(math.floor(pos));hi=int(math.ceil(pos))
        if lo==hi:return a[lo]
        return a[lo]+(a[hi]-a[lo])*(pos-lo)
    return q(.33),q(.67)


def _band(v,q1,q2):
    if not v:return 'Non chiffré'
    if v<=q1:return 'Faible'
    if v<=q2:return 'Moyen'
    return 'Élevé'


def _procedure_group(value):
    v=(value or '').lower()
    if any(k in v for k in ['contrôle','controle','rectification','audit','vérification','verification']):return 'Contrôle fiscal'
    if any(k in v for k in ['dic','réclamation','reclamation','rpc']):return 'DIC / réclamation'
    if any(k in v for k in ['ta','tribunal','contentieux','caa','conseil']):return 'Contentieux'
    return 'Autre / non qualifié'

def _matched_stake_delta(before,after):
    """Compare before/after inside the same stake bands to reduce composition bias."""
    parts=[]
    for band in ('Faible','Moyen','Élevé'):
        b=[x for x in before if x.get('stake_band')==band];a=[x for x in after if x.get('stake_band')==band]
        if not b or not a:continue
        rb=sum(1 for x in b if x['direction']>0)/len(b);ra=sum(1 for x in a if x['direction']>0)/len(a)
        w=min(len(b),len(a));parts.append((w,ra-rb,band,len(b),len(a)))
    support=sum(x[0] for x in parts)
    if not support:return None
    delta=sum(w*d for w,d,*_ in parts)/support
    return {'delta_pp':round(100*delta,1),'support':support,'bands':[{'band':band,'before_n':bn,'after_n':an} for _,_,band,bn,an in parts]}

def _change_point(points):
    dated=[p for p in points if p.get('date') and p.get('direction') in (-1,1)]
    dated.sort(key=lambda x:(x['date'],x.get('family_id',''),x.get('source_rank',0)))
    # One decisive signal per family/date/SIE; prefer PDF over tracker.
    ded={}
    for p in dated:
        k=(p.get('family_id'),p.get('fiscal_years') or '',p['date'])
        if k not in ded or p.get('source_rank',0)>ded[k].get('source_rank',0):ded[k]=p
    dated=sorted(ded.values(),key=lambda x:x['date'])
    n=len(dated)
    if n<5:return None
    best=None
    for i in range(2,n-1):
        if n-i<2:continue
        before=dated[:i];after=dated[i:]
        rb=sum(1 for x in before if x['direction']>0)/len(before)
        ra=sum(1 for x in after if x['direction']>0)/len(after)
        delta=ra-rb
        score=abs(delta)*math.sqrt(len(before)*len(after)/n)
        cand=(score,abs(delta),i,rb,ra)
        if best is None or cand>best:best=cand
    if not best or best[1]<.30:return None
    _,absd,i,rb,ra=best
    conf='renforcé' if n>=10 and i>=4 and n-i>=4 else ('répété' if n>=7 else 'exploratoire')
    direction='assouplissement' if ra>rb else 'durcissement'
    before=dated[:i];after=dated[i:]
    b_amount=[float(x.get('amount') or 0) for x in before if float(x.get('amount') or 0)>0];a_amount=[float(x.get('amount') or 0) for x in after if float(x.get('amount') or 0)>0]
    bmed=statistics.median(b_amount) if b_amount else 0.0;amed=statistics.median(a_amount) if a_amount else 0.0
    amount_ratio=(amed/bmed) if bmed and amed else None
    source_before=sum(1 for x in before if x.get('source_rank',0)>=3)/len(before);source_after=sum(1 for x in after if x.get('source_rank',0)>=3)/len(after)
    matched=_matched_stake_delta(before,after)
    # Procedure-mix control: a SIE can look harsher simply because the later cohort contains
    # more controls/contentious cases. Keep that as an explicit confounder.
    def mix(arr):
        c=Counter(_procedure_group(x.get('procedure')) for x in arr);n=max(1,len(arr));return {k:v/n for k,v in c.items()}
    mb,ma=mix(before),mix(after);proc_shift=max([abs(ma.get(k,0)-mb.get(k,0)) for k in set(mb)|set(ma)] or [0])
    confounders=[]
    if amount_ratio and (amount_ratio>=1.8 or amount_ratio<=.55):confounders.append('mix d’enjeux financiers très différent avant/après')
    if matched and abs(100*(ra-rb))>=30 and abs(matched['delta_pp'])<20:confounders.append('rupture brute fortement réduite après comparaison à niveau d’enjeu comparable')
    if abs(source_after-source_before)>=.45:confounders.append('mix de sources PDF/suivi très différent avant/après')
    if proc_shift>=.50:confounders.append('mix de procédures très différent avant/après')
    # If the apparent posture change coincides with a strong composition shift, keep the signal
    # but downgrade its interpretation. This is much safer than calling it a doctrine change.
    if confounders and conf=='renforcé':conf='répété'
    elif confounders and conf=='répété':conf='exploratoire'
    return {
        'date':dated[i]['date'],'direction':direction,'before_rate':round(100*rb,1),'after_rate':round(100*ra,1),
        'delta_pp':round(100*(ra-rb),1),'before_n':i,'after_n':n-i,'n':n,'confidence':conf,
        'before_median_stake':round(bmed,2),'after_median_stake':round(amed,2),'stake_ratio':round(amount_ratio,2) if amount_ratio else None,
        'pdf_share_before':round(100*source_before,1),'pdf_share_after':round(100*source_after,1),'procedure_mix_shift_pp':round(100*proc_shift,1),'confounders':confounders,
        'stake_matched':matched,
        'adjusted_interpretation':('rupture à surveiller, composition du portefeuille à contrôler' if confounders else 'rupture non expliquée par un changement majeur de composition détecté'),
        'note':'Rupture statistique descriptive sur les issues observées ; elle ne prouve pas à elle seule un changement de doctrine. Le moteur contrôle aussi les changements de niveau d’enjeu et de mix de sources.'
    }


def posture_points(region=''):
    points=[]
    # Documented decisions: strongest evidence.
    sql="""SELECT c.id case_id,c.family_id,c.fiscal_years,c.doc_date,c.outcome,c.source_quality,c.learning_region,c.sie,c.procedure_type,
            f.company_display,f.manual_sie,f.manual_region
            FROM cases c LEFT JOIN case_families f ON f.id=c.family_id
            WHERE c.validated=1 AND c.family_id IS NOT NULL AND COALESCE(c.source_quality,'') NOT IN ('taxpayer_submission','procedure_admin')"""
    for r in rows(sql):
        direction=_case_direction(r.get('outcome'))
        if not direction:continue
        reg=(r.get('manual_region') or r.get('learning_region') or '').strip()
        if region and reg!=region:continue
        sie=normalize_unit(r.get('manual_sie') or r.get('sie') or '')
        if not sie:continue
        date=_best_date(r.get('doc_date'))
        points.append({'sie':sie,'region':reg,'family_id':r.get('family_id'),'company':r.get('company_display') or r.get('family_id'),
                       'date':date,'fiscal_years':r.get('fiscal_years') or '','procedure':r.get('procedure_type') or '','direction':direction,'source':'PDF / décision','source_rank':3,'amount':0.0,'status':r.get('outcome')})
    # Tracker outcomes: useful for operational posture, but lower evidentiary grade.
    for r in rows("""SELECT s.*,f.company_display,f.manual_sie,f.manual_region FROM source_records s
                     LEFT JOIN case_families f ON f.id=s.family_id WHERE s.family_id IS NOT NULL"""):
        direction=_status_direction(r.get('status'))
        if not direction:continue
        reg=(r.get('manual_region') or r.get('learning_region') or '').strip()
        if region and reg!=region:continue
        sie=normalize_unit(r.get('manual_sie') or r.get('administration') or '')
        if not sie:continue
        date=_best_date(r.get('refund_date'),r.get('lastdate'),r.get('claim_date'),r.get('dic_date'))
        points.append({'sie':sie,'region':reg,'family_id':r.get('family_id'),'company':r.get('company_display') or r.get('company') or r.get('family_id'),
                       'date':date,'fiscal_years':r.get('fiscal_years') or '','procedure':r.get('procedure_type') or '','direction':direction,'source':'Suivi opérationnel','source_rank':1,'amount':_amount(r.get('amount')),'status':r.get('status')})
    # Enrich amounts from structured finance, without changing the outcome source.
    amounts=defaultdict(list)
    for f in rows("""SELECT family_id,fiscal_year,is_gain_claimed,is_gain_redressed,is_gain_accepted,is_gain_refunded
                   FROM case_year_financials"""):
        v=max(float(f.get('is_gain_claimed') or 0),float(f.get('is_gain_redressed') or 0),float(f.get('is_gain_accepted') or 0),float(f.get('is_gain_refunded') or 0))
        if v>0:amounts[f['family_id']].append(v)
    for p in points:
        if not p['amount'] and amounts.get(p['family_id']):p['amount']=statistics.median(amounts[p['family_id']])
    return points


def posture_intelligence(region=''):
    pts=posture_points(region)
    q1,q2=_quantiles([p['amount'] for p in pts])
    by=defaultdict(list)
    for p in pts:
        p['stake_band']=_band(p['amount'],q1,q2);by[p['sie']].append(p)
    sies=[];shifts=[];amount_effects=[]
    decisive_by_sie={}
    for sie,arr in by.items():
        # One final point per family for aggregate friendliness; PDF takes priority, then latest dated signal.
        fams=defaultdict(list)
        for p in arr:fams[(p['family_id'],p.get('fiscal_years') or '')].append(p)
        decisive=[]
        for fid,v in fams.items():
            v=sorted(v,key=lambda p:(p.get('source_rank',0),p.get('date') or ''),reverse=True)
            decisive.append(v[0])
        decisive_by_sie[sie]=decisive
        n=len(decisive);pos=sum(1 for p in decisive if p['direction']>0);neg=n-pos
        rate=100*pos/n if n else 0
        pdf=sum(1 for p in decisive if p['source_rank']>=3)
        dated=sum(1 for p in arr if p.get('date'))
        bands=[]
        for band in ('Faible','Moyen','Élevé'):
            aa=[p for p in decisive if p['stake_band']==band]
            if aa:bands.append({'band':band,'n':len(aa),'favorable':sum(1 for p in aa if p['direction']>0),'rate':round(100*sum(1 for p in aa if p['direction']>0)/len(aa),1),'median_amount':round(statistics.median([p['amount'] for p in aa if p['amount']]) if any(p['amount'] for p in aa) else 0,2)})
        effect=None
        eligible=[b for b in bands if b['n']>=2]
        if len(eligible)>=2:
            high=max(eligible,key=lambda b:['Faible','Moyen','Élevé'].index(b['band']))
            low=min(eligible,key=lambda b:['Faible','Moyen','Élevé'].index(b['band']))
            delta=low['rate']-high['rate']
            if abs(delta)>=25:
                effect={'direction':'enjeux faibles plus fluides' if delta>0 else 'enjeux élevés plus fluides','delta_pp':round(delta,1),'low':low,'high':high,'confidence':'indicatif' if min(low['n'],high['n'])<4 else 'répété'}
                amount_effects.append({'sie':sie,**effect})
        shift=_change_point(arr)
        if shift:shifts.append({'sie':sie,**shift})
        sies.append({'sie':sie,'families':n,'favorable':pos,'adverse':neg,'favorable_rate':round(rate,1),'pdf_decisions':pdf,'dated_signals':dated,
                     'median_stake':round(statistics.median([p['amount'] for p in decisive if p['amount']]) if any(p['amount'] for p in decisive) else 0,2),
                     'bands':bands,'amount_effect':effect,'shift':shift,'confidence':'renforcée' if n>=10 else ('répétée' if n>=6 else ('indicative' if n>=3 else 'exploratoire'))})
    # Composition-adjusted posture.  Compare each SIE with the national outcome rate
    # of dossiers carrying the same stake band and procedure family.  This prevents a
    # service handling mostly high-stake controls from looking artificially harsher.
    all_decisive=[p for vv in decisive_by_sie.values() for p in vv]
    strata=defaultdict(list);stake_only=defaultdict(list);proc_only=defaultdict(list)
    for p in all_decisive:
        key=(p.get('stake_band') or 'Non chiffré',_procedure_group(p.get('procedure')))
        strata[key].append(p['direction']);stake_only[key[0]].append(p['direction']);proc_only[key[1]].append(p['direction'])
    global_rate=(sum(1 for p in all_decisive if p['direction']>0)/len(all_decisive)) if all_decisive else 0.0
    adjusted=[]
    by_sie_row={x['sie']:x for x in sies}
    for sie,decisive in decisive_by_sie.items():
        if not decisive:continue
        expected=[];supports=[]
        for p in decisive:
            key=(p.get('stake_band') or 'Non chiffré',_procedure_group(p.get('procedure')))
            sample=strata.get(key,[])
            # Exclude the current point when the stratum is reasonably populated to
            # avoid comparing a SIE to itself too strongly.
            if len(sample)>=4:
                pos=sum(1 for x in sample if x>0)-(1 if p['direction']>0 else 0);den=len(sample)-1
                rate=pos/max(1,den);support=den;basis='enjeu + procédure'
            elif len(stake_only.get(key[0],[]))>=4:
                ss=stake_only[key[0]];rate=sum(1 for x in ss if x>0)/len(ss);support=len(ss);basis='niveau d’enjeu'
            elif len(proc_only.get(key[1],[]))>=4:
                ss=proc_only[key[1]];rate=sum(1 for x in ss if x>0)/len(ss);support=len(ss);basis='type de procédure'
            else:
                rate=global_rate;support=len(all_decisive);basis='portefeuille global'
            expected.append(rate);supports.append((support,basis))
        observed=sum(1 for p in decisive if p['direction']>0)/len(decisive)
        exp=sum(expected)/len(expected) if expected else global_rate
        delta=100*(observed-exp)
        avg_support=round(sum(x[0] for x in supports)/len(supports),1) if supports else 0
        basis_counts=Counter(x[1] for x in supports)
        confidence='renforcée' if len(decisive)>=10 and avg_support>=8 else ('répétée' if len(decisive)>=6 else ('indicative' if len(decisive)>=4 else 'exploratoire'))
        signal='dans la norme du profil comparable'
        if delta>=20:signal='plus fluide que le profil comparable'
        elif delta<=-20:signal='plus défavorable que le profil comparable'
        comp={'observed_rate':round(100*observed,1),'expected_rate':round(100*exp,1),'delta_pp':round(delta,1),'n':len(decisive),'reference_support':avg_support,
              'basis':basis_counts.most_common(1)[0][0] if basis_counts else 'portefeuille global','signal':signal,'confidence':confidence,
              'note':"Écart descriptif ajusté du niveau d’enjeu et du type de procédure quand le corpus le permet ; ce n’est pas une note de doctrine."}
        if sie in by_sie_row:by_sie_row[sie]['composition_adjusted']=comp
        if len(decisive)>=4 and abs(delta)>=20:adjusted.append({'sie':sie,**comp})
    adjusted.sort(key=lambda x:(abs(x['delta_pp']),x['n']),reverse=True)
    sies.sort(key=lambda x:(x['families'],x['pdf_decisions']),reverse=True)
    shifts.sort(key=lambda x:(abs(x['delta_pp']),x['n']),reverse=True)
    amount_effects.sort(key=lambda x:abs(x['delta_pp']),reverse=True)
    # Same algorithm at regional level gives a useful fallback while individual SIE
    # samples are still sparse.  It is kept separate from SIE conclusions.
    region_groups=defaultdict(list)
    for p in pts:
        if p.get('region'):region_groups[p['region']].append(p)
    region_posture=[];region_shifts=[];region_amount_effects=[]
    for rname,arr in region_groups.items():
        keys=defaultdict(list)
        for p in arr:keys[(p['family_id'],p.get('fiscal_years') or '')].append(p)
        dec=[]
        for _,vv in keys.items():
            vv=sorted(vv,key=lambda p:(p.get('source_rank',0),p.get('date') or ''),reverse=True);dec.append(vv[0])
        n=len(dec);pos=sum(1 for p in dec if p['direction']>0)
        bands=[]
        for band in ('Faible','Moyen','Élevé'):
            aa=[p for p in dec if p['stake_band']==band]
            if aa:bands.append({'band':band,'n':len(aa),'rate':round(100*sum(1 for p in aa if p['direction']>0)/len(aa),1)})
        effect=None;eligible=[b for b in bands if b['n']>=3]
        if len(eligible)>=2:
            low=min(eligible,key=lambda b:['Faible','Moyen','Élevé'].index(b['band']));high=max(eligible,key=lambda b:['Faible','Moyen','Élevé'].index(b['band']));delta=low['rate']-high['rate']
            if abs(delta)>=20:effect={'direction':'enjeux faibles plus fluides' if delta>0 else 'enjeux élevés plus fluides','delta_pp':round(delta,1),'low':low,'high':high,'confidence':'indicatif' if min(low['n'],high['n'])<5 else 'répété'};region_amount_effects.append({'region':rname,**effect})
        shift=_change_point(arr)
        if shift:region_shifts.append({'region':rname,**shift})
        region_posture.append({'region':rname,'observations':n,'favorable':pos,'adverse':n-pos,'favorable_rate':round(100*pos/n,1) if n else 0,'bands':bands,'amount_effect':effect,'shift':shift})
    region_posture.sort(key=lambda x:x['observations'],reverse=True);region_shifts.sort(key=lambda x:(abs(x['delta_pp']),x['n']),reverse=True);region_amount_effects.sort(key=lambda x:abs(x['delta_pp']),reverse=True)
    # High-value insights beyond eye-level counts.
    insights=[]
    for x in shifts[:5]:
        verb='se durcit' if x['direction']=='durcissement' else 'devient plus fluide'
        insights.append({'kind':'posture_shift','title':f"{x['sie']} {verb}",
                         'detail':f"Rupture autour du {x['date']} : {x['before_rate']} % favorables avant ({x['before_n']} signaux) vs {x['after_rate']} % après ({x['after_n']})." + (f" Prudence : {', '.join(x.get('confounders') or [])}." if x.get('confounders') else ''),
                         'confidence':x['confidence'],'date':x['date'],'sie':x['sie']})
    for x in amount_effects[:5]:
        insights.append({'kind':'amount_effect','title':f"Effet d’enjeu possible · {x['sie']}",
                         'detail':f"{x['low']['band']} : {x['low']['rate']} % favorables ({x['low']['n']}) vs {x['high']['band']} : {x['high']['rate']} % ({x['high']['n']}). Écart {abs(x['delta_pp'])} points.",
                         'confidence':x['confidence'],'sie':x['sie']})
    for x in adjusted[:5]:
        direction='plus fluide' if x['delta_pp']>0 else 'plus défavorable'
        insights.append({'kind':'composition_adjusted','title':f"Posture ajustée · {x['sie']} {direction}",
                         'detail':f"Observé {x['observed_rate']} % favorable vs {x['expected_rate']} % attendu pour un portefeuille comparable ; écart {x['delta_pp']:+.1f} points sur {x['n']} observations. Référence : {x['basis']}.",
                         'confidence':x['confidence'],'sie':x['sie']})
    for x in region_shifts[:3]:
        verb='se durcit' if x['direction']=='durcissement' else 'devient plus fluide'
        insights.append({'kind':'region_shift','title':f"Signal régional · {x['region']} {verb}",'detail':f"Rupture autour du {x['date']} : {x['before_rate']} % favorables avant vs {x['after_rate']} % après ({x['n']} signaux datés)." + (f" Prudence : {', '.join(x.get('confounders') or [])}." if x.get('confounders') else ''),'confidence':x['confidence'],'region':x['region']})
    for x in region_amount_effects[:3]:
        insights.append({'kind':'region_amount_effect','title':f"Effet d’enjeu régional · {x['region']}",'detail':f"{x['low']['band']} : {x['low']['rate']} % favorables vs {x['high']['band']} : {x['high']['rate']} % ; écart {abs(x['delta_pp'])} points.",'confidence':x['confidence'],'region':x['region']})
    return {'region':region,'points':len(pts),'sies':sies,'shifts':shifts,'amount_effects':amount_effects,'composition_adjusted':adjusted,'regions':region_posture,'region_shifts':region_shifts,'region_amount_effects':region_amount_effects,'insights':insights,
            'amount_thresholds':{'low_max':round(q1,2),'medium_max':round(q2,2)},
            'method_note':"La posture SIE combine les décisions PDF (prioritaires) et, à défaut, les issues opérationnelles du suivi. Les changements de posture et effets d'enjeu sont des signaux descriptifs avec taille d'échantillon ; ils n'affirment jamais une doctrine sans pièce."}


def self_test():
    d=posture_intelligence()
    tests=[
        {'name':'Points de posture disponibles','ok':d['points']>0,'detail':f"{d['points']} signaux"},
        {'name':'SIE agrégés','ok':len(d['sies'])>0,'detail':f"{len(d['sies'])} SIE/service(s)"},
        {'name':'Bornes d’enjeu calculées','ok':d['amount_thresholds']['medium_max']>=d['amount_thresholds']['low_max'],'detail':str(d['amount_thresholds'])},
        {'name':'TA seul non classé comme rejet','ok':_status_direction('Saisine du TA')==0,'detail':'contentieux ≠ issue défavorable'},
        {'name':'Remboursement classé favorable','ok':_status_direction('4-Remboursé')==1,'detail':'signal opérationnel positif'},
    ]
    return {'ok':all(t['ok'] for t in tests),'tests':tests}
