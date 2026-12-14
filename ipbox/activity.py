"""Versioned official NAF taxonomy, with explicit consultant confirmation."""
from functools import lru_cache
import json
import re
import urllib.parse
import urllib.request
from .storage import ROOT, db, rows, row, log


@lru_cache(maxsize=2)
def catalogue(version='NAFRev2'):
    if version not in {'NAFRev2', 'NAF2025'}:
        raise ValueError('Choisissez NAF rév. 2 ou NAF 2025.')
    return json.loads((ROOT/'seed'/f'naf_{version}.json').read_text(encoding='utf-8'))


def classify(code, version):
    code = re.sub(r'[^0-9A-Z]', '', str(code).upper())
    if not re.fullmatch(r'\d{4}[A-Z]', code):
        raise ValueError('Code NAF attendu : 62.01Z, par exemple.')
    code = code[:2]+'.'+code[2:]
    cat = catalogue(version)
    item = next((x for x in cat['activities'] if x['code'] == code), None)
    if item is None:
        raise ValueError('Code absent de cette nomenclature. Vérifiez sa version.')
    division = next(x for x in cat['divisions'] if x['code'] == item['division'])
    return {**item, 'version': version, 'sector': division['label']}


def activity_map():
    result = {}
    for item in rows("SELECT id,naf_code,naf_version FROM case_families WHERE naf_code<>''"):
        try:
            result[item['id']] = classify(item['naf_code'], item['naf_version'])
        except ValueError:
            continue
    return result


def matches_activity(item,sector='',activity='',naf_version=''):
    item=item or {}
    if naf_version and item.get('version')!=naf_version:return False
    if sector and sector not in (str(item.get('division') or ''),str(item.get('version',''))+':'+str(item.get('division',''))):return False
    if activity and activity not in (str(item.get('code') or ''),str(item.get('version',''))+':'+str(item.get('code',''))):return False
    return True


def save_activity(fid, payload, actor):
    if not row('SELECT id FROM case_families WHERE id=?', (fid,)):
        raise ValueError('Dossier introuvable.')
    code = str(payload.get('code') or '').strip()
    version = str(payload.get('version') or 'NAFRev2')
    item = classify(code, version) if code else None
    with db() as con:
        previous = dict(con.execute('SELECT naf_code,naf_version FROM case_families WHERE id=?', (fid,)).fetchone())
        con.execute('UPDATE case_families SET naf_code=?,naf_version=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',
                    (item['code'] if item else '', version, fid))
    log('activity_corrected', 'family', fid, {'previous': previous, 'activity': item, 'actor': actor.get('id', 'consultant')})
    return item or {'code': '', 'version': version}


def lookup_siren(siren):
    siren = str(siren).strip()
    if not re.fullmatch(r'\d{9}', siren):
        raise ValueError('Renseignez le SIREN exact à neuf chiffres ; aucune recherche par nom ne sera effectuée.')
    url = 'https://recherche-entreprises.api.gouv.fr/search?'+urllib.parse.urlencode({'q': siren, 'per_page': 1})
    request = urllib.request.Request(url, headers={'User-Agent': 'SIEGate/1.0', 'Accept': 'application/json'})
    try:
        with urllib.request.urlopen(request, timeout=12) as response:
            data = json.loads(response.read(2_000_000))
    except Exception as exc:
        raise ValueError('La recherche d’activité est indisponible. Réessayez ou renseignez le code manuellement.') from exc
    result = next((x for x in data.get('results', []) if x.get('siren') == siren), None)
    if not result or not result.get('activite_principale'):
        raise ValueError('Aucun code d’activité public trouvé pour ce SIREN exact.')
    code = result['activite_principale']
    candidates = []
    for version in ('NAFRev2', 'NAF2025'):
        try:
            candidates.append(classify(code, version))
        except ValueError:
            pass
    return {'siren': siren, 'company': result.get('nom_complet', ''), 'code': code, 'candidates': candidates,
            'requires_confirmation': True, 'source_url': url}
