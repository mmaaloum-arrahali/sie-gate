"""Authenticated consultant workspace. Only explicitly scoped API routes are admitted."""
import hashlib
import hmac
import re
import secrets
import time
from threading import RLock
from urllib.parse import unquote

from .storage import db, row, rows
from .portfolio_scope import active_family_ids

_sessions = {}
_lock = RLock()


def set_password(uid, password):
    if not isinstance(password, str) or not 12 <= len(password) <= 256:
        raise ValueError("Choisissez un mot de passe de 12 à 256 caractères.")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1)
    with db() as con:
        if not con.execute("SELECT 1 FROM workspace_users WHERE id=? AND role='consultant' AND active=1", (uid,)).fetchone():
            raise ValueError("Profil consultant actif introuvable.")
        con.execute("CREATE TABLE IF NOT EXISTS consultant_credentials(uid TEXT PRIMARY KEY, salt BLOB NOT NULL, digest BLOB NOT NULL)")
        con.execute("INSERT OR REPLACE INTO consultant_credentials VALUES(?,?,?)", (uid, salt, digest))


def enabled():
    return bool(row("SELECT 1 FROM sqlite_master WHERE type='table' AND name='consultant_credentials'"))


def login(uid, password):
    if not isinstance(password, str) or len(password) > 256:
        return None
    credential = row("SELECT c.* FROM consultant_credentials c JOIN workspace_users u ON u.id=c.uid WHERE u.active=1 AND u.role='consultant' AND uid=?", (uid,))
    digest = hashlib.scrypt(password.encode(), salt=credential['salt'] if credential else bytes(16), n=16384, r=8, p=1)
    if not credential or not hmac.compare_digest(credential['digest'], digest):
        return None
    return _session(uid, digest)


def selectable_profiles():
    return rows("SELECT id,display_name FROM workspace_users WHERE active=1 AND role='consultant' AND id<>'consultant' ORDER BY display_name COLLATE NOCASE")


def select_profile(uid):
    if not any(profile['id'] == uid for profile in selectable_profiles()):
        return None
    if row("SELECT 1 FROM consultant_credentials WHERE uid=?", (uid,)):
        return None
    return _session(uid, None)


def _session(uid, digest):
    token = secrets.token_urlsafe(36)
    with _lock:
        now = time.monotonic()
        for key in [key for key, value in _sessions.items() if value[2] <= now]:
            del _sessions[key]
        _sessions[token] = uid, digest, now + 28800
    return token


def identity(token):
    with _lock:
        record = _sessions.get(token)
    if record and record[2] > time.monotonic():
        if record[1] is None:
            return row("""SELECT id,display_name FROM workspace_users WHERE id=? AND active=1
                AND role='consultant' AND id<>'consultant'
                AND NOT EXISTS(SELECT 1 FROM consultant_credentials WHERE uid=workspace_users.id)""", (record[0],))
        user = row("SELECT u.id,u.display_name,c.digest FROM workspace_users u JOIN consultant_credentials c ON u.id=c.uid WHERE u.id=? AND u.active=1 AND u.role='consultant'", (record[0],))
        if user and hmac.compare_digest(user.pop('digest'), record[1]):
            return user


def logout(token):
    with _lock:
        _sessions.pop(token, None)


def portfolio(uid, comparable):
    active = active_family_ids()
    records = rows("""SELECT f.id,f.company_display,
        EXISTS(SELECT 1 FROM consultant_assignments a WHERE a.family_id=f.id
        AND a.scope_type='family' AND a.consultant_id=?) AS owned
        FROM case_families f ORDER BY f.company_display""", (uid,))
    return [item for item in records if item['id'] in active and bool(item['owned']) != comparable]


def allows(uid, path, write):
    match = re.fullmatch(r'/api/families/([^/]+)/editor(?:/(notes|years)(?:/([0-9]+))?)?', path)
    if not match or bool(match[2]) != write:
        return False
    fid = unquote(match[1])
    if fid not in active_family_ids():
        return False
    return not write or bool(row("SELECT 1 FROM consultant_assignments WHERE scope_type='family' AND family_id=? AND consultant_id=?", (fid, uid)))

# Routes are classified by what they expose, independently of the requesting screen.
# Keep new endpoints closed until their scope and side effects have been reviewed.
SHARED_READS = frozenset("""
/api/search /api/procedures/diagnostic /api/options /api/reference/jurisdictions /api/reference/entity /api/reference/cities
/api/activities/catalogue /api/workflows /api/docs /api/dossiers/check-existing
/api/mission-comparables /api/mission-discovery-options /api/local-context /api/local-context/options
/api/bi/regions /api/sie-map /api/sie-directory/lookup /api/actors /api/actors/detail
/api/sie-gate/overview /api/sie-gate/steps /api/sie-gate/participants /api/sie-gate/source-brief
/api/sie-gate/learning-matrix /api/knowledge/rpc-funnel /api/knowledge/questions
/api/knowledge/intelligence /api/knowledge /api/learning/insights /api/themes /api/themes/detail
/api/regions /api/regions/detail /api/region-cockpit /api/jurisprudence /api/jurisprudence/insights
/api/playbook /api/finance/detail /api/procedures/annual /api/alerts /api/quality/scope
/api/documents/search /api/export/bi.csv /api/success-insights /api/friendly-sies
""".split())
SHARED_DETAIL = re.compile(r'/api/(?:families/[^/]+(?:/workspace|/activity|/assignments)?|cases/[^/]+|documents/\d+/(?:passages|file|analysis|status)|source-records/\d+|jurisprudence/[^/]+|knowledge/\d+)')
FAMILY_WRITES = re.compile(r'/api/families/([^/]+)/(?:update|activity|events|motifs|finance/20[0-9]{2}|rounds/[^/]+/documents)')
BODY_FAMILY_WRITES = {'/api/workspace/calendar','/api/workspace/procedure-review','/api/workspace/intakes',
                      '/api/sie-gate/steps','/api/sie-gate/participants','/api/sie-gate/decisions'}


def owned_families(uid):
    return {r['family_id'] for r in rows("SELECT family_id FROM consultant_assignments WHERE scope_type='family' AND consultant_id=?", (uid,))}


def owns(uid, fid):
    return bool(row("SELECT 1 FROM consultant_assignments WHERE scope_type='family' AND consultant_id=? AND family_id=?", (uid, fid)))


# Child resources inherit responsibility from their persisted family, never from
# a family identifier supplied alongside the change.
CHILD_WRITES = (
    (re.compile(r'/api/events/(\d+)/(?:update|documents)'), 'SELECT family_id FROM case_events WHERE id=?'),
    (re.compile(r'/api/cases/([^/]+)/(?:update|motifs|validate)'), 'SELECT family_id FROM cases WHERE id=?'),
    (re.compile(r'/api/documents/(\d+)/(?:retry-analysis|validate-info|assign)'), 'SELECT c.family_id FROM documents d JOIN cases c ON c.id=d.case_id WHERE d.id=?'),
    (re.compile(r'/api/motifs/(\d+)/update'), 'SELECT c.family_id FROM motif_observations m JOIN cases c ON c.id=m.case_id WHERE m.id=?'),
    (re.compile(r'/api/source-records/(\d+)/(?:comment-correction|geo)'), 'SELECT family_id FROM source_records WHERE id=?'),
    (re.compile(r'/api/sie-gate/participants/(\d+)/delete'), 'SELECT family_id FROM sg_process_participants WHERE id=?'),
    (re.compile(r'/api/sie-gate/steps/(\d+)/delete'), 'SELECT family_id FROM sg_steps WHERE id=?'),
)


def may_edit_child(uid, path):
    for pattern, query in CHILD_WRITES:
        match = pattern.fullmatch(path)
        if match:
            resource = row(query, (unquote(match[1]),))
            return bool(resource and owns(uid, resource['family_id']))
    return False
