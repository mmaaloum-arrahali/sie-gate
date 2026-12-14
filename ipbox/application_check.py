from __future__ import annotations

from pathlib import Path
from typing import Any, Dict

from .storage import init_db, rows, row
from .server import diagnostics, family_workspace_payload
from .business_rules import self_test as business_rules_test
from .business_engine import self_test as business_test
from .analytics import dossier_self_test, family_user_detail, consolidated_year_view, workspace_year_coverage
from .finance import family_finance
from .bi_engine import self_test as bi_test
from .intelligence import self_test as intelligence_test
from .runtime_doctor import self_test as runtime_test
from .governance_check import self_test as governance_test
from .family_governance import self_test as family_governance_test
from .journey_engine import self_test as journey_test
from .comment_intelligence import refresh_comment_intelligence, self_test as comment_intelligence_test
from .sie_directory import self_test as sie_directory_test
from .authority_directory import self_test as authority_directory_test
from .document_intelligence import self_test as document_intelligence_test
from .integrity_rules import run as integrity_audit

ROOT = Path(__file__).resolve().parents[1]


def _result(name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    ok = bool(payload.get("ok", True))
    if ok:
        passed = payload.get("passed")
        total = payload.get("total")
        detail = f"{passed}/{total}" if passed is not None and total is not None else "OK"
    else:
        failures = [x for x in payload.get("tests", payload.get("checks", [])) if not x.get("ok", False)]
        detail = failures or payload.get("detail") or "Échec à examiner"
    return {"name": name, "ok": ok, "detail": detail}


def _ux_check() -> Dict[str, Any]:
    """Test actual portfolio semantics and assembled front assets.

    Interactive keyboard/API failure testing lives in outils/test_front_composants.py,
    because the standard Windows launcher deliberately requires no Node/Playwright.
    """
    from .server import observed_rpc_funnel
    from .analytics import family_worklist
    tests=[]
    def test(name,ok,detail):tests.append({'name':name,'ok':bool(ok),'detail':str(detail)})
    full=observed_rpc_funnel()
    test('Dénominateurs RPC par dossier indépendants',
         0 <= full['rpc_rejection_to_ta'] <= full['rpc_rejection_traces'] <= full['rpc_traces'] <= full['scope_families'],
         'RPC {rpc_traces}, rejets {rpc_rejection_traces}, contentieux après rejet {rpc_rejection_to_ta}'.format(**full))
    work=family_worklist('')
    test('Périmètre BI / dossiers identique',len(work)==full['scope_families'],f'{len(work)}/{full["scope_families"]}')
    region=observed_rpc_funnel('Pays de la Loire')
    test('Filtre région sans pseudo-réplication',region['scope_families']<=full['scope_families'] and region['rpc_rejection_traces']<=region['rpc_traces'],str(region['scope_families']))
    import re
    html=(ROOT/'static/index.html').read_text(encoding='utf-8')
    styles=re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"',html)
    scripts=re.findall(r'<script[^>]+src="([^"]+)"',html)
    assets=styles+scripts
    missing=[]
    for url in assets:
        file=ROOT/'static'/url.split('?')[0].lstrip('/')
        if not file.is_file():missing.append(url)
    test('Tous les assets front référencés sont présents',not missing,missing or f'{len(assets)} fichiers')
    test('Feuille CSS unique optimisée',len(styles)==1 and 'bundle.css' in styles[0],str(styles))
    test('Versions des assets par empreinte stable',all(re.search(r'\?v=[a-f0-9]{12}$',url) for url in assets),'empreintes de contenu')
    return {'ok':all(t['ok'] for t in tests),'passed':sum(t['ok'] for t in tests),'total':len(tests),'tests':tests}


def _workspace_payload_check() -> Dict[str, Any]:
    """Exercise the same dossier composition path as the real HTTP workspace route."""
    tests=[]
    targets=[]
    for needle in ("AVANTEAM", "DICSIT"):
        r=row("SELECT id,company_display FROM case_families WHERE UPPER(company_display) LIKE ? ORDER BY company_display LIMIT 1",(f"%{needle}%",))
        if r and r.get('id') not in {x.get('id') for x in targets}: targets.append(r)
    r=row("""SELECT f.id,f.company_display,COUNT(s.id) n FROM case_families f
             LEFT JOIN source_records s ON s.family_id=f.id GROUP BY f.id
             ORDER BY n DESC,f.company_display LIMIT 1""")
    if r and r.get('id') not in {x.get('id') for x in targets}: targets.append(r)
    critical={'finance','consolidated_years','year_coverage'}
    for t in targets:
        try:
            d=family_workspace_payload(t['id'])
            cov=(d or {}).get('year_coverage') or {}
            warns=set((d or {}).get('partial_warnings') or [])
            ok=bool(d) and bool(cov.get('ok')) and not bool(warns & critical)
            represented=set(str(x) for x in cov.get('represented_years') or [])
            if 'AVANTEAM' in str(t.get('company_display') or '').upper():
                ok=ok and {'2022','2023'}.issubset(represented)
            detail=f"{t.get('company_display')} · exercices {', '.join(sorted(represented)) or 'aucun'}"
            if warns: detail+=f" · analyses secondaires indisponibles: {', '.join(sorted(warns))}"
            tests.append({'name':t.get('company_display') or t['id'],'ok':ok,'detail':detail})
        except Exception as exc:
            tests.append({'name':t.get('company_display') or t['id'],'ok':False,'detail':f"{type(exc).__name__}: {exc}"})
    return {'ok':bool(tests) and all(x['ok'] for x in tests),'passed':sum(1 for x in tests if x['ok']),'total':len(tests),'tests':tests}


def _year_visibility_check() -> Dict[str, Any]:
    """Fast corpus-wide guard: every year present in source/finance/doc data must survive consolidation."""
    import re
    from collections import defaultdict
    src_by=defaultdict(list);fin_by=defaultdict(list);docs_by=defaultdict(list);names={}
    for f in rows("SELECT id,company_display FROM case_families"):
        names[f['id']]=f.get('company_display') or f['id']
    for r in rows("SELECT family_id,fiscal_years,status,procedure_type,lastdate,source_name,source_priority,administration,problematic,device,is_current FROM source_records WHERE family_id IS NOT NULL"):
        src_by[r['family_id']].append(r)
    for r in rows("SELECT family_id,fiscal_year,is_gain_claimed,is_gain_at_risk,is_gain_redressed,is_gain_accepted,is_gain_refunded,financial_status,issue_outcome FROM case_year_financials WHERE family_id IS NOT NULL"):
        fin_by[r['family_id']].append(r)
    for r in rows("""SELECT c.family_id,c.fiscal_years,d.id,d.filename,c.document_type,c.doc_date
                     FROM documents d JOIN cases c ON c.id=d.case_id WHERE c.family_id IS NOT NULL"""):
        docs_by[r['family_id']].append(r)
    fids=sorted(set(src_by)|set(fin_by)|set(docs_by))
    tests=[];failures=[]
    for fid in fids:
        expected=set()
        for r in src_by[fid]: expected.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(r.get('fiscal_years') or '')))
        for r in fin_by[fid]:
            if str(r.get('fiscal_year') or '').strip(): expected.add(str(r.get('fiscal_year')).strip())
        for d in docs_by[fid]: expected.update(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(d.get('fiscal_years') or '')))
        workspace={'snapshot':{'years':sorted(expected)},'source_records':src_by[fid],'journeys':{'processes':[],'threads':[]},'documents':docs_by[fid],'motifs':[],'scope_resolution':{},'finance':{'years':fin_by[fid]}}
        try:
            consolidated=consolidated_year_view(fid,workspace,{'years':fin_by[fid]})
            cov=workspace_year_coverage(workspace,consolidated)
            ok=bool(cov.get('ok'))
            if not ok: failures.append(f"{names.get(fid,fid)}: {', '.join(cov.get('missing_years') or [])}")
            tests.append({'name':names.get(fid,fid),'ok':ok,'detail':cov.get('message') or ''})
        except Exception as exc:
            failures.append(f"{names.get(fid,fid)}: {type(exc).__name__}: {exc}")
            tests.append({'name':names.get(fid,fid),'ok':False,'detail':str(exc)})
    return {
        'ok':bool(tests) and not failures,
        'passed':sum(1 for x in tests if x['ok']),
        'total':len(tests),
        'tests':tests if failures else [],
        'detail':('Tous les exercices source/finance/document restent visibles sur '+str(len(tests))+' dossier(s).') if not failures else failures[:12],
    }


def self_test() -> Dict[str, Any]:
    init_db()
    refresh_comment_intelligence()
    environment = diagnostics()
    checks = [
        _result("Environnement local", environment),
        _result("Règles métier", business_rules_test()),
        _result("Cohérence métier", business_test()),
        _result("Dossiers et parcours", dossier_self_test()),
        _result("Moteur procédural", journey_test()),
        _result("Analyse territoriale", bi_test()),
        _result("Commentaires du suivi", comment_intelligence_test()),
        _result("Cartographie SIE", sie_directory_test()),
        _result("Directions & juridictions", authority_directory_test()),
        _result("Lecture documentaire métier", document_intelligence_test()),
        _result("Connaissances", intelligence_test()),
        _result("Parcours consultant", _ux_check()),
        _result("Gouvernance consultant / manager", governance_test()),
        _result("Gouvernance des dossiers", family_governance_test()),
        _result("Payload réel des dossiers", _workspace_payload_check()),
        _result("Écrans réels", runtime_test()),
        _result("Couverture des exercices", _year_visibility_check()),
        _result("Contraintes SQL et audit des preuves", {"ok":integrity_audit(0)["ok"], "detail":"Contrôle de clés étrangères ; anomalies métier détaillées sur /api/integrity-audit"}),
    ]
    return {
        "ok": all(x["ok"] for x in checks),
        "passed": sum(1 for x in checks if x["ok"]),
        "total": len(checks),
        "checks": checks,
        "warnings": environment.get("warnings", []),
        "quality_audit": {k:v for k,v in integrity_audit(0).items() if k!="items"},
    }
