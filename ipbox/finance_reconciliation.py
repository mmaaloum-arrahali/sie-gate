"""Rapprochement des montants des pièces curatées avec le suivi financier, et mise à niveau du statut par exercice.

Règles (aucune ne remplace un montant existant sans preuve) :

* **Combler** : un montant explicite d'une pièce curatée (« 114 300 € (2021) ») absent du suivi (ligne manquante ou réclamé = 0, c'est-à-dire inconnu)
  est ajouté, avec un statut prudent (« en cours », issue de la pièce) et sa provenance. C'est la seule écriture de montant faite automatiquement.
* **Signaler** : un montant différent déjà présent dans le suivi n'est jamais écrasé ; il devient un *conflit* à arbitrer.
  Idem pour un montant que le suivi porte sur un autre exercice que la pièce (*année à vérifier*) ou une pièce dont l'exercice n'est pas précisé (*année à préciser*).
* **Corriger un chiffre établi par un document** : table ``DOCUMENTED_CORRECTIONS`` ; appliquée seulement si la ligne contient exactement l'ancienne valeur
  connue (donc jamais sur une valeur saisie ou corrigée par un humain).
* **Statut par exercice** : l'étape affichée d'une ligne financière est remise au niveau de la source la plus avancée qui couvre le même exercice.

Chaque écriture est consignée dans ``corpus_normalization_log``. Les propositions restent visibles dans ``finance_reconciliation``.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict

from .canonical import year_tokens

TAG_PIECE = "from_curated_piece"
TAG_CEILING = "amount_ceiling"
TAG_STAGE = "stage_from_most_advanced_source"

AMOUNT = r"(\d{1,3}(?:[\u00a0\u202f ]\d{3})+|\d+)"
PAIR = re.compile(AMOUNT + r"\s*€\s*\(\s*(20\d{2})\s*\)")
ANY_AMOUNT = re.compile(AMOUNT + r"\s*€")
CLAIM_WORDS = re.compile(r"d[ée]gr[èe]vement|restitution|d[ée]charge|demand[ée]", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS finance_reconciliation(
  id INTEGER PRIMARY KEY AUTOINCREMENT, family_id TEXT NOT NULL, fiscal_year TEXT, kind TEXT NOT NULL,
  piece_amount REAL, tracker_amount REAL, case_id TEXT, note TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_finance_reconciliation_family ON finance_reconciliation(family_id);
"""

# Chiffres établis par un document, avec le motif de la correction. « expect » = valeur exacte actuellement enregistrée.
DOCUMENTED_CORRECTIONS = [
    {"case_id": "MACOMPTA_2026_TA", "year": "2020",
     "expect": {"is_gain_claimed": 88690.0, "is_gain_accepted": 88690.0},
     "set": {"is_gain_claimed": 87750.0, "is_gain_accepted": 87750.0},
     "note": ("Plafond de recevabilité : la réclamation préalable limitait la décharge 2020 à 87 750 € (jugement TA Poitiers du 17/03/2026, sur la recevabilité). "
              "Décharge prononcée « à concurrence du montant résultant de l’application du taux de 10 % » : montant définitif à calculer par l’administration.")},
    {"case_id": "MACOMPTA_2026_TA", "year": "2021",
     "expect": {"is_gain_accepted": 147567.0}, "set": {},
     "note": ("Plafond = montant demandé. Décharge prononcée « à concurrence du montant résultant de l’application du taux de 10 % » (jugement TA Poitiers du 17/03/2026) : "
              "montant définitif à calculer par l’administration.")},
]

# Ordre d'avancement d'une procédure (même vocabulaire que source_records.stage_code et que les étapes financières).
STAGE_RANK = {
    "suivi": 0, "non_qualifie": 0,
    "instruction": 1, "rpc_instruction": 1, "rpc_deposee": 1, "rpc_filed": 1, "rescrit_instruction": 1,
    "dic_en_cours": 2, "dic_exchange": 2, "dic_response": 2, "cf_request": 2, "controle_en_cours": 2, "cf_observations": 2,
    "cf_rh1": 3, "cf_rh2": 3, "proposition_rectification": 3, "recours_hierarchique": 3, "rejet_rpc": 3,
    "ta_registration": 4, "ta_memoir": 4, "ta_contentieux": 4,
    "clos_accepte": 5, "caa_filing": 5, "decision": 5, "jugement_ta": 5,
}


def _number(text: str) -> float:
    return float(re.sub(r"\D", "", text))


def piece_amounts(case: dict):
    """(montants par exercice, montant sans exercice exploitable) lus dans le texte d'une pièce curatée."""
    text = case.get("amounts") or ""
    pairs = [(year, _number(amount)) for amount, year in PAIR.findall(text)]
    if pairs:
        return pairs, None
    if CLAIM_WORDS.search(text):
        amounts = ANY_AMOUNT.findall(text)
        if len(amounts) == 1:
            years = year_tokens(case.get("fiscal_years") or "")
            if len(years) == 1:
                return [(years[0], _number(amounts[0]))], None
            return [], _number(amounts[0])
    return [], None


def _log(con, action, family_id, before, after):
    con.execute("INSERT INTO corpus_normalization_log(action,event_id,family_id,before_json,after_json) VALUES(?,?,?,?,?)",
                (action, None, family_id, json.dumps(before, ensure_ascii=False), json.dumps(after, ensure_ascii=False)))


def _tags(value) -> list:
    return [t for t in str(value or "").split("|") if t]


def apply_documented_corrections(con) -> int:
    applied = 0
    for fix in DOCUMENTED_CORRECTIONS:
        case = con.execute("SELECT family_id FROM cases WHERE id=?", (fix["case_id"],)).fetchone()
        if not case:
            continue
        line = con.execute("SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?", (case["family_id"], fix["year"])).fetchone()
        if not line or TAG_CEILING in _tags(line["characteristics"]):
            continue
        if any(abs(float(line[column] or 0) - value) > 0.5 for column, value in fix["expect"].items()):
            continue  # valeur déjà modifiée (par un humain ou une autre règle) : on n'y touche pas
        before = {c: line[c] for c in (*fix["expect"], "amount_note", "characteristics")}
        assignments = {**fix["set"], "amount_note": fix["note"], "characteristics": "|".join([*_tags(line["characteristics"]), TAG_CEILING])}
        con.execute("UPDATE case_year_financials SET " + ",".join(f"{c}=?" for c in assignments) + ",updated_at=CURRENT_TIMESTAMP WHERE id=?",
                    (*assignments.values(), line["id"]))
        _log(con, "montant_corrige_document", case["family_id"], {"fiscal_year": fix["year"], **before}, {"fiscal_year": fix["year"], **assignments})
        applied += 1
    return applied


def reconcile(con) -> dict:
    """Rapproche les pièces curatées du suivi. Écrit uniquement les montants manquants ; le reste est signalé."""
    con.executescript(SCHEMA)
    con.execute("DELETE FROM finance_reconciliation")
    stats = {"matched": 0, "filled": 0, "conflicts": 0, "to_verify": 0, "unresolved": 0}
    cases = [dict(r) for r in con.execute(
        "SELECT id,family_id,company,fiscal_years,amounts,outcome FROM cases WHERE family_id IS NOT NULL AND COALESCE(amounts,'')<>'' ORDER BY id")]

    def propose(case, year, kind, piece, tracker, note):
        con.execute("INSERT INTO finance_reconciliation(family_id,fiscal_year,kind,piece_amount,tracker_amount,case_id,note) VALUES(?,?,?,?,?,?,?)",
                    (case["family_id"], year, kind, piece, tracker, case["id"], note))

    for case in cases:
        pairs, loose = piece_amounts(case)
        fid = case["family_id"]
        if loose is not None:
            stats["unresolved"] += 1
            propose(case, "", "annee_a_preciser", loose, None, "Montant explicite dans la pièce, exercice non précisé : à rattacher à un exercice avant tout calcul.")
        years_in_piece = {y for y, _ in pairs}
        for year, amount in pairs:
            line = con.execute("SELECT * FROM case_year_financials WHERE family_id=? AND fiscal_year=?", (fid, year)).fetchone()
            current = float(line["is_gain_claimed"] or 0) if line else 0.0
            if line and TAG_CEILING in _tags(line["characteristics"]):
                stats["matched"] += 1
                continue
            if line and TAG_PIECE in _tags(line["characteristics"]) and abs(current - amount) < 1:
                stats["filled"] += 1
                propose(case, year, "comble", amount, current, "Montant ajouté depuis la pièce curatée (statut prudent « en cours »).")
            elif current == 0:
                if not line:
                    con.execute("INSERT INTO case_year_financials(family_id,fiscal_year,source_type,source_quality,source_label,confidence) VALUES(?,?,?,?,?,?)",
                                (fid, year, "document_curated", "document_curated", case["id"], 0.8))
                note = f"Montant explicite de la pièce curatée {case['id']} ; statut prudent à confirmer."
                before = dict(line) if line else {}
                con.execute("""UPDATE case_year_financials SET is_gain_claimed=?,
                    is_gain_at_risk=CASE WHEN COALESCE(is_gain_at_risk,0)=0 THEN ? ELSE is_gain_at_risk END,
                    issue_outcome=CASE WHEN COALESCE(issue_outcome,'') IN ('','non_qualifie') THEN ? ELSE issue_outcome END,
                    financial_status=CASE WHEN COALESCE(financial_status,'') IN ('','non_qualifie') THEN 'en_cours' ELSE financial_status END,
                    amount_note=CASE WHEN COALESCE(amount_note,'')='' THEN ? ELSE amount_note END, source_case_id=?, characteristics=?, updated_at=CURRENT_TIMESTAMP
                    WHERE family_id=? AND fiscal_year=?""",
                            (amount, amount, case.get("outcome") or "non_qualifie", note, case["id"],
                             "|".join([*_tags(line["characteristics"] if line else ""), TAG_PIECE]), fid, year))
                created = con.execute("SELECT id FROM case_year_financials WHERE family_id=? AND fiscal_year=?", (fid, year)).fetchone()
                con.execute("INSERT INTO financial_sources(financial_id,source_type,source_label,source_case_id,amount,amount_kind,outcome,notes,confidence) VALUES(?,?,?,?,?,?,?,?,?)",
                            (created["id"], "document_curated", case["id"], case["id"], amount, "is_gain_claimed", case.get("outcome") or "", note, 0.8))
                _log(con, "montant_comble_depuis_piece", fid, {"fiscal_year": year, "is_gain_claimed": before.get("is_gain_claimed")}, {"fiscal_year": year, "is_gain_claimed": amount, "case_id": case["id"]})
                stats["filled"] += 1
                propose(case, year, "comble", amount, 0.0, "Montant ajouté depuis la pièce curatée (statut prudent « en cours »).")
            elif abs(current - amount) < 1:
                stats["matched"] += 1
            else:
                stats["conflicts"] += 1
                propose(case, year, "conflit", amount, current, "La pièce et le suivi donnent deux montants différents pour cet exercice : arbitrage humain (rien n'est écrasé).")
        # un montant de la pièce que le suivi porte sur un autre exercice
        for line in con.execute("SELECT fiscal_year,is_gain_claimed,characteristics FROM case_year_financials WHERE family_id=?", (fid,)).fetchall():
            if line["fiscal_year"] in years_in_piece or TAG_CEILING in _tags(line["characteristics"]):
                continue
            for year, amount in pairs:
                if float(line["is_gain_claimed"] or 0) and abs(float(line["is_gain_claimed"]) - amount) < 1:
                    stats["to_verify"] += 1
                    propose(case, line["fiscal_year"], "annee_a_verifier", amount, float(line["is_gain_claimed"]),
                            f"Le suivi porte ce montant sur {line['fiscal_year']}, la pièce sur {year} : vérifier l'exercice.")
    return stats


def sync_stages(con) -> int:
    """Remet l'étape affichée de chaque ligne financière au niveau de la source la plus avancée couvrant le même exercice."""
    by_family = defaultdict(list)
    for r in con.execute("SELECT family_id,fiscal_years,stage_code FROM source_records WHERE is_current=1 AND COALESCE(stage_code,'')<>''"):
        by_family[r["family_id"]].append((set(year_tokens(r["fiscal_years"])), r["stage_code"]))
    updated = 0
    for line in con.execute("SELECT id,family_id,fiscal_year,current_stage,characteristics FROM case_year_financials").fetchall():
        candidates = [(STAGE_RANK[stage], stage) for years, stage in by_family.get(line["family_id"], []) if line["fiscal_year"] in years and stage in STAGE_RANK]
        if not candidates:
            continue
        best_rank, best_stage = max(candidates)
        current_rank = STAGE_RANK.get(line["current_stage"] or "", -1)
        if best_rank > current_rank:
            tags = _tags(line["characteristics"])
            if TAG_STAGE not in tags:
                tags.append(TAG_STAGE)
            con.execute("UPDATE case_year_financials SET current_stage=?,characteristics=?,updated_at=CURRENT_TIMESTAMP WHERE id=?", (best_stage, "|".join(tags), line["id"]))
            _log(con, "etape_remise_a_niveau", line["family_id"], {"fiscal_year": line["fiscal_year"], "current_stage": line["current_stage"]},
                 {"fiscal_year": line["fiscal_year"], "current_stage": best_stage})
            updated += 1
    return updated


def status_conflicts(con) -> tuple[int, int]:
    """(exercices avec statuts contradictoires, exercices couverts par au moins deux sources)."""
    outcomes = defaultdict(list)
    for r in con.execute("SELECT family_id,fiscal_years,issue_outcome FROM source_records WHERE is_current=1"):
        for year in year_tokens(r["fiscal_years"]):
            outcomes[(r["family_id"], year)].append(r["issue_outcome"] or "")
    multi = {k: set(v) for k, v in outcomes.items() if len(v) >= 2}
    conflicts = sum(1 for v in multi.values() if "favorable" in v and v & {"contentieux", "en_cours", "defavorable"})
    return conflicts, len(multi)
