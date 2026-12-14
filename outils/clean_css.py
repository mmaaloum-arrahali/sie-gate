#!/usr/bin/env python3
"""Supprime du CSS source les déclarations **entièrement masquées** par une règle ultérieure, sans changer le rendu.

    python outils/clean_css.py            # rapport seul
    python outils/clean_css.py --apply    # réécrit frontend/css/*.css puis relancer python outils/build_front.py

Règle de sûreté (la seule appliquée) : une déclaration ``prop:valeur`` d'une règle est supprimée si une règle **postérieure**, de **même
sélecteur exact** et de **même contexte** (même @media/@supports), déclare la **même propriété** avec une importance supérieure ou égale.
Pour un même élément, cette règle ultérieure l'emporte toujours (même spécificité, ordre postérieur) : l'ancienne valeur n'est jamais appliquée.
On ne touche pas : aux doublons *dans une même règle* (replis de navigateurs), aux sélecteurs différents même proches, aux @keyframes / @font-face,
ni aux raccourcis (``margin`` vs ``margin-top``), jugés trop subtils.
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSS_DIR = ROOT / "frontend" / "css"
SKIP_AT = ("@keyframes", "@-webkit-keyframes", "@font-face", "@layer", "@property", "@import", "@charset")


def scan(text: str):
    """Découpe en éléments de premier niveau [(début, fin, prélude, corps)] ; le corps est conservé tel quel."""
    items, i, n = [], 0, len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        if text.startswith("/*", i):
            j = text.find("*/", i + 2)
            i = n if j < 0 else j + 2
            continue
        start, depth, j, prelude_end, quote = i, 0, i, None, None
        while j < n:
            c = text[j]
            if quote:
                if c == "\\":
                    j += 1
                elif c == quote:
                    quote = None
            elif c in "\"'":
                quote = c
            elif text.startswith("/*", j):
                j = text.find("*/", j + 2)
                j = n if j < 0 else j + 1
            elif c == "{":
                if depth == 0:
                    prelude_end = j
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    j += 1
                    break
            elif c == ";" and depth == 0:
                j += 1
                break
            j += 1
        prelude = text[start:prelude_end].strip() if prelude_end is not None else text[start:j].strip()
        body = text[prelude_end + 1:j - 1] if prelude_end is not None and text[j - 1] == "}" else ""
        items.append((start, j, prelude, body))
        i = j
    return items


def declarations(body: str):
    out, buf, depth, quote = [], [], 0, None
    for c in body:
        if quote:
            buf.append(c)
            if c == quote:
                quote = None
            continue
        if c in "\"'":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
        if c == ";" and depth == 0:
            out.append("".join(buf)); buf = []
        else:
            buf.append(c)
    if "".join(buf).strip():
        out.append("".join(buf))
    result = []
    for d in out:
        if ":" not in d:
            result.append((None, d.strip(), False))
            continue
        prop, value = d.split(":", 1)
        value = value.strip()
        important = bool(re.search(r"!\s*important\s*$", value, re.I))
        result.append((prop.strip().lower(), d.strip(), important))
    return result


def flatten(file_text: str, file_name: str):
    """[(contexte, sélecteur, [(prop, texte, important)], (début, fin), (début_corps, fin_corps) | None, fichier)] dans l'ordre du fichier."""
    rules = []
    for start, end, prelude, body in scan(file_text):
        if prelude.startswith("@"):
            if prelude.lower().startswith(SKIP_AT) or not prelude.lower().startswith(("@media", "@supports")):
                continue
            offset = file_text.find("{", start) + 1
            for s2, e2, p2, b2 in scan(body):
                if p2.startswith("@"):
                    continue
                rules.append((" ".join(prelude.split()), " ".join(p2.split()), declarations(b2), (offset + s2, offset + e2), file_name))
        elif body.strip() or "{" in file_text[start:end]:
            rules.append(("", " ".join(prelude.split()), declarations(body), (start, end), file_name))
    return rules


def render(selector: str, decls) -> str:
    return selector + "{" + ";".join(d[1] for d in decls) + "}"


def main(argv):
    apply = "--apply" in argv
    props_out = argv[argv.index("--props-out") + 1] if "--props-out" in argv else ""
    names = json.loads((ROOT / "frontend" / "manifest.json").read_text(encoding="utf-8"))["css"]
    texts = {n: (CSS_DIR / n).read_text(encoding="utf-8") for n in names}
    flat = []
    for n in names:
        flat += flatten(texts[n], n)
    later = defaultdict(lambda: defaultdict(lambda: -1))  # (contexte, sélecteur) -> prop -> importance max des règles postérieures
    dead = defaultdict(list)                              # indice de règle -> propriétés mortes
    for index in range(len(flat) - 1, -1, -1):
        context, selector, decls, span, fname = flat[index]
        key = (context, selector)
        for pos, (prop, _text, important) in enumerate(decls):
            if prop and later[key][prop] >= int(important):
                dead[index].append(pos)
        for prop, _text, important in decls:
            if prop:
                later[key][prop] = max(later[key][prop], int(important))
    total_removed = sum(len(v) for v in dead.values())
    by_file = defaultdict(lambda: [0, 0])
    edits = defaultdict(list)
    for index, positions in dead.items():
        context, selector, decls, span, fname = flat[index]
        kept = [d for pos, d in enumerate(decls) if pos not in set(positions)]
        old_len = span[1] - span[0]
        new_text = render(selector, kept) if kept else ""
        by_file[fname][0] += len(positions)
        by_file[fname][1] += max(0, old_len - len(new_text))
        edits[fname].append((span[0], span[1], new_text))
    if props_out:
        Path(props_out).write_text(json.dumps(sorted({flat[i][2][pos][0] for i, v in dead.items() for pos in v})), encoding="utf-8")
    print(f"{len(flat)} règles analysées ; {total_removed} déclaration(s) masquée(s) par une règle ultérieure de même sélecteur")
    for fname, (count, saved) in sorted(by_file.items(), key=lambda x: -x[1][1]):
        print(f"  {fname:34s} {count:4d} déclaration(s) · ~{saved / 1024:.1f} Ko")
    print(f"  gain estimé ≈ {sum(v[1] for v in by_file.values()) / 1024:.1f} Ko")
    if apply:
        for fname, spans in edits.items():
            text = texts[fname]
            for start, end, new in sorted(spans, reverse=True):
                text = text[:start] + new + text[end:]
            (CSS_DIR / fname).write_text(text, encoding="utf-8")
        print("Fichiers réécrits. Relancer : python outils/build_front.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
