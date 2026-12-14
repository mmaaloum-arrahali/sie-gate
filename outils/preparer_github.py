"""Inventaire local des fichiers du premier transfert, depuis la racine Git."""
from __future__ import annotations

import json
import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "docs/audit-validation/preparation-github.json"


def paths(*args):
    result = subprocess.check_output(["git", "-c", "core.safecrlf=false", *args, "-z"], cwd=ROOT)
    return sorted(name.decode("utf-8") for name in result.split(b"\0") if name)


def main():
    indexed = set(paths("ls-files", "--cached"))
    ignored_index = paths("ls-files", "--cached", "--ignored", "--exclude-standard")
    added = paths("ls-files", "--others", "--exclude-standard")
    modified = paths("diff", "--name-only")
    candidates = sorted((indexed | set(added)) - set(ignored_index))
    # Record file names only. A match is a review item, not a confidentiality verdict.
    family_id = re.compile(rb"\bFAM_[0-9a-fA-F]{8,}\b")
    database = ROOT / "data/ipbox.db"
    company_names = set()
    if database.is_file():
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as con:
            if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='case_families'").fetchone():
                company_names = {value.strip().casefold() for (value,) in con.execute(
                    "SELECT company_display FROM case_families WHERE length(trim(company_display)) >= 5")}
    references, named_files = [], []
    for name in candidates:
        path = ROOT / name
        if not path.is_file():
            continue
        data = path.read_bytes()
        if family_id.search(data):
            references.append(name)
        if company_names and b"\0" not in data:
            content = data.decode("utf-8", errors="replace").casefold()
            if any(company in content for company in company_names):
                named_files.append(name)
    report = {
        "candidats": candidates,
        "ignores_deja_indexes": ignored_index,
        "ecarts_avec_index": modified,
        "non_suivis": added,
        "fichiers_avec_identifiants_de_famille_a_relire": references,
        "libelles_de_societe_recherches": len(company_names),
        "fichiers_avec_libelles_de_societe_a_relire": named_files,
    }
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(candidates)} fichiers candidats, {len(ignored_index)} exclus déjà indexés, "
          f"{len(modified)} écarts avec l'index, {len(added)} non suivis.")
    print(f"{len(references)} fichiers avec identifiants de famille, {len(named_files)} avec correspondances de noms. Inventaire : {REPORT.relative_to(ROOT)}")
    return int(bool(ignored_index))


if __name__ == "__main__":
    raise SystemExit(main())
