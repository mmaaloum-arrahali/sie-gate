from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List

from .storage import rows


def _norm(v: Any) -> str:
    s = unicodedata.normalize('NFKD', str(v or ''))
    s = ''.join(c for c in s if not unicodedata.combining(c)).upper()
    s = s.replace('’', "'")
    return re.sub(r'[^A-Z0-9]+', ' ', s).strip()


def authority_key(v: Any) -> str:
    from .admin_units import administration_parts
    return _norm(administration_parts("service",v)["name"])


def _title_place(v: str) -> str:
    words=[]
    for w in str(v or '').strip().split():
        if w.upper() in {'IDF','DVNI','DSCF','DIRCOFI','DRFIP','DDFIP','PCE','TA','CAA'}:
            words.append(w.upper())
        elif len(w) <= 2 and w.isupper():
            words.append(w)
        else:
            words.append(w.capitalize())
    return ' '.join(words)


_CONTROL_MARKERS = (
    'DIRCOFI', 'DIRECTION SPECIALISEE DE CONTROLE FISCAL', 'DIRECTION SPECIALISEE DU CONTROLE FISCAL',
    'DIR SPEC DE CONTROLE FISCAL', 'DSCF', 'DICOFI', 'DCF ',
    'DIRECTION DES VERIFICATIONS NATIONALES ET INTERNATIONALES', 'DVNI',
    'BRIGADE DE VERIFICATION', 'BRIGADE DE VEIRIFICATION', ' BDV',
    'POLE DE CONTROLE ET D EXPERTISE', 'PCE ',
)


def is_control_authority(raw: Any) -> bool:
    n=_norm(raw)
    return bool(n and any(m.strip() in n for m in _CONTROL_MARKERS))


def canonical_control_direction(raw: Any) -> Dict[str, str]:
    """Conservative normalization of an explicitly named tax-control authority.

    The function never turns a plain SIE into a control direction.  A brigade is kept as
    a secondary unit while the parent label is normalized only from words present in the
    source itself.  No territorial competence is inferred.
    """
    original=' '.join(str(raw or '').split())
    n=_norm(original)
    if not n or not is_control_authority(original):
        return {'direction':'','unit':'','raw':original,'confidence':'none'}

    unit=''
    m=re.search(r'\b(\d{1,2})(?:ER|E|EME|ÈME)?\s+(?:BRIGADE\s+DE\s+V(?:E|É|EI)RIFICATION|BDV)\b',n)
    if m:
        unit=f"{int(m.group(1))}e brigade de vérification"
    elif 'BRIGADE DE VERIFICATION' in n or 'BRIGADE DE VEIRIFICATION' in n or re.search(r'\bBDV\b',n):
        unit='Brigade de vérification · numéro à qualifier'

    if 'DIRECTION DES VERIFICATIONS NATIONALES ET INTERNATIONALES' in n or re.search(r'\bDVNI\b',n):
        return {'direction':'DVNI','unit':unit,'raw':original,'confidence':'explicit'}

    if any(x in n for x in ('DIRCOFI','DIRECTION SPECIALISEE DE CONTROLE FISCAL','DIRECTION SPECIALISEE DU CONTROLE FISCAL','DIR SPEC DE CONTROLE FISCAL','DSCF','DICOFI')):
        territories=[
            ('ILE DE FRANCE','Île-de-France'),('SUD PYRENEES','Sud-Pyrénées'),('SUD OUEST','Sud-Ouest'),
            ('NOUVELLE AQUITAINE','Nouvelle-Aquitaine'),('CENTRE EST','Centre-Est'),('SUD EST','Sud-Est'),
            ('OCCITANIE','Occitanie'),('RENNES','Rennes'),('EST','Est'),('CENTRE OUEST','Centre-Ouest'),
        ]
        territory=next((label for token,label in sorted(territories,key=lambda pair:-len(pair[0])) if re.search(r'\b'+token+r'\b',n)),'')
        label='Direction spécialisée de contrôle fiscal'
        if territory: label+=f' · {territory}'
        return {'direction':label,'unit':unit,'raw':original,'confidence':'explicit'}

    # Legacy wording "DCF Île-de-France" is retained as DCF because the source itself uses it.
    if re.search(r'\bDCF\b',n):
        tail=''
        if 'ILE DE FRANCE' in n:tail='Île-de-France'
        return {'direction':'DCF'+(f' · {tail}' if tail else ''),'unit':unit,'raw':original,'confidence':'explicit'}

    if 'POLE DE CONTROLE ET D EXPERTISE' in n or re.search(r'\bPCE\b',n):
        # Location is useful, but only if it is explicitly present after PCE / in the source.
        location=''
        m=re.search(r'\bPCE\s+(?:DE\s+)?([A-Z][A-Z0-9 ]{2,35})$',n)
        if m: location=_title_place(m.group(1))
        return {'direction':'Pôle de contrôle et d’expertise'+(f' · {location}' if location else ''),'unit':unit,'raw':original,'confidence':'explicit'}

    # A bare brigade is a control unit but the parent direction is unknown.
    if unit:
        return {'direction':'Direction de contrôle à qualifier','unit':unit,'raw':original,'confidence':'partial'}
    return {'direction':'','unit':'','raw':original,'confidence':'none'}


_TRIBUNAL_CITY_ALIASES={
    'CERGY PONTOISE':'Cergy-Pontoise', 'MONTPELLIER':'Montpellier','MARSEILLE':'Marseille',
    'BORDEAUX':'Bordeaux','VERSAILLES':'Versailles','TOULOUSE':'Toulouse','NANCY':'Nancy',
    'GRENOBLE':'Grenoble','PARIS':'Paris','LILLE':'Lille','AMIENS':'Amiens','RENNES':'Rennes',
    'MONTREUIL':'Montreuil','POITIERS':'Poitiers','POITIER':'Poitiers',
}


def canonical_tribunal(raw: Any) -> Dict[str,str]:
    original=' '.join(str(raw or '').split())
    n=_norm(original)
    if not n:
        return {'tribunal':'','level':'','raw':original,'confidence':'none'}
    level=''
    if re.search(r'\bCAA\b',n) or 'COUR ADMINISTRATIVE D APPEL' in n:
        level='CAA'
    elif re.search(r'\bTA\b',n) or 'TRIBUNAL ADMINISTRATIF' in n:
        level='TA'
    else:
        return {'tribunal':'','level':'','raw':original,'confidence':'none'}
    city=''
    for token,label in sorted(_TRIBUNAL_CITY_ALIASES.items(), key=lambda kv: len(kv[0]), reverse=True):
        if re.search(r'\b'+re.escape(token)+r'\b',n):
            city=label;break
    label=f'{level} {city}'.strip() if city else f'{level} · juridiction à qualifier'
    return {'tribunal':label,'level':level,'raw':original,'confidence':'explicit' if city else 'partial'}


def _best(values: Iterable[str]) -> str:
    vals=[v for v in values if v]
    return Counter(vals).most_common(1)[0][0] if vals else ''


def family_authority_context() -> Dict[str,Dict[str,Any]]:
    """Canonical control-direction and court dimensions by family.

    Current operational rows are preferred. Historical rows remain available as aliases so
    the BI can explain older control/contentious paths without overwriting the current source.
    """
    from .scope_policy import is_ipbox_record
    raw=rows("""SELECT family_id,administration,tribunal,procedure_type,status,comments,is_current,source_priority,last_seen_at,id,device,raw_json
                FROM source_records WHERE family_id IS NOT NULL
                ORDER BY is_current DESC, source_priority DESC, COALESCE(last_seen_at,'' ) DESC, id DESC""")
    by=defaultdict(lambda:{'directions_current':[],'directions_all':[],'units':[],'tribunals_current':[],'tribunals_all':[],
                           'direction_variants':Counter(),'tribunal_variants':Counter(),'needs_caa_qualification':False})
    for r in raw:
        if not is_ipbox_record(r):continue
        fid=r.get('family_id');d=by[fid]
        ca=canonical_control_direction(r.get('administration'))
        if ca['direction']:
            d['directions_all'].append(ca['direction']);d['direction_variants'][ca['raw']]+=1
            if ca['unit']:d['units'].append(ca['unit'])
            if int(r.get('is_current') or 0):d['directions_current'].append(ca['direction'])
        tr=canonical_tribunal(r.get('tribunal'))
        if tr['tribunal']:
            d['tribunals_all'].append(tr['tribunal']);d['tribunal_variants'][tr['raw']]+=1
            if int(r.get('is_current') or 0):d['tribunals_current'].append(tr['tribunal'])
        proc=_norm(' '.join([str(r.get('procedure_type') or ''),str(r.get('status') or '')]))
        if ('CTX CAA' in proc or re.search(r'\bCAA\b',proc)) and int(r.get('is_current') or 0) and not (tr['tribunal'] and tr.get('level')=='CAA'):
            d['needs_caa_qualification']=True
    out={}
    for fid,d in by.items():
        direction=_best(d['directions_current']) or _best(d['directions_all'])
        # A current CAA path must not be hidden by an older TA value. If the appeal court
        # is not explicitly named, surface the qualification gap instead of inferring a court.
        tribunal=('CAA · juridiction à qualifier' if d['needs_caa_qualification'] else (_best(d['tribunals_current']) or _best(d['tribunals_all'])))
        out[fid]={
            'control_direction':direction,
            'control_unit':_best(d['units']),
            'tribunal':tribunal,
            'tribunals_all':sorted(set(d['tribunals_all'] + ([tribunal] if tribunal else []))),
            'control_direction_variants':[x for x,_ in d['direction_variants'].most_common()],
            'tribunal_variants':[x for x,_ in d['tribunal_variants'].most_common()],
            'authority_quality':('qualified' if direction or (tribunal and 'à qualifier' not in tribunal) else 'partial' if tribunal else 'none'),
        }
    return out


def authority_quality_report() -> Dict[str,Any]:
    ctx=family_authority_context()
    dirs=Counter(v.get('control_direction') for v in ctx.values() if v.get('control_direction'))
    courts=Counter(v.get('tribunal') for v in ctx.values() if v.get('tribunal'))
    return {
        'families_with_control_direction':sum(1 for v in ctx.values() if v.get('control_direction')),
        'families_with_tribunal':sum(1 for v in ctx.values() if v.get('tribunal')),
        'control_directions':[{'label':k,'families':v} for k,v in dirs.most_common()],
        'tribunals':[{'label':k,'families':v} for k,v in courts.most_common()],
        'unqualified_caa':sum(1 for v in ctx.values() if v.get('tribunal')=='CAA · juridiction à qualifier'),
    }


def self_test() -> Dict[str,Any]:
    tests=[]
    def add(name,ok,detail=''): tests.append({'name':name,'ok':bool(ok),'detail':detail})
    add('SIE ordinaire non promu en direction',not is_control_authority('SIE Bordeaux'),'SIE Bordeaux')
    d=canonical_control_direction('Direction spécialisée de contrôle fiscal Sud Pyrénées 9ème Brigade de vérification')
    add('DSCF et brigade séparées',d['direction']=='Direction spécialisée de contrôle fiscal · Sud-Pyrénées' and d['unit']=='9e brigade de vérification',str(d))
    t=canonical_tribunal('TA MARSEILLE');add('TA normalisé',t['tribunal']=='TA Marseille',str(t))
    ctx=family_authority_context();add('Directions présentes',sum(1 for x in ctx.values() if x.get('control_direction'))>=10)
    add('Tribunaux présents',sum(1 for x in ctx.values() if x.get('tribunal'))>=10)
    add('CAA non inférée mais signalée',any(x.get('tribunal')=='CAA · juridiction à qualifier' for x in ctx.values()))
    return {'ok':all(x['ok'] for x in tests),'passed':sum(1 for x in tests if x['ok']),'total':len(tests),'tests':tests}
