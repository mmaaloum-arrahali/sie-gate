from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from ipbox.storage import init_db, DB_PATH
from ipbox.seed import seed_if_needed
from ipbox.learning import rebuild_signals
from ipbox.finance import seed_preanalysed_finance
from ipbox.data_quality import hydrate_structured_tracker_metadata
from ipbox.identity import reconcile_identity
from ipbox.priority_tracker import sync_seed_priority_tracker
from ipbox.comment_intelligence import refresh_comment_intelligence
from ipbox.corpus_integrity import normalize_corpus
from ipbox.server import serve, diagnostics
from ipbox.service_version import ExistingServiceError, compatible, health_payload

LOG = ROOT / "data" / "logs" / "startup.log"
LOG.parent.mkdir(parents=True, exist_ok=True)
STATE = ROOT / "data" / "runtime_state.json"


def free_port(start=8765, end=8795):
    for port in range(start, end + 1):
        with socket.socket() as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                pass
    raise RuntimeError("Aucun port local libre entre 8765 et 8795")


def health(url, timeout=.8):
    try:
        with urllib.request.urlopen(url + "/api/health", timeout=timeout) as response:
            return response.status == 200
    except Exception:
        return False


def open_browser(url):
    try:
        if os.name == "nt":
            try:
                os.startfile(url)
                return
            except Exception:
                subprocess.Popen(["cmd", "/c", "start", "", url], shell=False)
                return
        webbrowser.open(url, new=2)
    except Exception:
        try:
            webbrowser.open(url, new=2)
        except Exception:
            pass


def wait_and_open_browser(url):
    for _ in range(120):
        if health(url):
            open_browser(url)
            return
        time.sleep(.1)
    print(f"[ATTENTION] L'interface ne s'est pas ouverte automatiquement : {url}", flush=True)


def _instance_message(state, detail):
    return (f"{detail}\n"
            f"Service : {state.get('url', 'non renseigné')} | PID : {state.get('pid', 'inconnu')}\n"
            f"Ouvert depuis : {state.get('started_at', 'date inconnue')}\n"
            "Terminez les analyses en cours, fermez la console SIE Gate correspondante, "
            "puis relancez LANCER_IPBOX.bat et actualisez la fenêtre (Ctrl+F5).")


def _instance_endpoint(url):
    if not isinstance(url, str):
        return None
    try:
        parts = urllib.parse.urlsplit(url)
        if (parts.scheme != 'http' or parts.hostname not in {'127.0.0.1', 'localhost'}
                or parts.username or parts.password or parts.path not in {'', '/'}
                or parts.query or parts.fragment or not parts.port):
            return None
        return parts.hostname, parts.port
    except (TypeError, ValueError):
        return None


def existing_instance(clean_dead=True, refresh_idle=False):
    if not STATE.exists():
        return None
    try:
        state = json.loads(STATE.read_text(encoding="utf-8"))
        if not isinstance(state, dict):
            raise ValueError('État du service illisible.')
    except (OSError, ValueError) as exc:
        raise ExistingServiceError(
            "L'état du service ne peut pas être vérifié. "
            "Fermez les anciennes consoles SIE Gate avant de relancer LANCER_IPBOX.bat."
        ) from exc
    url = state.get('url', '')
    endpoint = _instance_endpoint(url)
    if not endpoint:
        raise ExistingServiceError(_instance_message(state, "L'adresse du service local est invalide."))
    try:
        request = urllib.request.Request(url.rstrip('/') + '/api/health', headers={'Cache-Control': 'no-cache'})
        with urllib.request.urlopen(request, timeout=.8) as response:
            if response.status != 200:
                raise ValueError(f'HTTP {response.status}')
            payload = json.load(response)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        if isinstance(exc, urllib.error.HTTPError):
            exc.close()
        # A listening process with a failed or unreadable health response may
        # still hold active requests. Never start another writer on another port.
        try:
            with socket.create_connection(endpoint, timeout=.4):
                listening = True
        except OSError:
            listening = False
        if listening:
            raise ExistingServiceError(_instance_message(
                state, "Le service ouvert ne peut pas être vérifié. Aucun second service n'a été lancé."
            )) from exc
        if clean_dead:
            try:
                STATE.unlink()
            except OSError:
                pass
        return None
    if not compatible(payload):
        expected = health_payload()
        if (refresh_idle and os.name == "nt" and isinstance(payload, dict)
                and all(payload.get(k) == expected[k] for k in ("application", "protocol", "workspace"))
                and payload.get("ok") is True and payload.get("build") != expected["build"]
                and all(payload.get(k) == state.get(k) for k in ("workspace", "build", "pid"))
                and type(payload.get("pid")) is int and payload["pid"] > 0):
            subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                            "-File", str(ROOT / "outils" / "refresh_idle_service.ps1"),
                            "-ServicePid", str(payload["pid"]), "-Port", str(endpoint[1]),
                            "-Workspace", expected["workspace"], "-Build", payload["build"]], check=True)
            return existing_instance(clean_dead=False)
        raise ExistingServiceError(_instance_message(
            state, "Le service ouvert utilise une ancienne version ou une autre copie de SIE Gate."
        ))
    return url


def prepare_runtime(force=False):
    init_db()
    info = seed_if_needed(force=force)
    info["data_quality_migration"] = hydrate_structured_tracker_metadata()
    info["identity_migration"] = reconcile_identity()
    info["priority_tracker_sync"] = sync_seed_priority_tracker()
    info["comment_intelligence"] = refresh_comment_intelligence()
    info["corpus_normalization"] = normalize_corpus()  # après la synchronisation du suivi (réabsorbe les doublons recréés) ; ne reconstruit aucun signal d'apprentissage
    changed_priority = any(info["priority_tracker_sync"].get(k,0) for k in ("inserted","updated","new_families"))
    if (
        info.get("seeded")
        or force
        or info["data_quality_migration"].get("updated_sources")
        or info["identity_migration"].get("merged_count")
    ):
        seed_preanalysed_finance()
    if info.get("seeded") or force or info["identity_migration"].get("merged_count") or changed_priority:
        rebuild_signals()
    return info


def print_result(result):
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--diagnostic", action="store_true")
    parser.add_argument("--refresh-idle", action="store_true")
    parser.add_argument("--launch-check", action="store_true")
    parser.add_argument("--runtime-check", action="store_true")
    parser.add_argument("--ocr-check", action="store_true")
    parser.add_argument("--reset-seed", action="store_true")
    args = parser.parse_args()

    try:
        if args.launch_check:
            old = existing_instance(clean_dead=False, refresh_idle=args.refresh_idle)
            print(f"Service compatible déjà ouvert : {old}" if old else "Aucun service actif à réutiliser.", flush=True)
            return 0

        if args.verify:
            from ipbox.application_check import self_test
            return print_result(self_test())

        if args.diagnostic:
            init_db()
            result = diagnostics()
            for t in result.get("tests", []):
                if not t["ok"] and t.get("blocking", True):
                    print(f"[BLOQUANT] {t['name']} : {t['detail']}", file=sys.stderr)
            for w in result.get("warnings", []):
                print(f"[AVERTISSEMENT] {w['name']} : {w['detail']}", file=sys.stderr)
            return print_result(result)

        if args.runtime_check:
            from ipbox.runtime_doctor import self_test
            return print_result(self_test())

        if args.ocr_check:
            from ipbox.ocr_runtime import engine_status
            return print_result(engine_status(deep=True))

        if not args.reset_seed:
            old = existing_instance()
            if old:
                print(f"Une instance est déjà active : {old}", flush=True)
                if not args.no_browser:
                    open_browser(old)
                return 0

        info = prepare_runtime(force=args.reset_seed)
        if args.reset_seed:
            print_result(info)
            return 0

        port = args.port or free_port()
        url = f"http://127.0.0.1:{port}"
        STATE.write_text(json.dumps({
            **health_payload(),
            "url": url,
            "port": port,
            "pid": os.getpid(),
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        }, ensure_ascii=False, indent=2), encoding="utf-8")

        print("=" * 72)
        print(" IPBox Case Intelligence")
        print(f" Base : {DB_PATH}")
        print(f" Dossiers : {info.get('families', 0)} | Lignes de suivi : {info.get('source_records', 0)}")
        print(f" Interface : {url}")
        print(" Fermer cette fenêtre arrête l'application.")
        print("=" * 72, flush=True)

        if not args.no_browser:
            threading.Thread(target=wait_and_open_browser, args=(url,), daemon=True).start()
        try:
            serve(port=port)
        finally:
            try:
                state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
                if state.get("pid") == os.getpid():
                    STATE.unlink()
            except Exception:
                pass
        return 0
    except KeyboardInterrupt:
        return 0
    except ExistingServiceError as exc:
        print(f"[BLOQUANT] {exc}", flush=True)
        return 3
    except Exception:
        LOG.write_text(traceback.format_exc(), encoding="utf-8")
        print("\n[ERREUR DE DEMARRAGE]\n" + traceback.format_exc())
        print(f"Journal : {LOG}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
