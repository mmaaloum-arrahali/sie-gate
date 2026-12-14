from __future__ import annotations

import hashlib
import html
import json
import math
import re
import time
import unicodedata
import urllib.parse
import urllib.request
from collections import defaultdict
from typing import Any, Dict, List, Tuple

from .storage import db, row, rows
from .admin_units import normalize_sie
from .analytics import family_worklist

SERVICE_PUBLIC_BASE = 'https://lannuaire.service-public.gouv.fr/navigation/sie'

REGION_CENTERS = {
    'Île-de-France': (48.8566, 2.3522), 'Auvergne-Rhône-Alpes': (45.7640, 4.8357),
    'Bourgogne-Franche-Comté': (47.3220, 5.0415), 'Bretagne': (48.1173, -1.6778),
    'Centre-Val de Loire': (47.9029, 1.9093), 'Corse': (41.9192, 8.7386),
    'Grand Est': (48.5734, 7.7521), 'Hauts-de-France': (50.6292, 3.0573),
    'Normandie': (49.1829, -0.3707), 'Nouvelle-Aquitaine': (44.8378, -0.5792),
    'Occitanie': (43.6047, 1.4442), 'Pays de la Loire': (47.2184, -1.5536),
    "Provence-Alpes-Côte d’Azur": (43.2965, 5.3698), "Provence-Alpes-Côte d'Azur": (43.2965, 5.3698),
}

CITY_COORDS = {
    # Île-de-France
    'PARIS': (48.8566, 2.3522), 'CLICHY': (48.9044, 2.3063), 'MASSY': (48.7308, 2.2714),
    'VERSAILLES': (48.8014, 2.1301), 'SCEAUX': (48.7785, 2.2901), 'NANTERRE': (48.8924, 2.2060),
    'RUEIL MALMAISON': (48.8765, 2.1897), 'NEUILLY': (48.8847, 2.2685), 'NEUILLY SUR SEINE': (48.8847, 2.2685),
    'SAINT DENIS': (48.9362, 2.3574), 'BOULOGNE BILLANCOURT': (48.8352, 2.2409),
    'ISSY LES MOULINEAUX': (48.8245, 2.2743), 'CERGY': (49.0360, 2.0760), 'COURBEVOIE': (48.8970, 2.2530),
    'GUYANCOURT': (48.7710, 2.0730), 'HOUILLES': (48.9260, 2.1890), 'JUVISY': (48.6910, 2.3730),
    'LIVRY GARGAN': (48.9190, 2.5350), 'MANTES LA JOLIE': (48.9900, 1.7200), 'MEAUX': (48.9600, 2.8880),
    'MELUN': (48.5399, 2.6608), 'NOISY LE GRAND': (48.8490, 2.5520), 'PANTIN': (48.8966, 2.4017),
    'SAINT GERMAIN EN LAYE': (48.8989, 2.0938), 'SARCELLES': (48.9974, 2.3786), 'SENART': (48.627, 2.565),
    'VANVES': (48.8224, 2.2894), 'SEVRES': (48.8221, 2.2103), 'CRETEIL': (48.7904, 2.4556),
    'BOBIGNY': (48.9098, 2.4386), 'SAINT MAUR DES FOSSES': (48.7939, 2.4932),
    'ERMONT': (48.9895, 2.2569), 'ARGENTEUIL': (48.9472, 2.2467), 'PONTOISE': (49.0509, 2.1008),
    # Principales villes présentes / probables dans le corpus
    'BORDEAUX': (44.8378, -0.5792), 'ARCACHON': (44.6523, -1.1785), 'MARSEILLE': (43.2965, 5.3698),
    'TOULOUSE': (43.6047, 1.4442), 'NANTES': (47.2184, -1.5536), 'LILLE': (50.6292, 3.0573),
    'STRASBOURG': (48.5734, 7.7521), 'NANCY': (48.6921, 6.1844), 'VANDOEUVRE': (48.6603, 6.1737),
    'LORIENT': (47.7483, -3.3702), 'RENNES': (48.1173, -1.6778), 'VALENCE': (44.9334, 4.8924),
    'LYON': (45.7640, 4.8357), 'GRENOBLE': (45.1885, 5.7245), 'CHAMBERY': (45.5646, 5.9178),
    'DIJON': (47.3220, 5.0415), 'CAEN': (49.1829, -0.3707), 'ROUEN': (49.4432, 1.0993),
    'LE MANS': (48.0061, 0.1996), 'ANGERS': (47.4784, -0.5632), 'ORLEANS': (47.9029, 1.9093),
    'TOURS': (47.3941, 0.6848), 'NICE': (43.7102, 7.2620), 'MONTPELLIER': (43.6108, 3.8767),
    'ALBI': (43.9298, 2.1480), 'PERPIGNAN': (42.6887, 2.8948), 'CLERMONT FERRAND': (45.7772, 3.0870),
}

# Approximate centers for Paris arrondissements, adequate for a local corpus map.
PARIS_ARR = {
    1:(48.8626,2.3364),2:(48.8680,2.3410),3:(48.8637,2.3615),4:(48.8543,2.3576),5:(48.8448,2.3471),
    6:(48.8493,2.3325),7:(48.8565,2.3128),8:(48.8763,2.3183),9:(48.8762,2.3372),10:(48.8761,2.3590),
    11:(48.8594,2.3787),12:(48.8408,2.3882),13:(48.8322,2.3561),14:(48.8331,2.3264),15:(48.8412,2.3003),
    16:(48.8637,2.2769),17:(48.8872,2.3075),18:(48.8926,2.3444),19:(48.8869,2.3847),20:(48.8635,2.3988),
}


def _norm(v: Any) -> str:
    x = unicodedata.normalize('NFKD', str(v or ''))
    x = ''.join(c for c in x if not unicodedata.combining(c)).upper()
    return re.sub(r'[^A-Z0-9]+',' ',x).strip()


def _is_broad_geo_label(v: Any) -> bool:
    return _norm(v) in {
        'IDF','ILE DE FRANCE','ILE DE FRANCE EST','ILE DE FRANCE OUEST',
        'HAUTS DE SEINE','SEINE SAINT DENIS','YVELINES','VAL D OISE','VAL DOISE','VAL D OISE EST','VAL DOISE EST',
        'VAL D OISE OUEST','VAL DOISE OUEST','ESSONNE','VAL DE MARNE','SEINE ET MARNE',
    }


def _official_query_url(address: str) -> str:
    qs = urllib.parse.urlencode({'adressFilter': address, 'useGeolocation':'false', 'fromFilter':'true'})
    return f'{SERVICE_PUBLIC_BASE}?{qs}'


def _guess_city_from_sie(sie: str) -> str:
    n = _norm(sie)
    n = re.sub(r'\bSERVICE DES IMPOTS DES ENTREPRISES\b|\bSIE\b|\bSERVICE\b|\bDES\b|\bENTREPRISES\b',' ',n)
    n = re.sub(r'\b(?:EST|OUEST|NORD|SUD|CENTRE|CEDEX|IDF)\b',' ',n)
    n = re.sub(r'\s+',' ',n).strip()
    return n


def _coords_for(sie: str, city: str, postcode: str, region: str) -> Dict[str, Any]:
    joined = _norm(' '.join([sie or '', city or '']))
    m = re.search(r'\bPARIS\s*(1[0-9]|20|[1-9])\s*E?\b', joined)
    if not m and re.match(r'^75\d{3}$', str(postcode or '')):
        arr = int(str(postcode)[-2:])
        if 1 <= arr <= 20: m = type('M', (), {'group': lambda self, _: str(arr)})()
    if m:
        arr = int(m.group(1)); lat, lon = PARIS_ARR[arr]
        return {'lat':lat,'lon':lon,'quality':'arrondissement','label':f'Paris {arr}e'}
    candidates=[_norm(city), _guess_city_from_sie(sie)]
    # Longest known city contained in either label wins (avoids PARIS before a fuller phrase elsewhere).
    known=sorted(CITY_COORDS, key=len, reverse=True)
    for c in candidates:
        if c in CITY_COORDS:
            lat,lon=CITY_COORDS[c];return {'lat':lat,'lon':lon,'quality':'ville','label':c.title()}
        for k in known:
            if k and (k in c or c in k) and len(c)>=4:
                lat,lon=CITY_COORDS[k];return {'lat':lat,'lon':lon,'quality':'ville','label':k.title()}
    center=REGION_CENTERS.get(region)
    if center:
        # Deterministic offset: visually separates unresolved offices without pretending to know their exact address.
        h=int(hashlib.sha1(_norm(sie).encode('utf-8')).hexdigest()[:8],16)
        angle=(h%360)*math.pi/180; radius=.10 + ((h//360)%6)*.025
        lat=center[0]+math.sin(angle)*radius; lon=center[1]+math.cos(angle)*radius*1.35
        return {'lat':round(lat,5),'lon':round(lon,5),'quality':'region_approx','label':region}
    return {'lat':None,'lon':None,'quality':'unresolved','label':''}


def _family_geo_metadata(fids: List[str]) -> Dict[str, Dict[str, str]]:
    if not fids: return {}
    qs=','.join('?' for _ in fids)
    data=defaultdict(lambda:{'city':'','postcode':'','address':'','region':''})
    for r in rows(f"""SELECT family_id,service_city,service_postcode,service_address,learning_region,location_region
                       FROM source_records WHERE family_id IN ({qs}) AND is_current=1
                       ORDER BY source_priority DESC,last_seen_at DESC,id DESC""",tuple(fids)):
        d=data[r['family_id']]
        for src,dst in [('service_city','city'),('service_postcode','postcode'),('service_address','address')]:
            if not d[dst] and r.get(src): d[dst]=r[src]
        if not d['region']: d['region']=r.get('learning_region') or r.get('location_region') or ''
    for r in rows(f"""SELECT family_id,service_city,service_postcode,service_address,learning_region,region
                       FROM cases WHERE family_id IN ({qs}) AND validated=1 ORDER BY COALESCE(doc_date,'' ) DESC,id DESC""",tuple(fids)):
        d=data[r['family_id']]
        for src,dst in [('service_city','city'),('service_postcode','postcode'),('service_address','address')]:
            if not d[dst] and r.get(src): d[dst]=r[src]
        if not d['region']: d['region']=r.get('learning_region') or r.get('region') or ''
    return dict(data)


def territory_map(region: str = '', sie: str = '', city: str = '', *, family_ids=None) -> Dict[str, Any]:
    wl=family_worklist('')
    if family_ids is not None:
        wl=[f for f in wl if f['family_id'] in family_ids]
    requested_city=city or ''
    selected_key=normalize_sie(sie or '')
    selected_city=_norm(requested_city)
    # Reuse the exact BI locality dimension so map, filters and dossiers cannot disagree.
    try:
        from .bi_engine import _family_context
        bi_ctx=_family_context()
    except Exception:
        bi_ctx={}
    if sie and not region:
        for f in wl:
            if normalize_sie(f.get('sie') or '')==selected_key and f.get('region'):
                region=f.get('region');break
    region_fams=[]
    fams=[]
    available_cities=set()
    for f in wl:
        if region and (f.get('region') or '') != region: continue
        if not f.get('sie'): continue
        region_fams.append(f)
        canonical_city=(bi_ctx.get(f.get('family_id'),{}) or {}).get('city') or ''
        if canonical_city: available_cities.add(canonical_city)
        if selected_city and _norm(canonical_city)!=selected_city: continue
        fams.append(f)
    meta=_family_geo_metadata([f['family_id'] for f in region_fams])
    grouped=defaultdict(lambda:{'families':[],'finance_tracked':0.0,'finance_active':0.0,'finance_secured':0.0,'finance_adverse':0.0,'inspectors':set(),'cities':[],'postcodes':[],'addresses':[],'regions':[]})
    for f in fams:
        name=f.get('sie') or ''; key=normalize_sie(name)
        if not key: continue
        g=grouped[key]
        g['families'].append(f['family_id'])
        for k in ('finance_tracked','finance_active','finance_secured','finance_adverse'):
            g[k]+=float(f.get(k,0) or 0)
        if f.get('inspector'): g['inspectors'].add(f['inspector'])
        m=meta.get(f['family_id'],{})
        canonical_city=(bi_ctx.get(f.get('family_id'),{}) or {}).get('city') or ''
        if canonical_city: g['cities'].append(canonical_city)
        for src,dst in [('postcode','postcodes'),('address','addresses'),('region','regions')]:
            if m.get(src): g[dst].append(m[src])
        if not canonical_city and m.get('city') and not _is_broad_geo_label(m.get('city')): g['cities'].append(m.get('city'))
    points=[]
    for key,g in grouped.items():
        name=key
        point_city=next((x for x in g['cities'] if x and not _is_broad_geo_label(x)), '')
        postcode=next((x for x in g['postcodes'] if x), '')
        reg=next((x for x in g['regions'] if x), '') or region
        coord=_coords_for(name,point_city,postcode,reg)
        if coord['lat'] is None: continue
        resolved_label=coord.get('label') or ''
        city_label=point_city or (resolved_label if coord.get('quality') in {'ville','arrondissement'} else '')
        if not point_city and city_label: point_city=city_label
        city_match=bool(selected_city and (_norm(city_label)==selected_city or selected_city in _norm(city_label) or _norm(city_label) in selected_city))
        points.append({
            'sie':name,'key':key,'lat':coord['lat'],'lon':coord['lon'],'coordinate_quality':coord['quality'],'coordinate_label':coord['label'],
            'city':point_city,'city_label':city_label,'postcode':postcode,'address':next((x for x in g['addresses'] if x), ''),'region':reg,
            'families':len(set(g['families'])),'inspectors':sorted(g['inspectors']),
            'tracked':round(g['finance_tracked'],2),'active':round(g['finance_active'],2),'secured':round(g['finance_secured'],2),'adverse':round(g['finance_adverse'],2),
            'selected': bool(selected_key and key==selected_key),'selected_city':city_match,
        })
    points.sort(key=lambda x:(not x['selected'],not x.get('selected_city'),-x['families'],x['sie']))
    visible=points
    focus=None
    if selected_key and any(p['selected'] for p in points):
        focus=next(p for p in points if p['selected'])
        # Preserve local context around the selected SIE.
        near=[p for p in points if abs(p['lat']-focus['lat'])<=.70 and abs(p['lon']-focus['lon'])<=1.05]
        visible=near or [focus]
    elif selected_city:
        matches=[p for p in points if p.get('selected_city')]
        if matches:
            lat=sum(p['lat'] for p in matches)/len(matches);lon=sum(p['lon'] for p in matches)/len(matches)
            focus={'focus_kind':'city','label':requested_city,'city':requested_city,'lat':lat,'lon':lon,'families':sum(p['families'] for p in matches),'tracked':round(sum(p['tracked'] for p in matches),2),'region':region}
            near=[p for p in points if abs(p['lat']-lat)<=.70 and abs(p['lon']-lon)<=1.05]
            visible=near or matches
    if visible:
        lats=[p['lat'] for p in visible];lons=[p['lon'] for p in visible]
        bounds={'min_lat':min(lats),'max_lat':max(lats),'min_lon':min(lons),'max_lon':max(lons)}
    else: bounds={}
    return {
        'region':region,'selected_sie':sie,'selected_city':requested_city,'available_cities':sorted(available_cities),'points':visible,'all_points_count':len(points),'bounds':bounds,
        'focus':focus,
        'quality_note':"Les coordonnées servent à la visualisation. 'region_approx' signifie que le SIE n'a pas encore d'adresse/cité exploitable dans le corpus : le point est volontairement approximatif et ne vaut pas compétence territoriale.",
        'source_note':'Carte calculée localement à partir des SIE du corpus et des villes/adresses disponibles.',
    }


def _strip_tags(v: str) -> str:
    return re.sub(r'\s+',' ',html.unescape(re.sub(r'<[^>]+>',' ',v or ''))).strip()


DILA_API_BASE = 'https://api-lannuaire.service-public.gouv.fr/api/explore/v2.1/catalog/datasets'
DILA_COMPETENCE_DATASET = 'api-lannuaire-administration-locale-competence-geographique'
DILA_DIRECTORY_DATASET = 'api-lannuaire-administration'
GEO_COMMUNE_API = 'https://geo.api.gouv.fr/communes'
BAN_API = 'https://api-adresse.data.gouv.fr/search/'


def _api_url(dataset: str, *, select: str = '', where: str = '', limit: int = 20) -> str:
    params = {'limit': str(max(1, min(int(limit or 20), 100)))}
    if select: params['select'] = select
    if where: params['where'] = where
    return f"{DILA_API_BASE}/{dataset}/records?{urllib.parse.urlencode(params)}"


def _fetch_json(url: str, timeout: int = 7) -> Any:
    req=urllib.request.Request(url,headers={
        'User-Agent':'IPBox-Case-Intelligence/1.0 (+local application)',
        'Accept':'application/json','Accept-Language':'fr-FR,fr;q=0.9'
    })
    with urllib.request.urlopen(req,timeout=timeout) as resp:
        return json.loads(resp.read().decode(resp.headers.get_content_charset() or 'utf-8','replace'))


def _extract_service_ids(value: Any) -> List[str]:
    vals=[]
    if isinstance(value,list): vals=value
    elif isinstance(value,str):
        try:
            parsed=json.loads(value)
            vals=parsed if isinstance(parsed,list) else [parsed]
        except Exception:
            vals=re.findall(r'[0-9a-fA-F]{8}-[0-9a-fA-F-]{27,}',value)
    elif value: vals=[value]
    out=[]
    for x in vals:
        v=str(x or '').strip().strip('"\'')
        if v and v not in out: out.append(v)
    return out


def _resolve_communes(query: str) -> tuple[List[Dict[str, Any]], str, str]:
    """Resolve free text/postcode to communes. No guess is persisted as a fiscal attribution."""
    q=' '.join(str(query or '').strip().split())
    cp_match=re.search(r'(?<!\d)(\d{5})(?!\d)',q)
    if cp_match:
        cp=cp_match.group(1)
        url=f"{GEO_COMMUNE_API}?{urllib.parse.urlencode({'codePostal':cp,'fields':'nom,code,codesPostaux,centre','format':'json','geometry':'centre'})}"
        data=_fetch_json(url)
        out=[]
        if isinstance(data,list):
            for x in data[:10]:
                center=x.get('centre') or {}
                coords=center.get('coordinates') if isinstance(center,dict) else None
                out.append({'name':x.get('nom') or '','code_insee':x.get('code') or '','postcode':cp,
                            'lat':coords[1] if isinstance(coords,list) and len(coords)>1 else None,
                            'lon':coords[0] if isinstance(coords,list) and len(coords)>1 else None})
        # Prefer commune explicitly named in the text when a postcode is shared.
        nq=_norm(q)
        out.sort(key=lambda x:(0 if _norm(x.get('name')) and _norm(x.get('name')) in nq else 1,x.get('name') or ''))
        return out,url,'geo_api_gouv_fr'
    url=f"{BAN_API}?{urllib.parse.urlencode({'q':q,'limit':'5'})}"
    data=_fetch_json(url)
    out=[];seen=set()
    for f in (data.get('features') or []) if isinstance(data,dict) else []:
        props=f.get('properties') or {};code=props.get('citycode') or ''
        if not code or code in seen: continue
        seen.add(code);coords=(f.get('geometry') or {}).get('coordinates') or []
        out.append({'name':props.get('city') or props.get('municipality') or '','code_insee':code,
                    'postcode':props.get('postcode') or '',
                    'lat':coords[1] if len(coords)>1 else None,'lon':coords[0] if len(coords)>1 else None,
                    'address_label':props.get('label') or ''})
    return out,url,'ban_api'


def _competence_lookup(commune: Dict[str, Any]) -> tuple[List[str], str]:
    code=str(commune.get('code_insee') or '').strip();name=str(commune.get('name') or '').strip()
    # DILA documents code_type_service_local as the official service-type filter.
    filters=[]
    if code: filters.append(f'code_insee_commune = "{code}" and code_type_service_local = "sie"')
    if name: filters.append(f'nom_commune = "{name.replace(chr(34), "")}" and code_type_service_local = "sie"')
    last_url=''
    for where in filters:
        url=_api_url(DILA_COMPETENCE_DATASET,select='id_service_local,code_insee_commune,nom_commune,code_type_service_local',where=where,limit=20);last_url=url
        try: data=_fetch_json(url)
        except Exception: continue
        ids=[]
        for rec in (data.get('results') or []) if isinstance(data,dict) else []:
            # Defensive guard: never accept another service type if the upstream query semantics change.
            typ=_norm(rec.get('code_type_service_local') or '')
            if typ and 'SIE' not in typ.split(): continue
            ids.extend(_extract_service_ids(rec.get('id_service_local')))
        ids=list(dict.fromkeys(ids))
        if ids: return ids,url
    # Schema-safe fallback: inspect service codes for the commune rather than guessing another pivot.
    # This remains official DILA data and only retains codes that visibly contain SIE.
    base_where=(f'code_insee_commune = "{code}"' if code else f'nom_commune = "{name.replace(chr(34), "")}"')
    if base_where:
        url=_api_url(DILA_COMPETENCE_DATASET,select='id_service_local,code_insee_commune,nom_commune,code_type_service_local',where=base_where,limit=100);last_url=url
        try:data=_fetch_json(url)
        except Exception:data={}
        ids=[]
        for rec in (data.get('results') or []) if isinstance(data,dict) else []:
            typ=_norm(rec.get('code_type_service_local') or '')
            if 'SIE' not in typ: continue
            ids.extend(_extract_service_ids(rec.get('id_service_local')))
        ids=list(dict.fromkeys(ids))
        if ids:return ids,url
    return [],last_url


def _address_text(v: Any) -> str:
    if isinstance(v,str):
        value=v.strip()
        if value.startswith(('{','[')):
            try:return _address_text(json.loads(value))
            except ValueError:return ''
        return ' '.join(value.split())
    if isinstance(v,(float,int)):return str(v)
    if isinstance(v,list): return ' · '.join(x for x in (_address_text(i) for i in v) if x)
    if isinstance(v,dict):
        keys=('numero_voie','numero_type_voie','complement1','complement2','type_voie','nom_voie','code_postal','nom_commune','commune','adresse')
        vals=[]
        for k in keys:
            if v.get(k): vals.append(_address_text(v[k]))
        return ' '.join(dict.fromkeys(vals))
    return ''


def _coords_from_record(rec: Dict[str, Any]) -> tuple[Any,Any]:
    for k in ('geolocalisation','geoloc','coordonnees','coordinates'):
        v=rec.get(k)
        if isinstance(v,dict):
            lat=v.get('lat') or v.get('latitude');lon=v.get('lon') or v.get('lng') or v.get('longitude')
            if lat is not None and lon is not None: return lat,lon
            c=v.get('coordinates')
            if isinstance(c,list) and len(c)>1:return c[1],c[0]
        if isinstance(v,list) and len(v)>1:return v[1],v[0]
    lat=rec.get('latitude');lon=rec.get('longitude')
    return lat,lon


def _service_record_name(rec: Dict[str, Any]) -> str:
    for k in ('nom','nom_service','nom_service_local','libelle','libelle_service','name'):
        if rec.get(k): return str(rec[k]).strip()
    # The public dataset sometimes exposes a pivot label rather than a dedicated name.
    for k,v in rec.items():
        if 'nom' in str(k).lower() and isinstance(v,str) and 'imp' in _norm(v): return v.strip()
    return ''


def _service_details(service_id: str) -> tuple[Dict[str, Any],str]:
    # `id` is the documented identifier in the complementary Annuaire dataset. A fallback
    # query is kept because Opendatasoft schema labels can evolve without changing the UUID.
    attempts=[f'id = "{service_id}"',f'id_service = "{service_id}"',f'identifiant = "{service_id}"']
    last=''
    for where in attempts:
        url=_api_url(DILA_DIRECTORY_DATASET,where=where,limit=5);last=url
        try:data=_fetch_json(url)
        except Exception:continue
        recs=(data.get('results') or []) if isinstance(data,dict) else []
        if recs:
            rec=recs[0];name=_service_record_name(rec)
            addr=_address_text(rec.get('adresse') or rec.get('adresse_courte') or rec.get('adresse_geographique') or '')
            lat,lon=_coords_from_record(rec)
            # Prefer the official public web link if the dataset supplies it.
            public_url=''
            for k in ('url','url_service_public','site_internet','lien'):
                v=rec.get(k)
                if isinstance(v,str) and v.startswith('http'): public_url=v;break
            return {'service_id':service_id,'name':name,'address':addr,'lat':lat,'lon':lon,'public_url':public_url,'raw_type':rec.get('pivot') or rec.get('code_type_service_local') or ''},url
    return {'service_id':service_id,'name':'','address':'','lat':None,'lon':None,'public_url':'','raw_type':''},last


def _parse_service_public(html_text: str) -> List[Dict[str, Any]]:
    """Last-resort proximity parser. Never used to claim geographic competence."""
    anchors=[]
    for m in re.finditer(r'<a\b[^>]*href=["\'](?P<href>[^"\']+)["\'][^>]*>(?P<label>.*?)</a>',html_text,re.I|re.S):
        label=_strip_tags(m.group('label'))
        if not re.search(r'\bService\s+des\s+imp[oô]ts\s+des\s+entreprises\b|\bSIE\b',label,re.I): continue
        href=html.unescape(m.group('href'))
        if href.startswith('/'): href='https://lannuaire.service-public.gouv.fr'+href
        before=html_text[max(0,m.start()-700):m.start()]
        dm=re.search(r'(\d+(?:[,.]\d+)?)\s*KM\b',_strip_tags(before),re.I)
        dist=float(dm.group(1).replace(',','.')) if dm else None
        clean=re.sub(r'^Service\s+des\s+imp[oô]ts\s+des\s+entreprises\s*\(SIE\)\s*-?\s*','',label,flags=re.I).strip(' -')
        anchors.append({'name':clean or label,'label':label,'distance_km':dist,'url':href,'competent':False,'match_type':'proximity'})
    seen=set();out=[]
    for x in anchors:
        k=_norm(x['name'])
        if not k or k in seen: continue
        seen.add(k);out.append(x)
    out.sort(key=lambda x:(x['distance_km'] is None,x['distance_km'] if x['distance_km'] is not None else 9999,x['name']))
    return out[:20]


def _proximity_fallback(q: str) -> tuple[List[Dict[str,Any]],str]:
    url=_official_query_url(q)
    req=urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0 IPBox-Case-Intelligence/1.0','Accept-Language':'fr-FR,fr;q=0.9'})
    with urllib.request.urlopen(req,timeout=7) as resp:
        txt=resp.read().decode(resp.headers.get_content_charset() or 'utf-8','replace')
    return _parse_service_public(txt),url


def service_public_lookup(address: str, max_age_hours: int = 168) -> Dict[str, Any]:
    """Resolve an address/postcode -> competent SIE through official public APIs.

    The canonical path is: address/postcode -> commune/INSEE -> DILA geographic competence
    (service type SIE) -> DILA service directory. Proximity search is a labelled fallback only.
    No lookup ever mutates a dossier automatically.
    """
    q=' '.join(str(address or '').strip().split())
    if len(q)<3: raise ValueError('Saisissez une adresse, une commune ou un code postal.')
    key=hashlib.sha256(_norm(q).encode('utf-8')).hexdigest()
    cached=row('SELECT payload_json,fetched_at FROM directory_lookup_cache WHERE query_key=?',(key,))
    if cached:
        try:
            age=(time.time()-time.mktime(time.strptime(cached['fetched_at'][:19],'%Y-%m-%d %H:%M:%S')))/3600
            if age<=max_age_hours:
                payload=json.loads(cached['payload_json'])
                # Do not keep transient network failures alive for a week.
                if payload.get('status') in {'ok','competence_found'}:
                    for candidate in payload.get('candidates',[]):
                        candidate['address']=_address_text(candidate.get('address'))
                    payload['cache']=True;return payload
        except Exception: pass

    payload={'query':q,'official_url':_official_query_url(q),'candidates':[],'communes':[],
             'method':'','status':'network_unavailable','cache':False,'proximity_only':False,'errors':[]}
    try:
        communes,resolve_url,resolve_method=_resolve_communes(q)
        payload['communes']=communes;payload['resolution_source']=resolve_method;payload['resolution_url']=resolve_url
        official=[];queries=[]
        for commune in communes[:5]:
            ids,cu=_competence_lookup(commune);queries.append(cu)
            for sid in ids:
                detail,du=_service_details(sid);queries.append(du)
                name=detail.get('name') or f'SIE compétent · {sid[:8]}…'
                cand={**detail,'name':name,'competent':True,'match_type':'competence_geographique',
                      'commune':commune.get('name') or '','code_insee':commune.get('code_insee') or '',
                      'postcode':commune.get('postcode') or '',
                      'url':detail.get('public_url') or payload['official_url'],
                      'distance_km':None,'source':'Service-Public.gouv.fr / DILA'}
                official.append(cand)
        dedup=[];seen=set()
        for x in official:
            k=x.get('service_id') or _norm(x.get('name'))
            if not k or k in seen:continue
            seen.add(k);dedup.append(x)
        if dedup:
            payload.update({'candidates':dedup,'method':'competence_api','status':'competence_found','competence_queries':[x for x in queries if x]})
            payload['method_note']=("Le service est recherché par compétence géographique officielle : adresse/code postal → commune/INSEE → "
                                    "API DILA, type de service SIE → fiche Annuaire. Le résultat n'écrase jamais automatiquement le SIE déjà rattaché au dossier.")
        else:
            # If the official competence endpoint is reachable but has no SIE result, provide nearby services as a labelled fallback.
            try:
                near,purl=_proximity_fallback(q)
                payload.update({'candidates':near,'method':'proximity_fallback','status':'ok' if near else 'official_page_available',
                                'official_url':purl,'proximity_only':True})
                payload['method_note']=("Aucun SIE n'a pu être qualifié via l'API de compétence pour cette saisie. Les résultats affichés sont seulement "
                                        "des SIE proches dans l'Annuaire Service-Public ; la proximité ne vaut pas compétence territoriale.")
            except Exception as exc:
                payload['errors'].append(str(exc)[:180])
                payload['method']='competence_api';payload['status']='no_result'
                payload['method_note']=("La recherche de compétence DILA n'a renvoyé aucun SIE exploitable. Le lien officiel reste disponible pour contrôle manuel.")
    except Exception as exc:
        payload['errors'].append(str(exc)[:180])
        try:
            near,purl=_proximity_fallback(q)
            payload.update({'candidates':near,'method':'proximity_fallback','status':'ok' if near else 'official_page_available',
                            'official_url':purl,'proximity_only':True})
            payload['method_note']=("Le service de compétence géographique est momentanément indisponible. Les résultats de proximité sont affichés à titre indicatif uniquement.")
        except Exception as exc2:
            payload['errors'].append(str(exc2)[:180]);payload['method']='offline';payload['status']='network_unavailable'
            payload['method_note']=("Connexion aux référentiels publics indisponible. La cartographie locale et le lien vers l'Annuaire officiel restent utilisables.")

    # Cache only useful official/proximity responses; transient offline states must be retried next time.
    if payload.get('status') in {'ok','competence_found'} and payload.get('candidates'):
        with db() as con:
            con.execute("INSERT OR REPLACE INTO directory_lookup_cache(query_key,query_text,payload_json,fetched_at) VALUES(?,?,?,CURRENT_TIMESTAMP)",
                        (key,q,json.dumps(payload,ensure_ascii=False)))
    return payload


def self_test() -> Dict[str, Any]:
    tests=[]
    def add(name,ok,detail=''):tests.append({'name':name,'ok':bool(ok),'detail':str(detail)})
    c=_coords_for('SIE Paris 9E','','75009','Île-de-France')
    add('Arrondissement parisien localisable',c['quality']=='arrondissement',c)
    c2=_coords_for('SIE Versailles','','','Île-de-France')
    add('SIE par ville localisable',c2['quality']=='ville',c2)
    c3=_coords_for('SIE Idf','','','Île-de-France')
    add('Inconnu affiché sans fausse précision',c3['quality']=='region_approx',c3)
    tm=territory_map('Île-de-France','')
    add('Carte territoriale alimentée',len(tm.get('points',[]))>=5,len(tm.get('points',[])))
    cities=[p.get('city') or p.get('city_label') for p in tm.get('points',[]) if (p.get('city') or p.get('city_label')) and (p.get('city') or p.get('city_label'))!='Île-de-France']
    if cities:
        z=territory_map('Île-de-France','',cities[0])
        add('Zoom ville synchronisé',bool(z.get('selected_city')) and bool(z.get('focus')) and z.get('focus',{}).get('focus_kind')=='city',z.get('selected_city'))
    u=_api_url(DILA_COMPETENCE_DATASET,select='id_service_local',where='code_insee_commune = "92072" and code_type_service_local = "sie"')
    add('Requête DILA SIE ciblée','code_type_service_local+%3D+%22sie%22' in u and '92072' in u,u)
    add('Identifiants DILA multi-services',len(_extract_service_ids('["abc","def"]'))==2,_extract_service_ids('["abc","def"]'))
    return {'ok':all(x['ok'] for x in tests),'passed':sum(1 for x in tests if x['ok']),'total':len(tests),'tests':tests}
