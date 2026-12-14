"""Immutable identity of the Python code loaded by this local service."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path


APPLICATION = 'sie-gate'
PROTOCOL = 1
CAPABILITIES = ('local_context_filters_v1', 'learning_filters_v1')
ROOT = Path(__file__).resolve().parents[1]


class ExistingServiceError(RuntimeError):
    """A live instance cannot safely be reused by this application version."""


def source_fingerprint(root: Path) -> str:
    root = Path(root).resolve()
    sources = [root / 'main.py', *sorted((root / 'ipbox').rglob('*.py'))]
    digest = hashlib.sha256()
    for source in sources:
        relative = source.relative_to(root).as_posix().encode('utf-8')
        content = source.read_bytes()
        digest.update(len(relative).to_bytes(8, 'big'))
        digest.update(relative)
        digest.update(len(content).to_bytes(8, 'big'))
        digest.update(content)
    return digest.hexdigest()


# Capture once. Reading files on each health request would allow an old service
# to announce the new files on disk while it still executes its previous imports.
_BUILD = source_fingerprint(ROOT)
_WORKSPACE = hashlib.sha256(os.path.normcase(str(ROOT)).encode('utf-8')).hexdigest()
_PID = os.getpid()


def health_payload() -> dict:
    return {'ok': True, 'application': APPLICATION, 'protocol': PROTOCOL,
            'workspace': _WORKSPACE, 'build': _BUILD, 'pid': _PID,
            'capabilities': list(CAPABILITIES)}


def compatible(payload) -> bool:
    if not isinstance(payload, dict) or payload.get('ok') is not True:
        return False
    expected = health_payload()
    if any(payload.get(key) != expected[key]
           for key in ('application', 'protocol', 'workspace', 'build')):
        return False
    capabilities = payload.get('capabilities')
    return isinstance(capabilities, list) and all(item in capabilities for item in CAPABILITIES)
