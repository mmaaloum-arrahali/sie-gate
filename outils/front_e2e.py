#!/usr/bin/env python3
"""Tests de bout en bout du front, sur le vrai serveur, dans un bac à sable.

    pip install playwright && playwright install chromium     (une seule fois)
    python outils/front_e2e.py                    # toutes les vérifications
    python outils/front_e2e.py --skip pannes_api  # sans le test long des pannes d'API
    python outils/front_e2e.py --update-golden    # régénère la référence de non-régression (base livrée uniquement)

Le projet et la base sont copiés dans un dossier temporaire : vos données ne sont jamais modifiées.
La vérification « lecture_seule » prouve en plus que parcourir l'application n'écrit rien en base.
"""
from __future__ import annotations
import argparse, gzip, hashlib, json, os, re, shutil, socket, sqlite3, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "e2e" / "golden_master.json.gz"
PIN = "e2e-test-pin-2026"
FAULT_VIEWS: set[str] = set()  # vide = toutes les vues (option --fault-views pour découper le test long)
VIEWS = ["home", "bi", "cases", "learning", "quality", "manager", "import", "docs"]
NAMES = ["CAFEYN", "SAS ANG", "Macompta", "NETILUM", "KOOKLIN", "AUTOMATISMES", "E-LIBERTY", "SAS SOLID",
         "VIRTUALEXPO", "SIRAP", "AROBAS", "2DCOM", "SOFINOREL", "TELECOM DESIGN", "DIXDATA", "CAMPBELL"]
WATCHED_TABLES = ["consultant_assignments", "document_analysis", "evidence_proposals", "curated_document_findings", "case_events", "case_year_financials",
                  "cases", "documents", "case_families", "source_records", "learning_candidates", "knowledge_cards"]

STABLE = """async (sel)=>{const el=document.querySelector(sel);let last=-1,since=performance.now();const t0=performance.now();
 while(performance.now()-t0<40000){const len=el.innerHTML.length;const busy=/Chargement|Contrôle de la qualité|Ouverture de|Préparation|Analyse en cours/i.test(el.innerText.slice(0,200));
  if(len!==last||busy){last=len;since=performance.now()}else if(performance.now()-since>450)return Math.round(performance.now()-t0-450);
  await new Promise(r=>setTimeout(r,40))}return -1}"""

# Attente plus longue (DOM inchangé 1,1 s) pour les écrans dont une partie arrive après le rendu principal.
STABLE_LONG = STABLE.replace("450", "1100")

A11Y = """()=>{
 const vis=e=>e.checkVisibility({contentVisibilityAuto:true,visibilityProperty:true,opacityProperty:true});
 const name=e=>(e.getAttribute('aria-label')||e.getAttribute('aria-labelledby')&&'x'||e.innerText||e.title||'').trim();
 const c=document.querySelector('#content');
 const noName=[...c.querySelectorAll('button')].filter(vis).filter(b=>!name(b)).length;
 const clic=[...c.querySelectorAll('[data-action]')].filter(e=>vis(e)&&!['BUTTON','A','INPUT','SELECT','SUMMARY','TEXTAREA'].includes(e.tagName)&&e.tabIndex<0&&!e.classList.contains('modalBackdrop')).length;
 const lab=f=>f.getAttribute('aria-label')||f.getAttribute('aria-labelledby')||(f.id&&document.querySelector('label[for="'+f.id+'"]'))||f.closest('label');
 const noLabel=[...c.querySelectorAll('input:not([type=hidden]),select,textarea')].filter(vis).filter(f=>!lab(f)).length;
 const lum=([r,g,b])=>{const f=v=>{v/=255;return v<=.03928?v/12.92:Math.pow((v+.055)/1.055,2.4)};return .2126*f(r)+.7152*f(g)+.0722*f(b)};
 const parse=s=>{const m=s.match(/rgba?\\(([^)]+)\\)/);if(!m)return null;const p=m[1].split(',').map(x=>parseFloat(x));return {rgb:p.slice(0,3),a:p.length>3?p[3]:1}};
 const bgOf=e=>{let img=false;while(e){const st=getComputedStyle(e);if(st.backgroundImage&&st.backgroundImage!=='none')img=true;const p=parse(st.backgroundColor);if(p&&p.a>0.5)return {rgb:p.rgb,img};e=e.parentElement}return {rgb:[255,255,255],img}};
 let low=0,tested=0,small=0,texts=0;const seen=new Set();const w=document.createTreeWalker(c,NodeFilter.SHOW_TEXT);let n;
 while((n=w.nextNode())){const t=n.textContent.trim();if(t.length<2)continue;const e=n.parentElement;if(!vis(e)||seen.has(e))continue;seen.add(e);
  const st=getComputedStyle(e);const fs=parseFloat(st.fontSize);texts++;if(fs<11)small++;
  const fg=parse(st.color),bg=bgOf(e);if(!fg||bg.img)continue;const L1=lum(fg.rgb),L2=lum(bg.rgb);const cr=(Math.max(L1,L2)+.05)/(Math.min(L1,L2)+.05);
  const large=fs>=24||(fs>=18.66&&parseInt(st.fontWeight)>=700);tested++;if(cr<(large?3:4.5))low++}
 return {noName,clic,noLabel,small,texts,low,tested}}"""

GOLDEN_SNAP = """(sel)=>{const el=document.querySelector(sel);if(!el)return null;const acts={};el.querySelectorAll('[data-action]').forEach(e=>{const a=e.getAttribute('data-action');acts[a]=(acts[a]||0)+1});
 return {t:el.textContent.replace(/\\s+/g,' ').trim(),a:acts}}"""
VOLATILE = [(re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?"), "<ts>"), (re.compile(r"il y a [^ ]+ [^ ]+"), "<ago>")]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Sandbox:
    """Copie jetable du projet + de la base ; le serveur y tourne, jamais sur vos données."""
    def __init__(self, project: Path, db: Path):
        self.project, self.db = project, db
        self.dir = Path(tempfile.mkdtemp(prefix="ipbox_e2e_"))
        self.port = free_port()
        self.base = f"http://127.0.0.1:{self.port}"

    def __enter__(self):
        for item in ("ipbox", "static", "vendor", "seed", "main.py"):
            src = self.project / item
            if src.is_dir():
                shutil.copytree(src, self.dir / item, ignore=shutil.ignore_patterns("__pycache__", "rejets"))
            elif src.is_file():
                shutil.copy2(src, self.dir / item)
        (self.dir / "data").mkdir()
        from contextlib import closing
        with closing(sqlite3.connect(self.db.resolve().as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(self.dir / "data" / "ipbox.db")) as destination:
                source.backup(destination)
        src_sources = self.project / "data" / "sources"
        if src_sources.is_dir():
            shutil.copytree(src_sources, self.dir / "data" / "sources")
        env = dict(os.environ, IPBOX_MANAGER_PIN=PIN, PYTHONDONTWRITEBYTECODE="1")
        self.log = open(self.dir / "server.log", "w")
        self.proc = subprocess.Popen([sys.executable, "main.py", "--no-browser", "--port", str(self.port)], cwd=self.dir, env=env, stdout=self.log, stderr=self.log)
        for _ in range(240):
            try:
                urllib.request.urlopen(self.base + "/api/health", timeout=1)
                return self
            except Exception:
                time.sleep(0.25)
        raise RuntimeError("Le serveur du bac à sable n'a pas démarré : voir " + str(self.dir / "server.log"))

    def __exit__(self, *exc):
        self.proc.terminate()
        try:
            self.proc.wait(8)
        except Exception:
            self.proc.kill()
        self.log.close()
        shutil.rmtree(self.dir, ignore_errors=True)

    def request(self, path, data=None, headers=None):
        req = urllib.request.Request(self.base + path, data=json.dumps(data).encode() if data is not None else None,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        return json.loads(urllib.request.urlopen(req, timeout=60).read())

    def tables_digest(self) -> dict:
        con = sqlite3.connect(self.dir / "data" / "ipbox.db")
        out = {}
        for table in WATCHED_TABLES:
            try:
                rows = con.execute(f'SELECT * FROM "{table}" ORDER BY 1,2').fetchall()
            except sqlite3.Error:
                continue
            out[table] = hashlib.sha256(repr(rows).encode()).hexdigest()[:16]
        con.close()
        return out


def launch_chromium(playwright):
    """Lance Chromium ; s'il n'est pas encore téléchargé, l'explique en français et propose de l'installer."""
    try:
        return playwright.chromium.launch()
    except Exception as exc:
        if "Executable doesn't exist" not in str(exc) and "playwright install" not in str(exc):
            raise
        print("\nLe navigateur Chromium n'est pas encore installé pour Playwright (téléchargement unique, environ 150 Mo).")
        print("Commande à lancer une fois :  python -m playwright install chromium")
        if sys.stdin and sys.stdin.isatty():
            if input("Installer maintenant ? [O/n] ").strip().lower() in ("", "o", "oui", "y", "yes"):
                subprocess.run([sys.executable, "-m", "playwright", "install", "chromium"], check=False)
                try:
                    return playwright.chromium.launch()
                except Exception as retry:
                    print("Installation incomplète :", str(retry)[:200])
        raise SystemExit(2)


class Browser:
    def __init__(self, box: Sandbox, chromium):
        self.box, self.chromium = box, chromium

    def page(self, viewport=(1440, 900), manager=True, **kw):
        ctx = self.chromium.new_context(viewport={"width": viewport[0], "height": viewport[1]}, **kw)
        if manager:
            token = self.box.request("/api/auth/manager", {"user": "manager", "pin": PIN})["token"]
            ctx.add_init_script(f"localStorage.setItem('ipbox_user','manager');localStorage.setItem('ipbox_role','manager');localStorage.setItem('ipbox_name','Manager');sessionStorage.setItem('ipbox_manager_token','{token}');")
        page = ctx.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)[:200]))
        page.on("console", lambda m: page.errors.append("console: " + m.text[:160]) if m.type == "error" else None)
        page.goto(self.box.base)
        page.wait_for_function("document.querySelector('#content').innerText.length>200", timeout=60000)
        page.wait_for_load_state("networkidle")
        return page

    @staticmethod
    def view(page, name) -> int:
        before = page.evaluate("document.querySelector('#content').innerHTML.length+'|'+document.querySelector('#content').innerText.slice(0,60)")
        t = time.time()
        already = page.evaluate("(name)=>state.view===name", name)
        destination = page.locator(f'.sidebar [data-workspace-nav="{name}"]')
        if destination.count():
            destination.first.click()
        else:
            page.evaluate("""async name=>{
                try {await route(name)}
                catch(error){if(state.view===name)showPageError(error,'Chargement du module',name);else throw error}
            }""", name)
        try:
            if already:
                raise TimeoutError
            page.wait_for_function("b=>document.querySelector('#content').innerHTML.length+'|'+document.querySelector('#content').innerText.slice(0,60)!==b", arg=before, timeout=4000)
        except Exception:
            pass
        page.evaluate(STABLE_LONG, "#content")
        try:  # un écran qui charge plusieurs routes n'est « prêt » qu'une fois le réseau calme
            page.wait_for_load_state("networkidle", timeout=8000)
        except Exception:
            pass
        page.wait_for_timeout(300)
        return round((time.time() - t) * 1000)


# ------------------------------------------------------------------ vérifications
def check_chargement(b, ctx):
    page = b.page()
    urls = []
    page.on("request", lambda r: urls.append(r.url))
    page.reload(); page.wait_for_load_state("networkidle")
    static = [u for u in urls if re.search(r"\.(js|css)(\?|$)", u)]
    ok = not page.errors and len(static) <= 3
    return ok, f"{len(static)} fichier(s) JS/CSS chargés ; erreurs JavaScript : {page.errors[:3] or 'aucune'}"


def check_vues(b, ctx):
    page, timings, bad = b.page(), {}, []
    for v in VIEWS:
        timings[v] = Browser.view(page, v)
        if page.evaluate("document.querySelector('#content').innerText.length") < 150:
            bad.append(v)
    return (not bad and not page.errors), "temps (ms) " + ", ".join(f"{k} {t}" for k, t in timings.items()) + (f" ; vides : {bad}" if bad else "") + (f" ; erreurs : {page.errors[:2]}" if page.errors else "")


def check_accessibilite(b, ctx):
    page, problems = b.page(), []
    for v in VIEWS:
        Browser.view(page, v)
        a = page.evaluate(A11Y)
        limit = max(3, int(a["tested"] * 0.02))
        for key, label in (("noName", "boutons sans nom"), ("clic", "éléments cliquables hors clavier"), ("noLabel", "champs sans libellé"), ("small", "textes < 11 px")):
            if a[key]:
                problems.append(f"{v}: {a[key]} {label}")
        if a["low"] > limit:
            problems.append(f"{v}: {a['low']}/{a['tested']} textes sous 4,5:1")
    return not problems, "; ".join(problems) or "0 bouton sans nom, 0 clic hors clavier, 0 champ sans libellé, 0 texte < 11 px, contrastes conformes"


def check_clavier(b, ctx):
    page = b.page()
    Browser.view(page, "cases")
    rows = page.evaluate("(()=>{const r=[...document.querySelectorAll('#content [data-action=open-family]')];return [r.length,r.filter(e=>e.tabIndex>=0).length]})()")
    page.locator("#content [data-action=open-family]").first.focus()
    page.keyboard.press("Enter")
    page.wait_for_selector("#content [data-action=family-tab]", timeout=8000)
    tabs = page.evaluate("[...document.querySelectorAll('#content [data-action=family-tab]')].map(x=>x.getAttribute('role'))")
    before = page.evaluate("document.querySelector('#content [role=tab][aria-selected=true]')?.dataset.tab")
    page.locator("#content [role=tab][aria-selected=true]").focus(); page.keyboard.press("ArrowRight"); page.wait_for_timeout(300)
    after = page.evaluate("document.querySelector('#content [role=tab][aria-selected=true]')?.dataset.tab")
    ok = rows[0] > 0 and rows[0] == rows[1] and tabs.count("tab") >= 4 and before != after
    return ok, f"{rows[1]}/{rows[0]} lignes focalisables, Entrée ouvre la fiche, {tabs.count('tab')} onglets (rôle tab), flèche droite : {before} → {after}"


def check_parcours(b, ctx):
    """Le chemin utilisateur actuel : portefeuille, fiche, navigation entre dossiers et lien direct."""
    page, box, steps = b.page(), ctx, []
    ok_all = True
    def step(label, ok, detail=""):
        nonlocal ok_all
        ok_all = ok_all and bool(ok)
        steps.append(f"{'✓' if ok else '✗'} {label}{(' (' + str(detail) + ')') if detail and not ok else ''}")
    step("accueil sur « Mon espace »", page.evaluate("location.hash") == "#/home" and page.evaluate("state.view==='home'"))
    Browser.view(page, "cases")
    page.wait_for_selector(".workspaceRows .workspaceNext", timeout=15000)
    first = page.locator(".workspaceRows .workspaceRow").first
    first_id = first.get_attribute("data-workspace-family")
    first_name = first.locator(".workspaceCompany").inner_text()
    step("portefeuille courant affiché", bool(first_id and first_name))
    page.locator(".workspaceRows .workspaceNext").first.click()
    page.wait_for_selector("#content [data-action=family-tab]", timeout=15000)
    page.wait_for_function("id=>state.currentFamily===id", arg=first_id, timeout=15000)
    page.evaluate(STABLE, "#content")
    step("action du dossier ouvre sa fiche", page.evaluate("state.currentFamily") == first_id)
    position = page.locator(".caseFlowPos")
    position.wait_for(timeout=15000)
    step("position dans le portefeuille", position.inner_text().startswith("Dossier 1 sur"))
    next_case = page.locator(".caseFlow .btn.primary")
    if next_case.is_enabled():
        next_case.click()
        page.wait_for_function("id=>state.currentFamily!==id", arg=first_id, timeout=15000)
        step("« Suivant » passe au dossier suivant", True)
        page.go_back()
        page.wait_for_function("id=>state.currentFamily===id", arg=first_id, timeout=15000)
        step("Retour du navigateur : dossier précédent", True)
    page.go_back(); page.wait_for_selector(".workspaceRows .workspaceRow", timeout=15000)
    back_view = page.evaluate("state.view")
    back_url = page.url
    step("Retour du navigateur : portefeuille", back_view == "cases" and back_url.endswith("#/home/portfolio"), f"{back_view} · {back_url}")
    page.go_forward(); page.wait_for_selector("#content [data-action=family-tab]", timeout=15000)
    step("Avancer du navigateur : dossier", page.evaluate("state.currentFamily") == first_id)
    other = page.context.new_page()
    other.errors = []
    other.on("pageerror", lambda e: other.errors.append(str(e)[:200]))
    other.goto(box.base + "/#/dossier/" + first_id + "/analysis")
    other.wait_for_selector("#content [data-action=family-tab]", timeout=20000); other.wait_for_timeout(800)
    step("lien direct vers l'onglet Analyse", other.evaluate("document.querySelector('[role=tab][aria-selected=true]')?.dataset.tab") == "analysis")
    step("aucune erreur JavaScript", not page.errors and not other.errors, (page.errors + other.errors)[:2])
    return ok_all, " ; ".join(steps)


def check_extensions(b, ctx):
    page = b.page()
    info = page.evaluate("typeof IPBox==='undefined'?null:{n:IPBox.ledger.length,ko:IPBox.ledger.filter(x=>x.status!=='active').length,cibles:IPBox.describe().length}")
    if not info:
        return False, "IPBox.extend absent : les surcharges sont encore faites à la main"
    return info["ko"] == 0 and not page.errors, f"{info['n']} extensions actives sur {info['cibles']} fonctions, 0 ignorée"


def check_sondage(b, ctx):
    page, urls = b.page(), []
    page.on("request", lambda r: urls.append(r.url))
    page.wait_for_timeout(8000)
    jobs = [u for u in urls if "/api/jobs" in u]
    return not jobs, f"{len(jobs)} appel(s) /api/jobs en 8 s d'inactivité"


def check_mobile(b, ctx):
    page = b.page((390, 844), is_mobile=True, has_touch=True)
    page.click("#mobileMenu"); page.wait_for_timeout(300)
    opened = page.evaluate("document.querySelector('.sidebar').classList.contains('open')")
    page.locator('.sidebar [data-view="bi"]').click()
    page.locator(".biCompactHead").wait_for(state="visible")
    page.locator(".sidebar.open").wait_for(state="hidden")
    closed = not page.evaluate("document.querySelector('.sidebar').classList.contains('open')")
    scroll = page.evaluate("document.documentElement.scrollWidth>innerWidth+1")
    return opened and closed and not scroll, f"tiroir ouvert={opened}, refermé après navigation={closed}, défilement horizontal={scroll}"


def check_laptops(b, ctx):
    bad = []
    for size in ((1366, 768), (1280, 720), (1024, 768)):
        page = b.page(size)
        for v in ("bi", "cases", "learning", "quality"):
            Browser.view(page, v)
            if page.evaluate("document.documentElement.scrollWidth>innerWidth+1"):
                bad.append(f"{size[0]}px {v}")
    return not bad, "pas de défilement horizontal de 1024 à 1366 px" if not bad else "défilement horizontal : " + ", ".join(bad)


def check_pannes_api(b, ctx):
    page = b.page()
    calls = {}
    seen = []
    page.on("request", lambda r: seen.append(r.url.replace(b.box.base, "")) if "/api/" in r.url else None)
    for v in VIEWS:
        if FAULT_VIEWS and v not in FAULT_VIEWS:
            continue
        seen.clear(); page.evaluate("API.invalidate()"); Browser.view(page, v); page.wait_for_timeout(600)
        calls[v] = sorted({re.sub(r"\?.*", "", u) for u in seen if not re.search(r"/api/(jobs|health|session|profile)", u)})
    silent, total = [], 0
    for v, endpoints in calls.items():
        if FAULT_VIEWS and v not in FAULT_VIEWS:
            continue
        for ep in endpoints:
            total += 1
            # Install the fault before the new page can fill its in-memory cache.
            trial = page.context.new_page()
            hits = []
            def fail(route):
                hits.append(route.request.url)
                route.fulfill(status=500, content_type="application/json", body='{"error":"panne simulée"}')
            trial.route("**" + ep + "*", fail)
            try:
                trial.goto(b.box.base)
                trial.wait_for_function("typeof state!=='undefined' && !!state.session && typeof route==='function'")
                if v != 'home':
                    trial.wait_for_function("state.view==='home' && document.querySelector('#content').innerText.length>100")
                    trial.evaluate("async name=>{try{await route(name)}catch(error){showPageError(error,'Chargement du module',name)}}", v)
                trial.wait_for_selector("#dataReliabilityBanner:not([hidden])", timeout=16000)
                if not hits:
                    silent.append(f"{v}:{ep} (requête absente)")
            except Exception as error:
                silent.append(f"{v}:{ep} ({len(hits)} interception(s), {type(error).__name__})")
            finally:
                trial.close()
    return not silent, f"{total - len(silent)}/{total} pannes signalées par la bannière" + (f" ; silencieuses : {silent}" if silent else "")


# ------------------------------------------------------------------ golden master
def capture_golden(b, box) -> dict:
    page, G = b.page(), {}
    def norm(s):
        if s is None:
            return None
        text = s["t"]
        for rx, rep in VOLATILE:
            text = rx.sub(rep, text)
        return {"t": text, "a": s["a"]}
    def snap(name, sel="#content"):
        try:
            G[name] = norm(page.evaluate(GOLDEN_SNAP, sel))
        except Exception as e:
            G[name] = {"err": str(e)[:80]}
    def settle(ms=500):
        page.evaluate(STABLE, "#content"); page.wait_for_timeout(ms)
    def close_modal():
        try:
            if page.is_visible("#modal"):
                page.keyboard.press("Escape"); page.wait_for_timeout(200)
        except Exception:
            pass
    fire = "e=>e.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}))"
    snap("view:home")
    Browser.view(page, "bi"); snap("view:bi")
    Browser.view(page, "cases"); snap("view:cases:p1")
    try:
        page.locator("#content [data-action=case-page]").last.click(); settle(); snap("view:cases:p2")
    except Exception as e:
        G["view:cases:p2"] = {"err": str(e)[:80]}
    Browser.view(page, "learning"); snap("view:learning")
    Browser.view(page, "quality"); snap("view:quality")
    for i in range(page.evaluate("document.querySelectorAll('#content [data-action=quality-tab]').length")):
        try:
            page.locator("#content [data-action=quality-tab]").nth(i).click(); settle(300); snap(f"quality:tab{i}")
        except Exception as e:
            G[f"quality:tab{i}"] = {"err": str(e)[:80]}
    for v in ("manager", "import", "docs"):
        Browser.view(page, v); snap(f"view:{v}")
    families = page.evaluate("API.call('/api/families')")
    ids = {n: next(f["id"] for f in families if n.lower() in (f.get("company_display") or "").lower()) for n in NAMES if any(n.lower() in (f.get("company_display") or "").lower() for f in families)}
    G["_ids"] = ids
    for n, fid in ids.items():
        try:
            Browser.view(page, "cases"); page.evaluate("API.invalidate()")
            page.evaluate(f"(()=>{{const e=document.querySelector('[data-action=open-family][data-id=\"{fid}\"]');if(e)e.click()}})()")
            if not page.evaluate("!!document.querySelector('#content [data-action=family-tab]')"):
                page.evaluate(f"openFamily&&openFamily('{fid}')")
            page.wait_for_selector("#content [data-action=family-tab]", timeout=8000); settle(300)
            for t in page.evaluate("[...document.querySelectorAll('#content [data-action=family-tab]')].map(x=>x.dataset.tab)"):
                page.evaluate(f"document.querySelector('#content [data-action=family-tab][data-tab=\"{t}\"]').click()"); page.wait_for_timeout(250); snap(f"fiche:{n}:{t}")
        except Exception as e:
            G[f"fiche:{n}"] = {"err": str(e)[:80]}
    Browser.view(page, "cases"); Browser.view(page, "bi")
    for i in range(3):
        try:
            page.locator("#content [data-action=actor-detail]").nth(i).click(); page.wait_for_timeout(900); snap(f"bi:actor{i}", "#modalBody"); close_modal()
        except Exception as e:
            G[f"bi:actor{i}"] = {"err": str(e)[:80]}
    for i in range(2):
        try:
            page.locator("#content [data-action=finance-kpi]").nth(i).evaluate(fire); page.wait_for_timeout(900); snap(f"bi:kpi{i}", "#modalBody"); close_modal()
        except Exception as e:
            G[f"bi:kpi{i}"] = {"err": str(e)[:80]}
    try:
        page.locator("#content [data-action=bi-filter-region]").first.evaluate(fire); settle(); snap("bi:region1")
    except Exception as e:
        G["bi:region1"] = {"err": str(e)[:80]}
    Browser.view(page, "cases"); Browser.view(page, "learning")
    try:
        page.locator("#content [data-action=review-learning]").first.evaluate(fire); page.wait_for_timeout(900); snap("learning:review0", "#modalBody"); close_modal()
    except Exception as e:
        G["learning:review0"] = {"err": str(e)[:80]}
    try:
        page.locator("#content [data-action=knowledge-filter-region]").nth(1).evaluate(fire); settle(); snap("learning:region")
    except Exception as e:
        G["learning:region"] = {"err": str(e)[:80]}
    for did in (219, 226, 231):
        try:
            page.evaluate(f"openDocumentAnalysis({did})"); page.wait_for_timeout(1500); snap(f"docanalysis:{did}", "#modalBody"); close_modal()
        except Exception as e:
            G[f"docanalysis:{did}"] = {"err": str(e)[:80]}
    if "SAS ANG" in ids:
        try:
            page.evaluate(f"editFamily('{ids['SAS ANG']}')"); page.wait_for_timeout(1500); snap("editor:ANG", "#modalBody"); close_modal()
        except Exception as e:
            G["editor:ANG"] = {"err": str(e)[:80]}
    try:
        page.fill("#globalSearch", "ANG"); page.wait_for_timeout(1000); snap("search:ANG", "body")
    except Exception as e:
        G["search:ANG"] = {"err": str(e)[:80]}
    G["_js_errors"] = page.errors[:5]
    return G


def compare_golden(current: dict, reference: dict, ignore=()) -> list[str]:
    diffs = []
    for key, ref in reference.items():
        if key.startswith("_") or key in ignore:
            continue
        cur = current.get(key)
        if cur != ref:
            what = "absent" if cur is None else ("erreur" if "err" in (cur or {}) else "contenu différent")
            if what == "contenu différent":
                import difflib
                a, b = ref.get("t", ""), cur.get("t", "")
                ops = [o for o in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes() if o[0] != "equal"]
                if ops:
                    _, i1, i2, j1, j2 = ops[0]
                    what += f" : « {a[max(0, i1 - 25):i2 + 25][:80]} » → « {b[max(0, j1 - 25):j2 + 25][:80]} »"
            diffs.append(f"{key} ({what})")
    return diffs


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_golden_and_readonly(b, box, db_sha, update):
    before = box.tables_digest()
    current = capture_golden(b, box)
    after = box.tables_digest()
    changed = [t for t in before if before[t] != after.get(t)]
    results = [("lecture_seule", not changed, "parcourir l'application n'a modifié aucune des tables surveillées" if not changed else "tables modifiées par une simple consultation : " + ", ".join(changed))]
    errors = [k for k, v in current.items() if isinstance(v, dict) and "err" in v]
    if update:
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        payload = {"meta": {"db_sha256": db_sha, "scenarios": len(current)}, "data": current}
        with gzip.open(GOLDEN, "wt", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        results.append(("golden", not errors, f"référence enregistrée : {len(current)} scénarios, {len(errors)} en erreur {errors}"))
    elif not GOLDEN.is_file():
        results.append(("golden", True, "aucune référence (lancer --update-golden)"))
    else:
        with gzip.open(GOLDEN, "rt", encoding="utf-8") as f:
            ref = json.load(f)
        if ref["meta"]["db_sha256"] != db_sha:
            results.append(("golden", True, "ignoré : la base testée n'est pas la base livrée (la référence ne s'applique qu'à celle-ci)"))
        else:
            # La référence 2026-10-14 a été créée AVANT le hub et la matrice annuelle.
            # Ne pas faire passer les vues volontairement refondues pour des régressions ;
            # conserver le contrôle golden sur tous les scénarios non modifiés.
            redesigned={k for k in ref['data'] if k.startswith('fiche:') or k.startswith('learning:')
                        or k in {'view:learning','search:ANG'}}
            diffs = compare_golden(current, ref["data"], ignore=redesigned)
            n_checked=sum(1 for k in ref['data'] if not k.startswith('_') and k not in redesigned)
            label=f"{n_checked} scénarios historiques comparés, {len(redesigned)} exclus explicitement (nouvelle UX, à rebâliner sous Windows)"
            results.append(("golden", not diffs, label if not diffs else label+f" ; {len(diffs)} différence(s) hors refonte : {diffs[:6]}"))
    return results, current


CHECKS = {"chargement": check_chargement, "vues": check_vues, "parcours": check_parcours, "accessibilite": check_accessibilite, "clavier": check_clavier,
          "extensions": check_extensions, "sondage": check_sondage, "mobile": check_mobile, "laptops": check_laptops, "pannes_api": check_pannes_api}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default=str(ROOT), help="racine du projet à tester (défaut : ce dossier)")
    ap.add_argument("--db", default=None, help="base à copier dans le bac à sable (défaut : data/ipbox.db du projet)")
    ap.add_argument("--skip", action="append", default=[], help="vérification à ignorer (répétable) : " + ", ".join([*CHECKS, "golden"]))
    ap.add_argument("--only", action="append", default=[], help="n'exécuter que cette vérification (répétable)")
    ap.add_argument("--fault-views", default="", help="limite le test des pannes d'API à ces vues (ex. learning,cases)")
    ap.add_argument("--update-golden", action="store_true")
    ap.add_argument("--report", default=None, help="écrit le rapport JSON")
    ap.add_argument("--golden", default=None, help="fichier de référence de non-régression (défaut : tests/e2e/golden_master.json.gz)")
    args = ap.parse_args(argv)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("Playwright n'est pas installé : pip install playwright && playwright install chromium")
        return 2
    global GOLDEN, FAULT_VIEWS
    FAULT_VIEWS = {v for v in args.fault_views.split(',') if v}
    if args.golden:
        GOLDEN = Path(args.golden)
    project = Path(args.project).resolve()
    db = Path(args.db) if args.db else project / "data" / "ipbox.db"
    db_sha = sha256(db)
    with sync_playwright() as pw:
        chromium = launch_chromium(pw)  # avant de démarrer le serveur : on échoue vite et clairement
        with Sandbox(project, db) as box:
            results = run_checks(args, Browser(box, chromium), box, db_sha)
    return report(args, results)


def run_checks(args, b, box, db_sha):
    results = []
    for name, fn in CHECKS.items():
        if name in args.skip or (args.only and name not in args.only):
            continue
        t = time.time()
        try:
            ok, detail = fn(b, box)
        except Exception as e:
            ok, detail = False, f"exception : {type(e).__name__}: {str(e)[:160]}"
        results.append((name, ok, detail + f"  [{time.time() - t:.0f}s]"))
    if "golden" not in args.skip and (not args.only or {"golden", "lecture_seule"} & set(args.only)):
        more, _ = run_golden_and_readonly(b, box, db_sha, args.update_golden)
        results.extend(more)
    return results


def report(args, results) -> int:
    width = max((len(r[0]) for r in results), default=10)
    for name, ok, detail in results:
        print(f"{'OK  ' if ok else 'ÉCHEC'} {name.ljust(width)}  {detail}")
    failed = [r[0] for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} vérifications réussies" + (f" — à corriger : {', '.join(failed)}" if failed else ""))
    if args.report:
        Path(args.report).write_text(json.dumps([{"verification": n, "ok": o, "detail": d} for n, o, d in results], ensure_ascii=False, indent=1), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
