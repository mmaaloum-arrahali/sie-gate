"""Local privilege protection. The browser-provided role is NEVER an authority.

The protected workflow stays disabled until the workstation owner configures a PIN.
PIN is not included in distributed archives. The verifier maintains short-lived
random server-side sessions; HTTP role headers do not grant access.
"""
from __future__ import annotations
import hmac, os, secrets, threading, time
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_LOCK = threading.RLock()
_TOKENS: dict[str, tuple[str,float]] = {}
_TTL = 8 * 60 * 60

def _pin() -> str:
    value = os.environ.get('IPBOX_MANAGER_PIN','').strip()
    if value: return value
    path = _ROOT / 'data' / 'security' / 'manager_pin.txt'
    if not path.is_file(): return ''
    return path.read_text(encoding='utf-8').strip()

def configured() -> bool:
    return len(_pin()) >= 8

def login(user: str, pin: str) -> str | None:
    if user not in ('manager','admin') or not configured(): return None
    if not hmac.compare_digest(_pin().encode(), str(pin or '').encode()): return None
    token = secrets.token_urlsafe(36)
    with _LOCK:
        now=time.monotonic()
        for t,(_,expiry) in list(_TOKENS.items()):
            if expiry < now: _TOKENS.pop(t,None)
        _TOKENS[token]=(user, now+_TTL)
    return token

def identify(user: str, bearer: str) -> bool:
    if not bearer or user not in ('manager','admin'): return False
    with _LOCK:
        record=_TOKENS.get(bearer)
        return bool(record and record[0]==user and record[1]>time.monotonic())
