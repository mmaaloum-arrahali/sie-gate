"""Explicit consultant responsibility, separate from administrative interlocutors."""
import json
from .storage import db, rows, row
from .journey_engine import build_family_journeys
from .portfolio_scope import active_family_ids


def process_key(process):
    ids = set()
    for event in process.get('events', []):
        if event.get('synthetic_anchor'):
            continue
        for value in [event.get('id'), *(event.get('raw_event_ids') or [])]:
            try:
                value = int(value)
                if value > 0:
                    ids.add(value)
            except (TypeError, ValueError):
                pass
    return json.dumps([process['type'], min(ids) if ids else process['id']], separators=(',', ':'), ensure_ascii=False)


def assignments_for(family_id):
    return rows('SELECT * FROM consultant_assignments WHERE family_id=? ORDER BY scope_type,scope_key', (family_id,))


def effective_assignment(assignments, process='', event_id=None):
    scopes = [('event', str(event_id))] if event_id is not None else []
    if process:
        scopes.append(('process', process))
    scopes.append(('family', ''))
    for kind, key in scopes:
        found = next((a for a in assignments if a['scope_type'] == kind and a['scope_key'] == key), None)
        if found:
            return {**found, 'inherited': (kind, key) != scopes[0]}
    return {'consultant_name': '', 'scope_type': '', 'inherited': False}


def save_assignment(family_id, payload, actor):
    if family_id not in active_family_ids():
        raise ValueError('Dossier absent du portefeuille IP BOX.')
    kind = str(payload.get('scope_type') or '')
    key = str(payload.get('scope_key') or '')
    name = str(payload.get('consultant_name') or '').strip()
    uid = str(payload.get('consultant_id') or '').strip()
    note = str(payload.get('note') or '').strip()
    if kind not in {'family', 'process', 'event'} or len(name) > 150 or len(note) > 3000 or len(key) > 1500:
        raise ValueError('Affectation invalide.')
    if kind == 'family' and key:
        raise ValueError('Le responsable du dossier ne dépend pas d’un autre identifiant.')
    if kind == 'event':
        if not key.isdigit() or not row('SELECT id FROM case_events WHERE id=? AND family_id=?', (int(key), family_id)):
            raise ValueError('Ce jalon n’appartient pas à ce dossier.')
        key = str(int(key))
    if kind == 'process':
        try:
            key = json.dumps(json.loads(key), separators=(',', ':'), ensure_ascii=False)
        except (ValueError, TypeError):
            raise ValueError('Parcours invalide.') from None
        valid = {process_key(p) for p in build_family_journeys(family_id).get('processes', [])}
        if key not in valid and not (not name and row('SELECT id FROM consultant_assignments WHERE family_id=? AND scope_type=? AND scope_key=?',(family_id,kind,key))):
            raise ValueError('Ce parcours n’appartient pas à ce dossier.')
    if uid:
        user = row('SELECT display_name FROM workspace_users WHERE id=? AND active=1', (uid,))
        if not user or user['display_name'] != name:
            raise ValueError('Le consultant sélectionné ne correspond pas au nom indiqué.')
    who = str(actor.get('id') or 'consultant')
    with db() as con:
        previous = con.execute('SELECT * FROM consultant_assignments WHERE family_id=? AND scope_type=? AND scope_key=?', (family_id, kind, key)).fetchone()
        if not name:
            con.execute('DELETE FROM consultant_assignments WHERE family_id=? AND scope_type=? AND scope_key=?', (family_id, kind, key))
        else:
            con.execute('''INSERT INTO consultant_assignments(family_id,scope_type,scope_key,consultant_name,consultant_id,note,updated_by)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(family_id,scope_type,scope_key) DO UPDATE SET consultant_name=excluded.consultant_name,
                consultant_id=excluded.consultant_id,note=excluded.note,updated_by=excluded.updated_by,updated_at=CURRENT_TIMESTAMP''',
                (family_id, kind, key, name, uid, note, who))
        con.execute("INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('consultant_assignment','family',?,?)",
                    (family_id, json.dumps({'actor': who, 'scope_type': kind, 'scope_key': key, 'previous': dict(previous) if previous else None,
                                           'consultant_name': name, 'note': note}, ensure_ascii=False)))
    return assignments_for(family_id)


def move_assignments(con, source, target):
    """Merge never arbitrates conflicting human responsibilities."""
    if not con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='consultant_assignments'").fetchone():
        return 0
    values = con.execute('SELECT * FROM consultant_assignments WHERE family_id=?', (source,)).fetchall()
    for value in values:
        existing = con.execute('SELECT * FROM consultant_assignments WHERE family_id=? AND scope_type=? AND scope_key=?',
                               (target, value['scope_type'], value['scope_key'])).fetchone()
        if existing:
            if existing['consultant_name'].casefold() != value['consultant_name'].casefold():
                raise ValueError('Les dossiers portent des consultants différents pour le même périmètre. Corrigez les affectations avant de fusionner.')
            note = '\n'.join(dict.fromkeys(v for v in (existing['note'], value['note']) if v))
            con.execute('UPDATE consultant_assignments SET note=? WHERE id=?', (note, existing['id']))
            con.execute('DELETE FROM consultant_assignments WHERE id=?', (value['id'],))
        else:
            con.execute('UPDATE consultant_assignments SET family_id=? WHERE id=?', (target, value['id']))
    return len(values)


def rekey_event_assignments(con, family_id, old_id, kept_id):
    if not con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='consultant_assignments'").fetchone():
        return
    for value in con.execute('SELECT * FROM consultant_assignments WHERE family_id=?', (family_id,)).fetchall():
        key = value['scope_key']
        if value['scope_type'] == 'event' and key == str(old_id):
            new_key = str(kept_id)
        elif value['scope_type'] == 'process':
            try:
                parts = json.loads(key)
            except (ValueError, TypeError):
                continue
            if len(parts) != 2 or parts[1] != old_id:
                continue
            new_key = json.dumps([parts[0],kept_id],separators=(',',':'),ensure_ascii=False)
        else:
            continue
        existing = con.execute('SELECT * FROM consultant_assignments WHERE family_id=? AND scope_type=? AND scope_key=?', (family_id,value['scope_type'],new_key)).fetchone()
        if existing:
            if existing['consultant_name'].casefold() != value['consultant_name'].casefold():
                raise ValueError('Deux jalons à réunir portent des consultants différents. Corrigez leurs affectations avant la fusion.')
            note = '\n'.join(dict.fromkeys(v for v in (existing['note'],value['note']) if v))
            con.execute('UPDATE consultant_assignments SET note=? WHERE id=?',(note,existing['id']))
            con.execute('DELETE FROM consultant_assignments WHERE id=?',(value['id'],))
        else:
            con.execute('UPDATE consultant_assignments SET scope_key=? WHERE id=?',(new_key,value['id']))
