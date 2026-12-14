from __future__ import annotations

import json
import os
import threading
import urllib.request
from urllib.error import HTTPError

from .server import Handler, ThreadingHTTPServer
from .storage import row
from .access_control import login

class _SilentHandler(Handler):
    def log_message(self, fmt, *args):
        return


def self_test():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _SilentHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fam=row("SELECT id FROM case_families ORDER BY company_display LIMIT 1") or {}
    family_route=f"/api/families/{fam.get('id')}/workspace" if fam.get('id') else "/api/families/UNKNOWN/workspace"
    routes = [
        "/api/health",
        "/api/home",
        "/api/worklist",
        "/api/options",
        "/api/region-operations?region=Normandie",
        "/api/region-cockpit?region=Normandie",
        "/api/bi/regions?region=Normandie",
        "/api/data-quality",
        "/api/diagnostics",
        "/api/session",
        "/api/actors?type=inspector",
        "/api/actors/detail?type=inspector&value=Pierre%20REVERDY",
        family_route,
    ]
    tests=[]
    from unittest.mock import patch
    with patch.dict(os.environ,{'IPBOX_MANAGER_PIN':'temporary-test-manager-pin'}):
        manager_token=login('manager','temporary-test-manager-pin')
    try:
        for route in routes:
            ok=False; detail=""
            try:
                headers={"X-IPBox-User":"manager","X-IPBox-Session":manager_token} if route=="/api/data-quality" and manager_token else {}
                request=urllib.request.Request(f"http://127.0.0.1:{port}{route}",headers=headers)
                with urllib.request.urlopen(request, timeout=60) as response:
                    payload=json.loads(response.read().decode("utf-8"))
                    ok=response.status == 200 and not (isinstance(payload,dict) and payload.get("error"))
                    detail=f"HTTP {response.status}" + (f" · {payload.get('error')}: {payload.get('detail','')}" if isinstance(payload,dict) and payload.get('error') else "")
            except HTTPError as exc:
                try: body=exc.read().decode("utf-8",errors="replace")
                except Exception: body=""
                detail=f"HTTP {exc.code} · {body[:240]}"
            except Exception as exc:
                detail=f"{type(exc).__name__}: {exc}"
            tests.append({"name":route,"ok":ok,"detail":detail})

        # Security regression: declaring a privileged role MUST be rejected.
        req=urllib.request.Request(f"http://127.0.0.1:{port}/api/manager/queue",headers={"X-IPBox-User":"manager","X-IPBox-Role":"manager"})
        try:
            urllib.request.urlopen(req,timeout=30)
            tests.append({"name":"/api/manager/queue · rôle déclaré sans session refusé","ok":False,"detail":"Accès non authentifié accepté"})
        except HTTPError as exc:
            tests.append({"name":"/api/manager/queue · rôle déclaré sans session refusé","ok":exc.code==403,"detail":f"HTTP {exc.code}"})
        except Exception as exc:
            tests.append({"name":"/api/manager/queue · rôle déclaré sans session refusé","ok":False,"detail":str(exc)})

        req=urllib.request.Request(f"http://127.0.0.1:{port}/api/manager/queue",headers={"X-IPBox-User":"manager","X-IPBox-Session":manager_token})
        try:
            with urllib.request.urlopen(req,timeout=30) as response:
                payload=json.loads(response.read().decode('utf-8'))
                ok=response.status==200 and 'submitted' in payload
                tests.append({"name":"/api/manager/queue · authentifié par code","ok":ok,"detail":f"HTTP {response.status}"})
        except Exception as exc:
            tests.append({"name":"/api/manager/queue · authentifié par code","ok":False,"detail":str(exc)})

        req=urllib.request.Request(f"http://127.0.0.1:{port}/api/manager/queue",headers={"X-IPBox-User":"consultant","X-IPBox-Role":"consultant"})
        try:
            urllib.request.urlopen(req,timeout=30)
            tests.append({"name":"/api/manager/queue · consultant bloqué","ok":False,"detail":"accès accepté à tort"})
        except HTTPError as exc:
            tests.append({"name":"/api/manager/queue · consultant bloqué","ok":exc.code==403,"detail":f"HTTP {exc.code}"})
        except Exception as exc:
            tests.append({"name":"/api/manager/queue · consultant bloqué","ok":False,"detail":f"{type(exc).__name__}: {exc}"})
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)
    return {
        "ok": all(t["ok"] for t in tests),
        "passed":sum(1 for t in tests if t["ok"]),
        "total":len(tests),
        "tests":tests,
    }
