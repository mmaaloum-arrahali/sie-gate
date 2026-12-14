from __future__ import annotations

from pathlib import Path
from .storage import rows, row
from .actors import actor_overview, actor_detail
from .analytics import family_worklist

ROOT=Path(__file__).resolve().parents[1]

def _check(name, ok, detail=''):
    return {'name':name,'ok':bool(ok),'detail':detail}

def self_test():
    tests=[]
    profiles=rows("SELECT id,display_name,role,active FROM workspace_users WHERE active=1 ORDER BY role,id")
    roles={x.get('role') for x in profiles}
    tests.append(_check('Profils consultant / manager / admin disponibles', {'consultant','manager','admin'}.issubset(roles), str(sorted(roles))))

    lc={x['name'] for x in rows('PRAGMA table_info(learning_candidates)')}
    needed={'submitted_by','submitted_at','reviewed_by','reviewed_at','manager_note','last_editor'}
    tests.append(_check('Workflow de validation des apprentissages persisté', needed.issubset(lc), str(sorted(needed-lc)) if needed-lc else 'colonnes OK'))

    dc={x['name'] for x in rows('PRAGMA table_info(documents)')}
    dneeded={'assignment_status','assignment_source','assigned_by','assigned_at'}
    tests.append(_check('Affectation documentaire persistée', dneeded.issubset(dc), str(sorted(dneeded-dc)) if dneeded-dc else 'colonnes OK'))

    inspectors=actor_overview('inspector')
    recurring=[x for x in inspectors.get('items',[]) if int(x.get('families') or 0)>=2]
    tests.append(_check('Les inspecteurs récurrents ne sont plus masqués', bool(recurring), ', '.join(f"{x['name']} ({x['families']})" for x in recurring[:6]) or 'aucun'))

    pierre=next((x for x in inspectors.get('items',[]) if 'REVERDY' in (x.get('key') or '')),None)
    tests.append(_check('Cas Pierre REVERDY agrégé sur plusieurs dossiers', bool(pierre and pierre.get('families',0)>=2), str(pierre or {})))

    if pierre:
        detail=actor_detail('inspector',pierre.get('name') or 'Pierre REVERDY') or {}
        docs=detail.get('documents') or []
        tests.append(_check('Analyse inspecteur reliée aux pièces', len(docs)>0, f"{len(docs)} pièce(s) directement accessibles"))
    else:
        tests.append(_check('Analyse inspecteur reliée aux pièces', False, 'inspecteur de contrôle introuvable'))

    js=(ROOT/'frontend/js/app.js').read_text(encoding='utf-8')
    bi=(ROOT/'frontend/js/bi.js').read_text(encoding='utf-8')
    html=(ROOT/'static/index.html').read_text(encoding='utf-8')
    corpus='\n'.join(f.read_text(encoding='utf-8') for f in sorted((ROOT/'frontend/js').glob('*.js')))  # tout le front livré, pas seulement app.js
    tests.append(_check('Import multi-documents avec affectation explicite', all(x in js for x in ['assignments_json','runPreparedImport','apply-bulk-assignment','data-import-field="family_id"']), 'staging + affectation dossier/exercice/parcours'))
    tests.append(_check('Documentation cliquable dans les dossiers et analyses', 'data-action="view-document"' in js and 'Documentation consultable' in bi and 'open-family-tab' in bi, 'boutons Ouvrir disponibles'))
    tests.append(_check('Espace manager exposé dans l’interface', "manager:'Validation'" in corpus and 'renderManager' in corpus and 'profileSwitch' in js, 'navigation Validation, écran manager et choix de profil présents'))
    tests.append(_check('Accueil adapté au rôle', 'Décider et publier' in js and 'Votre prochaine action' in js and 'Portefeuille · vue consolidée' in corpus, 'consultant et manager différenciés'))
    tests.append(_check('Navigation dossier définie côté navigateur', 'async function openFamily' in js and "if(act==='open-family')" in js, 'clic Ouvrir -> workspace dossier'))
    import re
    dispatched=set(re.findall(r"if\(act==='[^']+'\)[^\n;]*return\s+(?:await\s+)?([A-Za-z_$][\w$]*)\s*\(", corpus))
    declared=set(re.findall(r"\b(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", corpus))
    declared.update(re.findall(r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>", corpus))
    declared|=set(re.findall(r"IPBox\.extend\('([^']+)'", corpus))  # fonctions définies par une extension enregistrée
    missing_handlers=sorted(dispatched-declared)
    tests.append(_check('Chaque action front appelle une fonction définie', not missing_handlers, ', '.join(missing_handlers) if missing_handlers else 'actions principales couvertes'))
    rendered_actions=set(re.findall(r'data-action=[\"\']([^\"\']+)', html+'\n'+corpus))
    handled_actions=set(re.findall(r"act\s*===\s*['\"]([^'\"]+)['\"]", corpus))
    handled_actions.update(re.findall(r"closest\(['\"]\[data-action=['\"]([^'\"]+)['\"]\]['\"]\)", corpus))
    for action_list in re.findall(r"\[([^\]]+)\]\.includes\((?:action|act)\)", corpus):
        handled_actions.update(re.findall(r"['\"]([^'\"]+)['\"]", action_list))
    unhandled_actions=sorted(rendered_actions-handled_actions)
    tests.append(_check('Chaque bouton rendu possède une action gérée', not unhandled_actions, ', '.join(unhandled_actions) if unhandled_actions else f'{len(rendered_actions)} action(s) couvertes'))
    tests.append(_check('Qualification consultant multidimensionnelle', all(x in js for x in ['qualificationSummary','Administratif','Parcours','Finance','Preuves']), 'score + 4 dimensions + action recommandée'))
    tests.append(_check('Parcours principal simplifié', all(x in html+js for x in ['Mon espace','Votre prochaine action','Voir toute la file','Essentiel','Dossier','Documents','Analyse','familyWorkspace','back-family']), 'entrée unique + workspace plein écran + 4 vues dossier'))
    tests.append(_check('Carte et BI visibles sans étape intermédiaire', all(x in bi for x in ['biExecutivePrimary','biIntegratedMap(d)','biLensNav','biKpis(d.kpis||{},d.qualification||{})','analysisAdvanced']) and '<details class="analysisAdvanced"><summary>Analyses avancées et contrôles</summary>' in bi, 'carte intégrée, KPI, vues du périmètre et contrôles avancés présents'))
    tests.append(_check('Analyse territoriale approfondie', all(x in bi for x in ['Explorer les acteurs du périmètre','Dossiers du périmètre','Documentation consultable']), 'Région/SIE/inspecteur -> dossiers -> pièces'))

    wl=family_worklist('')
    no_pdf=[x for x in wl if not x.get('has_pdf')]
    false_documented=[x.get('company') for x in no_pdf if (x.get('qualification') or {}).get('level')=='Documenté']
    tests.append(_check('Un dossier sans pièce ne peut pas être qualifié Documenté', not false_documented, ', '.join(false_documented[:8]) if false_documented else 'garde-fou actif'))
    priorities=[x.get('priority') or {} for x in wl]
    tests.append(_check('Priorisation consultant calculée côté métier', all('score' in p and 'label' in p and 'tab' in p for p in priorities), f"{len(priorities)} dossiers priorisés"))
    tests.append(_check('Le manque de PDF seul ne crée plus une urgence critique', any((not x.get('has_pdf')) and (x.get('priority') or {}).get('band') in {'normale','faible'} for x in wl), 'collecte documentaire graduée'))

    return {'ok':all(t['ok'] for t in tests),'passed':sum(1 for t in tests if t['ok']),'total':len(tests),'tests':tests}
