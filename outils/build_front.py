"""Construit le front servi à partir des sources de frontend/.

    python outils/build_front.py            # (re)génère static/
    python outils/build_front.py --check    # échoue si static/ n'est pas à jour (utilisé par les tests)

Entrées  : frontend/manifest.json (ordre des fichiers), frontend/css/*.css, frontend/js/*.js, frontend/index.template.html
Sorties  : static/ipbox.bundle.css, static/ipbox.bundle.js, static/index.html (URL avec empreinte SHA-256)

Les fichiers JS sont des scripts classiques qui partagent le même espace global ; ils sont donc concaténés dans
l'ordre du manifeste, séparés par « ; » (jamais d'effet d'ASI entre deux fichiers). Aucune minification : le bundle
reste lisible dans les outils du navigateur, chaque fichier source y est annoncé par une bannière.
"""
from __future__ import annotations
import ast, json, re, shutil, subprocess, sys
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONT, STATIC = ROOT / "frontend", ROOT / "static"
HEADER = "/* {kind} IPBox — GÉNÉRÉ par outils/build_front.py. Ne pas modifier : éditer frontend/{src} puis relancer le build. */\n"


def read_manifest() -> dict:
    manifest = json.loads((FRONT / "manifest.json").read_text(encoding="utf-8"))
    problems = []
    for kind, folder in (("css", "css"), ("js", "js")):
        listed = manifest[kind]
        if len(listed) != len(set(listed)):
            problems.append(f"doublon dans le manifeste ({kind})")
        for name in listed:
            if not (FRONT / folder / name).is_file():
                problems.append(f"fichier listé mais absent : frontend/{folder}/{name}")
        orphans = sorted(p.name for p in (FRONT / folder).glob(f"*.{kind}") if p.name not in listed)
        if orphans:
            problems.append(f"fichier(s) non listé(s) dans le manifeste ({kind}) : {', '.join(orphans)}")
    if problems:
        raise SystemExit("Manifeste invalide :\n - " + "\n - ".join(problems))
    return manifest


def bundle(kind: str, names: list[str]) -> str:
    parts = [HEADER.format(kind="Feuille de style" if kind == "css" else "Script", src=f"{kind}/")]
    for name in names:
        text = (FRONT / kind / name).read_text(encoding="utf-8").rstrip() + "\n"
        banner = f"/* ===== {kind}/{name} ===== */"
        parts.append(f"\n{banner}\n{text}" + (";\n" if kind == "js" else ""))
    return "".join(parts)


def digest(text: str) -> str:
    return sha256(text.encode("utf-8")).hexdigest()[:12]


def render() -> dict[str, str]:
    manifest = read_manifest()
    css, js = bundle("css", manifest["css"]), bundle("js", manifest["js"])
    regions = next(ast.literal_eval(node.value) for node in ast.parse((ROOT / 'ipbox/geo.py').read_text(encoding='utf-8')).body
                   if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == 'REGIONS' for target in node.targets))
    references = {'regions': regions, 'activities': {version: json.loads((ROOT / 'seed' / ('naf_' + version + '.json')).read_text(encoding='utf-8'))
                                                    for version in ('NAFRev2', 'NAF2025')}}
    js = 'window.SIEGateReferenceData=' + json.dumps(references, ensure_ascii=False, separators=(',', ':')) + ';\n' + js
    template = (FRONT / "index.template.html").read_text(encoding="utf-8")
    html = template.replace("{{CSS}}", f'<link rel="stylesheet" href="/ipbox.bundle.css?v={digest(css)}">')
    html = html.replace("{{JS}}", f'<script src="/ipbox.bundle.js?v={digest(js)}"></script>')
    if "{{" in html:
        raise SystemExit("Gabarit d'index : marqueur non remplacé")
    return {"ipbox.bundle.css": css, "ipbox.bundle.js": js, "index.html": html}


def syntax_check(js: str) -> str:
    node = shutil.which("node")
    if not node:
        return "non vérifiée (Node.js absent)"
    result = subprocess.run([node, "--check", "-"], input=js, capture_output=True,
                            text=True, encoding="utf-8", timeout=60)
    if result.returncode != 0:
        raise SystemExit("Erreur de syntaxe dans le bundle JS :\n" + result.stderr[:800])
    return "valide"


def main(argv: list[str]) -> int:
    outputs = render()
    if "--check" in argv:
        stale = [n for n, text in outputs.items() if not (STATIC / n).is_file() or (STATIC / n).read_text(encoding="utf-8") != text]
        if stale:
            print("static/ n'est pas à jour :", ", ".join(stale), "→ lancer python outils/build_front.py")
            return 1
        print("static/ est à jour.")
        return 0
    STATIC.mkdir(exist_ok=True)
    syntax = syntax_check(outputs["ipbox.bundle.js"])
    for name, text in outputs.items():
        (STATIC / name).write_text(text, encoding="utf-8")
    print(f"CSS : {len(read_manifest()['css'])} fichiers → ipbox.bundle.css ({len(outputs['ipbox.bundle.css'])//1024} Ko)")
    print(f"JS  : {len(read_manifest()['js'])} fichiers → ipbox.bundle.js ({len(outputs['ipbox.bundle.js'])//1024} Ko) — syntaxe {syntax}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
