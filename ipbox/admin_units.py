from __future__ import annotations

"""Canonical administration-unit helpers.

One display/filter key must be used everywhere for SIE/service labels.  Raw source values stay
untouched in SQLite; this module only normalises the analytical/presentation layer.
"""

import re
import unicodedata
from typing import Any


def _norm(v: Any) -> str:
    return re.sub(r'\s+', ' ', str(v or '').strip())


def _ascii_key(v: Any) -> str:
    s = unicodedata.normalize('NFKD', str(v or ''))
    s = ''.join(ch for ch in s if not unicodedata.combining(ch)).upper()
    s = s.replace('’', ' ').replace("'", ' ')
    s = re.sub(r'[^A-Z0-9]+', ' ', s)
    return re.sub(r'\s+', ' ', s).strip()


_DEPARTEMENTS = ("Ain|Aisne|Allier|Alpes de Haute Provence|Hautes Alpes|Alpes Maritimes|Ardeche|Ardennes|Ariege|Aube|Aude|Aveyron|"
    "Bouches du Rhone|Calvados|Cantal|Charente|Charente Maritime|Cher|Correze|Corse du Sud|Haute Corse|Cote d Or|Cotes d Armor|Creuse|Dordogne|"
    "Doubs|Drome|Eure|Eure et Loir|Finistere|Gard|Haute Garonne|Gers|Gironde|Herault|Ille et Vilaine|Indre|Indre et Loire|Isere|Jura|Landes|"
    "Loir et Cher|Loire|Haute Loire|Loire Atlantique|Loiret|Lot|Lot et Garonne|Lozere|Maine et Loire|Manche|Marne|Haute Marne|Mayenne|"
    "Meurthe et Moselle|Meuse|Morbihan|Moselle|Nievre|Nord|Oise|Orne|Pas de Calais|Puy de Dome|Pyrenees Atlantiques|Hautes Pyrenees|"
    "Pyrenees Orientales|Bas Rhin|Haut Rhin|Rhone|Haute Saone|Saone et Loire|Sarthe|Savoie|Haute Savoie|Paris|Seine Maritime|Seine et Marne|"
    "Yvelines|Deux Sevres|Somme|Tarn|Tarn et Garonne|Var|Vaucluse|Vendee|Vienne|Haute Vienne|Vosges|Yonne|Territoire de Belfort|Essonne|"
    "Hauts de Seine|Seine Saint Denis|Val de Marne|Val d Oise|Guadeloupe|Martinique|Guyane|La Reunion|Mayotte")
DEPARTEMENT_KEYS = {_ascii_key(x) for x in _DEPARTEMENTS.split("|")}
_DEPARTEMENT_COMPACT = {k.replace(" ", "") for k in DEPARTEMENT_KEYS}  # « COTE DOR » = « COTE D OR » une fois l'apostrophe perdue
_GENERIC_SERVICES = {"FINANCES PUBLIQUES", "DIRECTION GENERALE DES FINANCES PUBLIQUES", "DGFIP"}


def is_departement_label(name: Any) -> bool:
    """Vrai pour un libellé de niveau département (« SIE YVELINES », « DES HAUTES-PYRENEES ») : trop général pour désigner un SIE précis."""
    key = _ascii_key(name)
    for _ in range(3):  # « SIE DEPARTEMENT DE LA COTE DOR » : préfixes successifs
        key = re.sub(r"^(?:SIE|SERVICE DES IMPOTS DES ENTREPRISES|DEPARTEMENT|DEPARTEMENTAL)\s+", "", key)
        key = re.sub(r"^(?:DE LA|DU|DES|DE|D)\s+(?=[A-Z])", "", key)
    return key in DEPARTEMENT_KEYS or key.replace(" ", "") in _DEPARTEMENT_COMPACT


def is_regional_direction(name: Any) -> bool:
    u = _ascii_key(name)
    # PCE / PEX / PGE : pôles de contrôle et d'expertise ou de gestion, des services de contrôle et non des SIE.
    if re.search(r"\b(?:PCE|PEX|PGE)\b", u):
        return True
    return any(x in u for x in (
        'DIRCOFI', 'DRFIP', 'DRFPIP', 'DDFIP', 'DDFI', 'DSCF', 'DCF ', 'DICOFI', 'DGFIP', 'DVNI', 'DNVSF', 'DNEF',
        'DIRECTION', 'DIVISION', 'BRIGADE', 'POLE '
    ))


def normalize_sie(name: Any) -> str:
    """Return the unique user-facing key for an SIE/service.

    Examples: ``CAEN`` / ``SIE CAEN`` / ``sie  caen`` -> ``SIE Caen``.
    Regional directions are kept as directions and are not re-labelled as an SIE.
    """
    n = _norm(name)
    if not n:
        return ''
    unknown = _ascii_key(n)
    if any(tok in unknown for tok in ('NON INDIQUE', 'NON IDENTIFIE', 'NON RENSEIGNE', 'A QUALIFIER', 'INCONNU', 'UNKNOWN')):
        return ''
    if is_regional_direction(n):
        # Direction/brigade/DVNI/DIRCOFI/DRFIP/DDFIP are control/administrative authorities, never SIE.
        return ''
    key = _ascii_key(n)
    # The OCR and legacy trackers frequently concatenate a short SIE tag with
    # its full administrative expansion, sometimes twice.  Canonicalise both
    # forms to the same office, but never edit the original document value.
    for _ in range(4):
        newer = re.sub(
            r'^(?:(?:SIE)\s+|(?:SERVICE\s+(?:DES?\s+)?IMPOTS?\s+(?:DES?\s+)?ENTREPRISES)\s*|(?:SERVICE\s+(?:DES?\s+)?IMPOTS?\s+DES?\s+ENTREPRISES)\s*)',
            '', key,
        ).strip()
        if newer == key: break
        key = newer
    key = re.sub(r'^(?:DE|DU|DES|D)\s+(?=[A-Z])', '', key)
    # Libellé recopié deux fois (« DEPARTEMENT DE LA COTE DOR DEPARTEMENT DE LA COTE DOR ») : on garde une seule occurrence ;
    # un intitulé générique (« FINANCES PUBLIQUES ») ne désigne aucun service.
    words = key.split()
    if len(words) >= 2 and len(words) % 2 == 0 and words[:len(words) // 2] == words[len(words) // 2:]:
        key = ' '.join(words[:len(words) // 2])
    if key in _GENERIC_SERVICES:
        return ''
    # A regional placeholder is not a service local. Keep the raw source auditable,
    # but leave the analytical SIE dimension unqualified rather than fabricating one.
    if key in {'IDF','ILE DE FRANCE'}:
        return ''
    key = key.replace(' 1E 2E', ' 1E ET 2E').replace(' 1ER 2E', ' 1E ET 2E')
    key = re.sub(r'\bST\b', 'SAINT', key)
    key = re.sub(r'\s+', ' ', key).strip()
    if not key:
        return ''
    # Title casing is deliberate for the UI while the canonical comparison key remains stable.
    pretty = key.title().replace('D ', 'd')
    return 'SIE ' + pretty


def same_sie(a: Any, b: Any) -> bool:
    aa = normalize_sie(a)
    bb = normalize_sie(b)
    return bool(aa and bb and _ascii_key(aa) == _ascii_key(bb))


# Prefixes are anchored: a locality alone does not identify a court or a direction.
_ENTITY_PREFIXES = (
    ('tribunal', 'CAA', r'COUR ADMINISTRATIVE D APPEL|C A A|CAA'),
    ('tribunal', 'TA', r'TRIBUNAL ADMINISTRATIF|T A|TA'),
    ('direction','DRFIP', r'DIRECTION REGIONALE DES FINANCES PUBLIQUES|D R F I P|DRFIP'),
    ('direction','DDFIP', r'DIRECTION DEPARTEMENTALE DES FINANCES PUBLIQUES|D D F I P|DDFIP'),
    ('direction','DIRCOFI', r'DIRECTION SPECIALISEE (?:DE|DU) CONTROLE FISCAL|DIRCOFI|DICOFI'),
    ('pole','Pôle de contrôle et d’expertise',r'POLE DE CONTROLE ET D EXPERTISE|P C E|PCE'),
    ('pole','Pôle',r'POLE'), ('brigade','Brigade',r'BRIGADE'),
    ('sie','SIE',r'SERVICE DES IMPOTS DES ENTREPRISES|S I E|SIE'),
    ('service','Service',r'SERVICE'), ('service','Division',r'DIVISION'),
)
_ENTITY_PLACES = {'MARSEILLE REPUBLIQUE':'Marseille République','SAINT MALO':'Saint-Malo',
    'PROVENCE ALPES COTE D AZUR ET BOUCHES DU RHONE':'Provence-Alpes-Côte d’Azur et Bouches-du-Rhône',
    'ILE DE FRANCE':'Île-de-France','SUD OUEST':'Sud-Ouest','CENTRE OUEST':'Centre-Ouest',
    'SUD PYRENEES':'Sud-Pyrénées','CENTRE EST':'Centre-Est','SUD EST':'Sud-Est',
    'HERAULT':'Hérault','HAUTS DE SEINE':'Hauts-de-Seine','DE MERIGNAC':'de Mérignac',
    'GESTION FISCALE':'gestion fiscale','JURIDIQUE ET COMPTABLE':'juridique et comptable',
    'JURIDICTIONNEL ADMINISTRATIF':'juridictionnel administratif'}


# Regional and seat-department spellings recorded in the trackers.
_DRFIP_SEATS = {
    'NOUVELLE AQUITAINE': ('GIRONDE', 'Nouvelle-Aquitaine et Gironde'),
    'OCCITANIE': ('HAUTE GARONNE', 'Occitanie et Haute-Garonne'),
    'HAUTS DE FRANCE': ('NORD', 'Hauts-de-France et Nord'),
    'PAYS DE LA LOIRE': ('LOIRE ATLANTIQUE', 'Pays de la Loire et Loire-Atlantique'),
    'PROVENCE ALPES COTE D AZUR': ('BOUCHES DU RHONE', _ENTITY_PLACES['PROVENCE ALPES COTE D AZUR ET BOUCHES DU RHONE']),
}

def _regional_label(tail):
    territory, marker, unit = tail.partition(' DIVISION ')
    territory = territory.replace('NOUVELLE ACQUITAINE', 'NOUVELLE AQUITAINE').replace('PAYS LOIRE','PAYS DE LA LOIRE')
    label = _ENTITY_PLACES.get(territory, territory.title())
    for region, (department, full) in _DRFIP_SEATS.items():
        if territory in (region, region+' ET '+department, region+' '+department):
            label = full
            break
    if marker:
        division = ('des affaires juridiques' if unit in {'AFF JUR','AFFAIRES JURIDIQUES','DES AFFAIRES JURIDIQUES'}
                    else unit.lower())
        label += ' · Division '+division
    return label


def _simple_entity(kind, name):
    """Resolve spelling and explicit type; retain territorial and numbered qualifiers."""
    raw=_norm(name)
    key=_ascii_key(raw)
    for actual,prefix,pattern in _ENTITY_PREFIXES:
        match=re.match(r'^(?:'+pattern+r')(?: |$)',key)
        if not match:
            continue
        tail=key[match.end():]
        if actual=='sie':
            normalized=normalize_sie('SIE '+tail) if tail else ''
            if not normalized or not tail:
                return {'kind':actual,'name':raw}
            tail=_ascii_key(normalized)[4:]
        elif actual in {'tribunal','direction'}:
            tail=re.sub(r'^(?:DE LA |DE L |DE |DU |DES |D )','',tail)
            tail=re.sub(r' ET (?:DU DEPARTEMENT )?(?:DE LA |DE L |DES |DU |DE |D )',' ET ',tail)
        elif prefix=='Pôle':
            tail=re.sub(r'^DE (?=GESTION FISCALE$)','',tail)
        places=_ENTITY_PLACES
        if actual=='tribunal':
            from .reference_directory import TA_CITIES, CAA_CITIES
            places={_ascii_key(city):city for city in (CAA_CITIES if prefix=='CAA' else TA_CITIES)}
        label=places.get(tail,tail.capitalize() if actual in {'pole','service','brigade'} else tail.title())
        if prefix=='DRFIP':
            label=_regional_label(tail)
        return {'kind':actual,'name':' '.join(filter(None,[prefix,label]))}
    if kind=='sie' and raw:
        value=normalize_sie(raw)
        if value:return _simple_entity('sie',value) if value!='SIE' else {'kind':kind,'name':raw}
    return {'kind':kind,'name':raw}


def administration_parts(kind, name):
    """Resolve an explicit authority and its named subunits, preserving unknown labels."""
    raw = _norm(name)
    key = _ascii_key(raw)
    key = re.sub(r'^DIRECTION GENERALE DES FINANCES PUBLIQUES (?=DIRECTION |DDFIP |DRFIP )', '', key)
    for region,(department,_) in _DRFIP_SEATS.items():
        long_header = 'DIRECTION GENERALE DES FINANCES PUBLIQUES DE '+region+' ET DU DEPARTEMENT '
        if key.startswith(long_header) and re.match(r'(?:DE LA |DU |DES |DE )'+department+r'\b',key[len(long_header):]):
            key = 'DRFIP '+key.removeprefix('DIRECTION GENERALE DES FINANCES PUBLIQUES DE ')
            break
    key = re.sub(r'^CENTRE DES FINANCES PUBLIQUES (?=POLE )', '', key)
    key = re.sub(r'^DIRECTION RIGLONALE DES FINANCES PUBUQUES', 'DRFIP', key)
    key = re.sub(r'^DRFPIP\b', 'DRFIP', key)
    key = re.sub(r'^DIRECTION DEPARTEMENTALE DES FINANCES PUBLIQUE\b', 'DDFIP', key)
    # Some correspondence prints the division before its direction.
    reverse = re.fullmatch(r'(DIVISION .+?) ((?:DDFIP|DRFIP) .+)', key)
    if reverse:
        key = reverse[2]+' '+reverse[1]
    key = re.sub(r'^(?:DIRECTION SPECIALISEE (?:DE|DU) CONTROLE FISCAL|DIR SPEC DE CONTROLE FISCAL|DSCF|DICOFI) ', 'DIRCOFI ', key)
    key = re.sub(r'^DIRECTION DES VERIFICATIONS NATIONALES ET INTERNATIONALES\b', 'DVNI', key)
    key = key.replace('VEIRIFICATION', 'VERIFICATION').replace(' RIGADE ', ' BRIGADE ')
    parent, units = key, []
    direction = re.match(r'^(?:D R F I P|DRFIP|DDFIP|DIRCOFI|DVNI|DIRECTION (?:REGIONALE|DEPARTEMENTALE) DES FINANCES PUBLIQUES)\b', key)
    if direction:
        pieces = re.split(r' (?=(?:DIVISION|POLE|SERVICE|CONTENTIEUX) |[0-9]+ ?(?:EME|E|ERE|ER)? ?(?:BDV|BRIGADE)\b)', key)
        parent = pieces[0]
        for part in pieces[1:]:
            if re.fullmatch(r'DIVISION (?:DES )?(?:AFF JUR|[A0]FFAIRES JURIDIQUES)', part):
                unit = 'Division des affaires juridiques'
            else:
                brigade = re.fullmatch(r'(\d+) ?(?:EME|E|ERE|ER)? ?(?:BDV|BRIGADE)(?: DE VERIFICATION)?(.*)', part)
                unit = (brigade[1]+'e brigade de vérification'+brigade[2].lower() if brigade
                        else _simple_entity('service', part.capitalize())['name'])
            if unit not in units:
                units.append(unit)
        if parent.startswith('DIRCOFI '):
            parent = parent.replace('SUD PYRENEE','SUD PYRENEES') if parent.endswith('SUD PYRENEE') else parent
        if parent == 'DVNI':
            entity = {'kind':'direction','name':'DVNI'}
        else:
            entity = _simple_entity('direction', parent)
    elif key.startswith('DIVISION ') and re.fullmatch(r'DIVISION (?:DES )?(?:AFF JUR|[A0]FFAIRES JURIDIQUES)',key):
        entity = {'kind':'service','name':'Division des affaires juridiques'}
    else:
        entity = _simple_entity(kind, key if key != _ascii_key(raw) else raw)
    return {**entity, 'units':units}


def form_entity(kind, name):
    parts = administration_parts(kind, name)
    return {'kind':parts['kind'], 'name':' · '.join([parts['name'], *parts['units']])}


def form_label(kind, name):
    entity=form_entity(kind,name)
    if entity['kind']!=kind and not (kind=='service' and entity['kind'] in {'pole','brigade'}):
        raise ValueError('Ce libellé correspond au type '+entity['kind']+'. Vérifiez le champ choisi.')
    return entity['name']


def inspector_affiliation(name, kind, service):
    """An explicit dossier declaration. An empty pair clears the affiliation."""
    kind, service = _norm(kind), _norm(service)
    if not kind and not service:
        return None
    name = _norm(name)
    if not name or kind not in {'sie', 'direction', 'service','pole','brigade'} or not service or len(service)>250:
        raise ValueError("Renseignez l’inspecteur, le type de rattachement et le nom du service.")
    entity=form_entity(kind,service)
    form_label(kind,service)
    return {'name': name, 'kind': entity['kind'], 'service': entity['name']}
