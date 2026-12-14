"""Local consultant profiles used for responsibility tracking."""
from __future__ import annotations

import json
import re
import unicodedata

from .storage import db


def create_consultant_profile(display_name, actor):
    if (actor or {}).get('role') not in {'manager', 'admin'}:
        raise PermissionError('Seuls les managers et administrateurs peuvent ajouter un profil consultant.')
    name = ' '.join(str(display_name or '').split())
    if len(name) < 2 or len(name) > 100:
        raise ValueError('Le nom doit contenir entre 2 et 100 caractères.')
    with db() as con:
        duplicate = con.execute(
            'SELECT id FROM workspace_users WHERE active=1 AND lower(display_name)=lower(?)',
            (name,),
        ).fetchone()
        if duplicate:
            raise ValueError('Un profil actif porte déjà ce nom.')
        slug = unicodedata.normalize('NFKD', name).encode('ascii', 'ignore').decode('ascii').lower()
        slug = re.sub(r'[^a-z0-9]+', '-', slug).strip('-') or 'profile'
        base = f'consultant-{slug}'
        profile_id = base
        suffix = 2
        while con.execute('SELECT 1 FROM workspace_users WHERE id=?', (profile_id,)).fetchone():
            profile_id = f'{base}-{suffix}'
            suffix += 1
        con.execute(
            'INSERT INTO workspace_users(id,display_name,role,active) VALUES(?,?,?,1)',
            (profile_id, name, 'consultant'),
        )
        con.execute(
            "INSERT INTO audit_log(event_type,entity_type,entity_id,payload_json) VALUES('consultant_profile_created','workspace_user',?,?)",
            (profile_id, json.dumps({'display_name': name, 'created_by': (actor or {}).get('id') or ''}, ensure_ascii=False)),
        )
    return {'id': profile_id, 'display_name': name, 'role': 'consultant'}
