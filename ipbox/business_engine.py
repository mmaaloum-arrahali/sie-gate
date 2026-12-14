from __future__ import annotations

"""IP BOX business-state engine.

This module deliberately separates four notions that must never be collapsed:
1. procedural stage (what document / round are we looking at?),
2. administrative stance (what is the administration saying *at this stage*?),
3. definitive IP BOX outcome (has a decision actually been made?),
4. family trajectory (can a prior acceptance coexist with a later audit/redressment?).

The functions are pure and deterministic so they can be regression-tested without
reading SQLite.  They do not decide tax law; they classify the documentary state
and expose guardrails for human review.
"""

import re
import unicodedata
from collections import Counter
from typing import Any, Dict, Iterable, List


def _ascii(value: Any) -> str:
    s = unicodedata.normalize("NFKD", str(value or ""))
    s = "".join(ch for ch in s if not unicodedata.combining(ch)).lower()
    s = s.replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


STAGE_META: Dict[str, Dict[str, Any]] = {
    "dic_received": {"procedure": "dic_reclamation", "finality": "procedural", "lifecycle": "en_cours", "label": "DIC reçue"},
    "dic_response": {"procedure": "dic_reclamation", "finality": "submission", "lifecycle": "en_cours", "label": "Réponse DIC"},
    "instruction": {"procedure": "dic_reclamation", "finality": "procedural", "lifecycle": "en_cours", "label": "Instruction / échanges"},
    "proposed_rejection": {"procedure": "dic_reclamation", "finality": "provisional_administration", "lifecycle": "en_cours", "label": "Projet de rejet"},
    "proposed_rejection_response": {"procedure": "dic_reclamation", "finality": "submission", "lifecycle": "en_cours", "label": "Réponse au projet de rejet"},
    "decision": {"procedure": "dic_reclamation", "finality": "decision", "lifecycle": "decision", "label": "Décision"},
    "administrative_recourse": {"procedure": "dic_reclamation", "finality": "procedural", "lifecycle": "en_cours", "label": "Recours administratif"},
    "audit_start": {"procedure": "controle_fiscal", "finality": "procedural", "lifecycle": "en_cours", "label": "Engagement du contrôle"},
    "requests": {"procedure": "controle_fiscal", "finality": "procedural", "lifecycle": "en_cours", "label": "Demandes / échanges"},
    "proposal": {"procedure": "controle_fiscal", "finality": "provisional_administration", "lifecycle": "en_cours", "label": "Proposition de rectification"},
    "taxpayer_observations": {"procedure": "controle_fiscal", "finality": "submission", "lifecycle": "en_cours", "label": "Observations contribuable"},
    "admin_response": {"procedure": "controle_fiscal", "finality": "provisional_administration", "lifecycle": "en_cours", "label": "Réponse administration"},
    "precollection_recourse": {"procedure": "controle_fiscal", "finality": "procedural", "lifecycle": "en_cours", "label": "Recours avant recouvrement"},
    "control_decision": {"procedure": "controle_fiscal", "finality": "decision", "lifecycle": "decision", "label": "Position finale du contrôle"},
    "control_closed_no_adjustment": {"procedure": "controle_fiscal", "finality": "decision", "lifecycle": "decision", "label": "Contrôle clos sans rectification"},
    "collection": {"procedure": "controle_fiscal", "finality": "enforcement", "lifecycle": "decision", "label": "Mise en recouvrement / dégrèvement"},
    "claim": {"procedure": "reclamation_contentieuse", "finality": "submission", "lifecycle": "en_cours", "label": "Réclamation contentieuse"},
    "claim_decision": {"procedure": "reclamation_contentieuse", "finality": "decision", "lifecycle": "decision", "label": "Décision sur réclamation"},
    "ta": {"procedure": "contentieux", "finality": "procedural", "lifecycle": "contentieux", "label": "Tribunal administratif"},
    "saisine_ta_office": {"procedure": "contentieux", "finality": "procedural", "lifecycle": "contentieux", "label": "Saisine d'office du TA"},
    "memoirs": {"procedure": "contentieux", "finality": "procedural", "lifecycle": "contentieux", "label": "Mémoires / instruction TA"},
    "judgment": {"procedure": "contentieux", "finality": "judgment", "lifecycle": "decision", "label": "Jugement TA"},
    "caa": {"procedure": "contentieux", "finality": "procedural", "lifecycle": "contentieux", "label": "Cour administrative d'appel"},
    "ce": {"procedure": "contentieux", "finality": "procedural", "lifecycle": "contentieux", "label": "Conseil d'État"},
    "execution": {"procedure": "execution", "finality": "enforcement", "lifecycle": "decision", "label": "Exécution / remboursement"},
    "extension_request": {"procedure": "procedural", "finality": "procedural", "lifecycle": "en_cours", "label": "Demande de prorogation"},
    "extension_accepted": {"procedure": "procedural", "finality": "procedural", "lifecycle": "en_cours", "label": "Prorogation accordée"},
    "non_qualifie": {"procedure": "non_qualifie", "finality": "unknown", "lifecycle": "non_qualifie", "label": "À qualifier"},
}

PROVISIONAL_STAGES = {k for k, v in STAGE_META.items() if v["finality"] in {"provisional_administration", "submission", "procedural"}}
DECISIVE_STAGES = {k for k, v in STAGE_META.items() if v["finality"] in {"decision", "judgment", "enforcement"}}

POS = ("accept", "admission", "degrev", "rembours", "fait droit", "decharg", "abandon des rectifications", "sans rectification")
NEG = ("rejet", "refus", "rectification maintenue", "maintien des rectifications", "mise en recouvrement", "non eligible")
PART = ("partiel", "en partie")


def issue_outcome(issues: Iterable[Dict[str, Any]], code: str = "IP_BOX") -> str:
    for issue in issues or []:
        if str(issue.get("issue_code") or "").upper() == code.upper():
            out = str(issue.get("outcome") or "non_qualifie").strip().lower()
            if out in {"favorable", "favorable_partiel", "defavorable", "non_qualifie"}:
                return out
    return "non_qualifie"


def infer_stance(text: str, arguments: Iterable[Dict[str, Any]] = ()) -> str:
    admin = [a for a in (arguments or []) if str(a.get("actor") or "").lower().startswith("administr")]
    if admin:
        counts = Counter(str(a.get("stance") or "argument") for a in admin)
        if counts.get("défavorable", 0) > counts.get("favorable", 0):
            return "defavorable"
        if counts.get("favorable", 0) > counts.get("défavorable", 0):
            return "favorable"
    low = _ascii(text)
    p = sum(low.count(k) for k in POS)
    n = sum(low.count(k) for k in NEG)
    # Un même document peut rappeler un rejet antérieur puis une admission ultérieure.
    # Sans issue structurée, la coexistence de marqueurs positifs et négatifs reste ambiguë.
    if p and n:
        return "non_qualifie"
    if n > 0:
        return "defavorable"
    if p > 0:
        return "favorable_partiel" if any(k in low for k in PART) else "favorable"
    return "non_qualifie"


def classify_document_state(stage_code: str, issues: Iterable[Dict[str, Any]] = (), *, text: str = "", arguments: Iterable[Dict[str, Any]] = ()) -> Dict[str, Any]:
    stage = str(stage_code or "non_qualifie").strip().lower()
    meta = STAGE_META.get(stage, STAGE_META["non_qualifie"])
    explicit = issue_outcome(issues)
    stance = infer_stance(text, arguments)
    finality = meta["finality"]
    guardrails: List[str] = []

    # A taxpayer submission or a procedural act can contain very assertive words,
    # but those words do not constitute an administrative/judicial outcome.
    if finality in {"submission", "procedural"}:
        final = "non_qualifie"
        lifecycle = "contentieux" if meta["lifecycle"] == "contentieux" else "en_cours"
        if explicit != "non_qualifie":
            guardrails.append("Issue de fond neutralisée : document procédural / position du contribuable, à ne pas assimiler à une décision.")
    elif finality == "provisional_administration":
        final = "non_qualifie"
        lifecycle = "en_cours"
        if explicit != "non_qualifie" or stance != "non_qualifie":
            guardrails.append("Position administrative provisoire : ne pas comptabiliser comme issue définitive tant qu'aucune décision/recouvrement n'est documenté.")
    else:
        final = explicit
        if final == "non_qualifie":
            # Only decisive acts may use the wording of the document as a fallback.
            final = stance
        lifecycle = "cloture" if final in {"favorable", "favorable_partiel", "defavorable"} else ("contentieux" if meta["procedure"] == "contentieux" else "en_cours")

    # Explicit procedural special cases.
    if stage == "control_closed_no_adjustment":
        final, lifecycle = "favorable", "cloture"
    if stage == "extension_accepted":
        final, lifecycle = "non_qualifie", "en_cours"
        guardrails.append("Prorogation acceptée = délai accordé, pas acceptation IP BOX.")
    if stage in {"ta", "saisine_ta_office", "memoirs", "caa", "ce"}:
        final, lifecycle = "non_qualifie", "contentieux"
        guardrails.append("Présence d'un contentieux sans jugement : aucune issue IP BOX définitive n'est déduite.")

    administrative_position = "non_qualifie"
    if finality == "provisional_administration":
        administrative_position = stance if stance != "non_qualifie" else explicit
    elif finality in {"decision", "judgment", "enforcement"}:
        administrative_position = final

    return {
        "stage_code": stage,
        "stage_label": meta["label"],
        "procedure_type": meta["procedure"],
        "finality": finality,
        "lifecycle": lifecycle,
        "administrative_position": administrative_position,
        "definitive_outcome": final,
        "is_provisional": finality == "provisional_administration",
        "is_decisive": stage in DECISIVE_STAGES,
        "guardrails": guardrails,
    }


def learning_priority(*, recurrence: int = 0, principal: int = 0, evidence_quality: float = 0.0, family_diversity: int = 0, exposure: float = 0.0, contradictions: int = 0) -> Dict[str, Any]:
    """Priority-to-review score, explicitly *not* a probability of rejection."""
    recurrence_component = min(25.0, max(0, recurrence) * 4.0)
    principal_component = min(20.0, max(0, principal) * 5.0)
    evidence_component = min(25.0, max(0.0, float(evidence_quality)) * 0.25)
    diversity_component = min(15.0, max(0, family_diversity) * 3.0)
    # Log-like saturation without importing math.log1p here for tiny standalone cost.
    exposure_component = 0.0
    if exposure > 0:
        if exposure >= 1_000_000: exposure_component = 15.0
        elif exposure >= 500_000: exposure_component = 12.0
        elif exposure >= 100_000: exposure_component = 9.0
        elif exposure >= 25_000: exposure_component = 6.0
        else: exposure_component = 3.0
    contradiction_penalty = min(15.0, max(0, contradictions) * 4.0)
    score = round(max(0.0, min(100.0, recurrence_component + principal_component + evidence_component + diversity_component + exposure_component - contradiction_penalty)))
    label = "prioritaire" if score >= 70 else ("à approfondir" if score >= 45 else ("à surveiller" if score >= 20 else "faible signal"))
    return {
        "score": score,
        "label": label,
        "method": "priorité de revue, pas probabilité de rejet",
        "components": {
            "récurrence": round(recurrence_component),
            "motifs_principaux": round(principal_component),
            "qualité_preuve": round(evidence_component),
            "diversité_familles": round(diversity_component),
            "exposition": round(exposure_component),
            "pénalité_contradictions": round(contradiction_penalty),
        },
    }


def self_test() -> Dict[str, Any]:
    cases = []
    def check(name, got, expected):
        ok = got == expected
        cases.append({"name": name, "ok": ok, "got": got, "expected": expected})

    neg_issue = [{"issue_code": "IP_BOX", "outcome": "defavorable"}]
    pos_issue = [{"issue_code": "IP_BOX", "outcome": "favorable"}]
    check("PR reste provisoire", classify_document_state("proposal", neg_issue, text="rectification maintenue")["definitive_outcome"], "non_qualifie")
    check("PR = dossier en cours", classify_document_state("proposal", neg_issue)["lifecycle"], "en_cours")
    check("Réclamation contribuable neutre", classify_document_state("claim", pos_issue)["definitive_outcome"], "non_qualifie")
    check("Prorogation n'est pas une acceptation", classify_document_state("extension_accepted", pos_issue)["definitive_outcome"], "non_qualifie")
    check("TA sans jugement = contentieux", classify_document_state("ta", neg_issue)["lifecycle"], "contentieux")
    check("TA sans jugement sans issue finale", classify_document_state("ta", neg_issue)["definitive_outcome"], "non_qualifie")
    check("Décision réclamation défavorable", classify_document_state("claim_decision", neg_issue)["definitive_outcome"], "defavorable")
    check("Jugement favorable", classify_document_state("judgment", pos_issue)["definitive_outcome"], "favorable")
    check("Contrôle sans rectification favorable", classify_document_state("control_closed_no_adjustment", [])["definitive_outcome"], "favorable")
    check("Observations contribuable en cours", classify_document_state("taxpayer_observations", neg_issue)["lifecycle"], "en_cours")
    check("Mise en recouvrement peut être décisive", classify_document_state("collection", neg_issue)["definitive_outcome"], "defavorable")
    check("Texte contradictoire neutralisé sans issue structurée", infer_stance("rejet initial puis dégrèvement"), "non_qualifie")
    return {"ok": all(x["ok"] for x in cases), "passed": sum(x["ok"] for x in cases), "total": len(cases), "tests": cases}
