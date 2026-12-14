from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
from typing import Any, Dict, Iterable, List, Tuple

from .storage import db, rows, row
from .seed import infer_event_type

# Dates: short years (24, 25...) are valid in the operational tracker and are normalized
# explicitly. We deliberately distinguish them from malformed dates and from exercise
# sequences such as 20/21/22.
_DATE_ISO = re.compile(r'(?<!\d)(?P<y>20\d{2})-(?P<m>0?[1-9]|1[0-2])-(?P<d>0?[1-9]|[12]\d|3[01])(?!\d)')
_DATE_LONG = re.compile(r'(?<!\d)(?P<d>0?[1-9]|[12]\d|3[01])[./-](?P<m>0?[1-9]|1[0-2])[./-](?P<y>20\d{2})(?!\d)')
_DATE_SHORT = re.compile(r'(?<!\d)(?P<d>0?[1-9]|[12]\d|3[01])[./-](?P<m>0?[1-9]|1[0-2])[./-](?P<y>\d{2})(?!\d)')
_DATE_ANY = re.compile(r'(?<!\d)(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}[./-]\d{1,3}[./-]\d{2,4})(?!\d)')
_MALFORMED_DATE = re.compile(
    r'(?<!\d)(?:'
    r'\d{1,2}//\d{1,2}/\d{4}'               # 15//06/2026
    r'|\d{1,2}/\d{3,}/\d{4}'                # 27/041/2026
    r'|\d{1,2}/\d{1,2}/\d{3}(?!\d)'         # 14/01/205
    r')(?!\d)'
)

_ACTION_WORDS = re.compile(
    r'\b(?:A\s+FAIRE|À\s+FAIRE|FAIRE|A\s+COMPLETER|À\s+COMPLÉTER|COMPLETER|COMPLÉTER|'
    r'A\s+VERIFIER|À\s+VÉRIFIER|VERIFIER|VÉRIFIER|REPONDRE|RÉPONDRE|RELANCER|RELANCE|'
    r'DEMANDER|A\s+DEMANDER|À\s+DEMANDER|PREPARER|PRÉPARER|COMMUNIQUER|TRANSMETTRE|'
    r'SOLLICITER|ENJOINDRE|APPELER|CONTACTER|QU[\'’]?ID|GO\s*/?\s*NO\s*GO|GO\s+NO\s+GO|'
    r'REVOIR|VALIDER|FINALISER|REGULARISER|RÉGULARISER)\b', re.I)
_WAITING_WORDS = re.compile(
    r'\b(?:ATTENTE|ATTENDONS|EN\s+ATTENTE|DANS\s+L[\'’]ATTENTE|RETOUR\s+ATTENDU|'
    r'ATTEND(?:RE|U)|SANS\s+RETOUR|PAS\s+DE\s+RETOUR|EN\s+COURS\s+D[\'’]ATTENTE)\b', re.I)
_DONE_WORDS = re.compile(
    r'\b(?:ENVOI|ENVOY[ÉE]?|ADRESS[ÉE]?|DEP[ÔO]T|D[ÉE]POS[ÉE]?|R[ÉE]CEPTION|RE[ÇC]U|'
    r'COMMUNIQU[ÉE]?|TRANSMIS|TRANSMISSION|TENUE\s+DU\s+RDV|R[ÉE]PONSE\s+ENVOY[ÉE]?|'
    r'REMIS|D[ÉE]CLARATION\s+RECTIFICATIVE|R[ÉE]UNION\s+TENUE)\b', re.I)
_EVIDENCE_GAP = re.compile(
    r'\b(?:MANQUE|MANQUANT|A\s+RECEVOIR|À\s+RECEVOIR|A\s+DEMANDER|À\s+DEMANDER|'
    r'A\s+VERIFIER|À\s+VÉRIFIER|PI[ÈE]CE\s+R[ÉE]CLAM[ÉE]E|PI[ÈE]CES?\s+R[ÉE]CLAM[ÉE]ES?)\b', re.I)
_DECISION_WORDS = re.compile(r'\b(?:GO\b|NO\s*GO|ACCORD|VALIDATION|RENONCEMENT|REFUS\s+CLIENT|D[ÉE]CISION\s+CLIENT)\b', re.I)
_ISSUE_WORDS = re.compile(
    r'\b(?:ERREUR|COQUILLE|INCOH[ÉE]REN|RETARD|MAL\s+CALCUL[ÉE]|NON\s+RE[ÇC]U|'
    r'ANCIENNE\s+ADRESSE|IMPOSSIBLE|BLOCAGE|PROBL[ÈE]ME)\b', re.I)
_CONDITIONAL_WORDS = re.compile(r'\b(?:SI\s+|SOUS\s+R[ÉE]SERVE|LE\s+CAS\s+[ÉE]CH[ÉE]ANT|AVANT\s+DE)\b', re.I)
_SCHEDULE_WORDS = re.compile(
    r'\b(?:PROCHAIN(?:E)?\s+(?:RDV|RENDEZ[ -]VOUS|AUDIENCE)|NOUVEAU\s+RDV|RDV.{0,28}\b(?:LE|AU)\b|RDV\s+(?:EST\s+)?FIX[ÉE]|RENDEZ[ -]VOUS\s+(?:EST\s+)?FIX[ÉE]|'
    r'RH[12].{0,24}\b(?:LE|AU)\b|FIX[ÉE]E?\s+(?:AU|LE)|FIXANT\s+(?:LA\s+)?DATE|CLOTURE\s+(?:AU|LE)|CLÔTURE\s+(?:AU|LE)|'
    r'REPORT[ÉE]E?\s+(?:AU|LE)|DL\s*=|DATE\s+DE\s+CLOTURE|DATE\s+DE\s+CLÔTURE)\b', re.I)
_OWED_RESPONSE = re.compile(
    r'\b(?:ATTEND(?:RE|ONS)?\s+(?:UN\s+)?RETOUR\s+DE\s+NOTRE\s+PART|'
    r'(?:AF|INSPECTEUR|INSPECTRICE|ADMINISTRATION|GREFFE).{0,55}ATTEND\s+(?:UN\s+)?RETOUR\s+DE\s+NOTRE\s+PART)\b', re.I)

_DOC_TERMS = [
    ('DTJ', r'\bDTJ\b'), ('note technique', r'\bNOTE\s+TECHNIQUE\b'), ('factures', r'\bFACTURES?\b'),
    ('contrats', r'\bCONTRATS?\b'), ('liasse', r'\bLIASSES?\b'), ('CERFA', r'\bCERFA\b'),
    ('proposition de rectification', r'\b(?:PR|PROPOSITION\s+DE\s+RECTIFICATION)\b'),
    ('observations du contribuable', r'\b(?:OC|OBSERVATIONS?\s+DU\s+CONTRIBUABLE)\b'),
    ('réponse aux observations', r'\b(?:ROC|R[ÉE]PONSE\s+AUX?\s+OBSERVATIONS?)\b'),
    ('recours hiérarchique 1', r'\bRH1\b'), ('recours hiérarchique 2', r'\bRH2\b'),
    ('avis de mise en recouvrement', r'\bAMR\b'), ('requête / RII', r'\b(?:RII|REQU[ÊE]TE)\b'),
    ('réclamation', r'\b(?:RPC|R[ÉE]CLAMATION)\b'), ('mémoire', r'\bM[ÉE]MOIRE\b|\bMED\b|\bMER\b'),
    ('ordonnance', r'\bORDONNANCE\b'), ('jugement', r'\bJUGEMENT\b'),
    ('pièces justificatives', r'\bJUSTIFICATIFS?\b|\bPI[ÈE]CES?\b'),
    ('documents / éléments', r'\bDOCUMENTS?\b|\b[ÉE]L[ÉE]MENTS?\b'),
]

_EVIDENCE_DOC_TERMS = [
    ('DTJ', r'\bDTJ\b'), ('note technique', r'\bNOTE\s+TECHNIQUE\b'), ('factures', r'\bFACTURES?\b'),
    ('contrats', r'\bCONTRATS?\b'), ('liasse', r'\bLIASSES?\b'), ('CERFA', r'\bCERFA\b'),
    ('pièces justificatives', r'\bJUSTIFICATIFS?\b|\bPI[ÈE]CES?\b'), ('documents / éléments', r'\bDOCUMENTS?\b|\b[ÉE]L[ÉE]MENTS?\b'),
]
_ISSUE_TERMS = [
    ('R&D', r'R\s*&\s*D|\bR\+D\b|\bRECHERCHE\b'), ('originalité', r'ORIGINALIT'), ('revenus', r'REVENUS?'),
    ('prescription', r'PRESCRIPTION'), ('option IP BOX', r'OPTION'), ('CIR', r'\bCIR\b'), ('CII', r'\bCII\b'),
    ('justificatifs', r'JUSTIFICAT'), ('chiffrage', r'CHIFFR'), ('concession', r'CONCESSION'), ('NEXUS', r'\bNEXUS\b'),
]

# Operational taxonomy supplements, but never rewrites, the procedural act.
_OPERATIONAL_PATTERNS = [
    ('decision_gate', 'Arbitrage / décision', r'\bGO\s*/?\s*NO\s*GO\b|\bACCORD\b|\bVALIDATION\b|\bRENONCEMENT\b'),
    ('hearing_meeting', 'Échange avec l’administration', r'\bRDV\b|\bRENDEZ[ -]VOUS\b|\bVISIO\b|\bCALL\b|\bR[ÉE]UNION\b'),
    ('deadline_management', 'Délai / prorogation', r'\bPROROGATION\b|\bD[ÉE]LAI\b|\bREPORT\b|\bCLOTURE\b|\bCLÔTURE\b'),
    ('document_request', 'Demande de pièces / éléments', r'\bDEMANDE\b.*\b(?:DOC|PI[ÈE]CE|[ÉE]L[ÉE]MENT|DTJ|CONTRAT|FACTURE|LIASSE|NOTE)\b|\bMANQUE\b'),
    ('document_submission', 'Transmission / dépôt de pièces', r'\b(?:ENVOI|ENVOY[ÉE]?|D[ÉE]P[ÔO]T|D[ÉE]POS[ÉE]|TRANSMIS|TRANSMISSION|COMMUNIQU[ÉE])\b.*\b(?:DOC|PI[ÈE]CE|[ÉE]L[ÉE]MENT|DTJ|CONTRAT|FACTURE|LIASSE|NOTE|CERFA)\b'),
    ('technical_review', 'Analyse / revue technique', r'\bANALYSE\b|\bAUDIT\b|\bSIMULATION\b|\bREVUE\b|\bNOTE TECHNIQUE\b|\bDTJ\b'),
    ('client_coordination', 'Coordination client / conseil', r'\bCLIENT\b|\bLEYTON\b|\bAVOCAT\b|\bCOMPTABLE\b|\bONE LAW\b'),
    ('waiting_status', 'Attente / retour attendu', r'\bATTENTE\b|\bATTENDONS\b|\bEN ATTENTE\b|\bRETOUR ATTENDU\b'),
    ('quality_issue', 'Anomalie / point de vigilance', r'\bERREUR\b|\bCOQUILLE\b|\bINCOH[ÉE]REN\b|\bRETARD\b|\bMAL CALCUL[ÉE]\b'),
]

_PROCEDURE_FAMILY = {
    'controle_fiscal':'Contrôle fiscal','proposition_rectification':'Contrôle fiscal','taxpayer_observations':'Contrôle fiscal',
    'admin_response':'Contrôle fiscal','recours_hierarchique':'Contrôle fiscal','recours_hierarchique_1':'Contrôle fiscal',
    'recours_hierarchique_2':'Contrôle fiscal','amr':'Recouvrement','mise_en_demeure':'Recouvrement',
    'demande_information':'Réclamation / instruction','reponse_dic':'Réclamation / instruction','reclamation':'Réclamation / instruction',
    'rejet_rpc':'Réclamation / instruction','decision_reclamation':'Réclamation / instruction',
    'requete_introductive':'Contentieux TA','memoire_administration':'Contentieux TA','memoire_contribuable':'Contentieux TA',
    'memoire_contentieux':'Contentieux TA','ordonnance_cloture':'Contentieux TA','audience':'Contentieux TA','jugement_ta':'Contentieux TA',
    'appel_caa':'Contentieux CAA','pourvoi_ce':'Conseil d’État','rescrit':'Rescrit','degrevement':'Décision / issue',
    'remboursement':'Décision / issue','relance':'Suivi opérationnel','suivi':'Suivi opérationnel',
}

_STEP_RANK = {
    'controle_fiscal':10,'proposition_rectification':20,'taxpayer_observations':30,'admin_response':40,
    'recours_hierarchique_1':50,'recours_hierarchique_2':55,'amr':60,'mise_en_demeure':65,
    'demande_information':70,'reponse_dic':72,'reclamation':75,'rejet_rpc':80,'decision_reclamation':82,
    'requete_introductive':90,'memoire_administration':100,'memoire_contribuable':100,'memoire_contentieux':100,
    'ordonnance_cloture':110,'audience':120,'jugement_ta':130,'appel_caa':140,'pourvoi_ce':150,'rescrit':5,
    'degrevement':160,'remboursement':165,'relance':1,'suivi':0,
}


def _norm(v: Any) -> str:
    x = unicodedata.normalize('NFKD', str(v or ''))
    return ''.join(c for c in x if not unicodedata.combining(c)).upper()


def _clean_line(line: str) -> str:
    return re.sub(r'\s+', ' ', str(line or '')).strip(' \t\r\n-•;')


def _terms(text: str, catalog) -> List[str]:
    u = _norm(text)
    return [label for label, pat in catalog if re.search(pat, u, re.I)]


def _date_matches(text: str) -> List[Dict[str, Any]]:
    t = str(text or '')
    found: List[Dict[str, Any]] = []
    occupied: List[Tuple[int,int]] = []
    for kind, pat in [('iso', _DATE_ISO), ('long', _DATE_LONG), ('short', _DATE_SHORT)]:
        for m in pat.finditer(t):
            if any(not (m.end() <= a or m.start() >= b) for a,b in occupied):
                continue
            try:
                if kind == 'iso':
                    y, mn, d = int(m.group('y')), int(m.group('m')), int(m.group('d'))
                else:
                    d, mn = int(m.group('d')), int(m.group('m'))
                    yr = int(m.group('y'))
                    y = (2000 + yr) if kind == 'short' else yr
                dt = datetime(y,mn,d)
                if not (1990 <= dt.year <= 2100):
                    continue
                found.append({'date':dt.strftime('%Y-%m-%d'),'raw':m.group(0),'start':m.start(),'end':m.end(),'precision':'short_year' if kind=='short' else 'full'})
                occupied.append((m.start(),m.end()))
            except ValueError:
                continue
    return sorted(found,key=lambda x:x['start'])


def _is_date_only(text: str) -> bool:
    t=_clean_line(text)
    dates=_date_matches(t)
    if len(dates)!=1:
        return False
    residue=(t[:dates[0]['start']]+t[dates[0]['end']:]).strip(' ()[]{}:;,.')
    return not residue


def _schedule_date(text: str, dates: List[Dict[str, Any]]) -> str:
    """Return a planned/deadline date that must not be mistaken for the observation date."""
    if not dates:
        return ''
    u=_norm(text)
    if not _SCHEDULE_WORDS.search(u):
        return ''
    # A line that explicitly records a completed/decisive act is not merely a plan even
    # when it contains RH1/RH2/RDV + a date (e.g. "Rejet RH1 le 26/09/2024").
    if _DONE_WORDS.search(u) or re.search(r'\b(?:REJET|REFUS|DEGREV|D[ÉE]GR[ÈE]V|REMBOURS|ACCORD|TENUE|REALIS[ÉE]E?)\b',u,re.I):
        return ''
    # If the sentence starts with a date, that first date is normally the date of the act
    # (e.g. 02/09/2026 : ordonnance fixant la clôture au 30/09/2026).
    stripped=str(text or '').lstrip()
    starts=next((d for d in dates if stripped.startswith(d['raw'])),None)
    if starts and len(dates)>=2:
        for d in reversed(dates):
            if d['date']!=starts['date']:
                return d['date']
        return ''
    if not starts:
        return dates[-1]['date']
    return ''


def _infer_comment_event_type(text: str, status: str='') -> str:
    """Conservative enrichment of the shared event classifier for tracker phrasing."""
    et=infer_event_type(text,status or '')
    if et!='suivi':
        return et
    u=_norm(text)
    st=_norm(status)
    # Frequent tracker formulations that are semantically clear but not covered by the
    # stricter generic classifier.
    if re.search(r'\bREQUETE\b.{0,28}\b(?:DEPOS|TELECOURS|TELE-?RECOURS)\b|\bDEPOT\b.{0,20}\bREQUETE\b',u):
        return 'requete_introductive'
    if re.search(r'\bMEMOIRE\b',u):
        if re.search(r'\b(?:AF|ADMINISTRATION|DGFIP)\b',u): return 'memoire_administration'
        if re.search(r'\b(?:OL|LL|NOTRE|CONTRIBUABLE|SOCIETE)\b',u): return 'memoire_contribuable'
        return 'memoire_contentieux'
    if re.search(r'\b(?:NOUVELLE\s+)?RECLA\b|\bRC\b',u) and ('RPC' in st or 'DIC' in st or 'CTX' in st):
        return 'reclamation'
    if re.search(r'\bREJET\b|\bRETET\b',u) and ('RPC' in st or 'DIC' in st or 'CTX' in st):
        return 'rejet_rpc'
    if re.search(r'\bPROPOSITION\b.{0,30}\bRECTIFICATION\b',u):
        return 'proposition_rectification'
    if ('RPC' in st or 'DIC' in st) and re.search(r'\bDEMANDE\b.{0,45}\b(?:ELEMENT|DOCUMENT|PIECE|DTJ|CONTRAT|FACTURE|LIASSE)\b',u):
        return 'demande_information'
    if ('RPC' in st or 'DIC' in st) and re.search(r'\bREPONSE\b.{0,30}\b(?:DIC|DEMANDE|ELEMENT|DOCUMENT)\b',u):
        return 'reponse_dic'
    return 'suivi'


def _primary_date(text: str) -> Tuple[str, str, List[Dict[str, Any]]]:
    t = str(text or '')
    dates = _date_matches(t)
    malformed = bool(_MALFORMED_DATE.search(t))
    if not dates:
        return '', ('date_anomalie' if malformed else ''), []
    # A sole date introduced as a future appointment/deadline is not an observed event date.
    # It remains available in metadata as deadline_candidate / scheduled date.
    planned=_schedule_date(t,dates)
    stripped=t.lstrip()
    starts=next((d for d in dates if stripped.startswith(d['raw'])),None)
    if planned and not starts and len(dates)==1:
        return '', ('date_anomalie_partielle' if malformed else ''), dates
    # When a factual line starts with a date, that is the observation/event anchor.
    if starts:
        return starts['date'], ('date_anomalie_partielle' if malformed else ''), dates
    # For a dated decision followed by an explicit receipt date, receipt is the operational anchor.
    receipt = re.search(r'\b(?:RE[ÇC]U(?:E)?|R[ÉE]CEPTION(?:N[ÉE]E)?|R[ÉE]CEPTIONN[ÉE]E?)\s+(?:LE\s+)?', _norm(t))
    if receipt and len(dates) >= 2:
        for d in dates:
            if d['start'] >= receipt.start():
                return d['date'], ('date_anomalie_partielle' if malformed else ''), dates
    return dates[0]['date'], ('date_anomalie_partielle' if malformed else ''), dates

def _deadline_date(text: str, dates: List[Dict[str, Any]], event_date: str) -> str:
    if not dates:
        return ''
    planned=_schedule_date(text,dates)
    if planned:
        return planned
    if len(dates) < 2:
        return ''
    u = _norm(text)
    deadline_markers = ('AVANT LE','JUSQU AU','JUSQU\'AU','DL','DELAI','DÉLAI','FIXANT','CLOTURE AU','CLÔTURE AU','RDV FIXE','RDV FIXÉ')
    if any(x in u for x in deadline_markers):
        for d in reversed(dates):
            if d['date'] != event_date:
                return d['date']
    return ''

def _operational_category(text: str) -> Tuple[str, str]:
    u = _norm(text)
    for code, label, pattern in _OPERATIONAL_PATTERNS:
        if re.search(pattern, u, re.I):
            return code, label
    return 'context', 'Contexte opérationnel'


def _label_for(kind: str, event_type: str, text: str) -> str:
    if kind == 'current_action': return 'Étape en cours'
    if kind == 'next_action': return 'Étape suivante'
    if kind == 'waiting': return 'Attente / blocage'
    if kind == 'evidence_gap': return 'Élément / pièce à obtenir'
    if kind == 'evidence_review': return 'Pièce reçue à vérifier'
    if kind == 'decision': return 'Décision / arbitrage'
    if kind == 'issue': return 'Point de vigilance'
    if kind == 'date_anomaly': return 'Date à vérifier'
    if kind == 'scheduled':
        if event_type=='audience': return 'Audience planifiée'
        if event_type=='ordonnance_cloture': return 'Clôture / échéance planifiée'
        if re.search(r'\b(?:RDV|RENDEZ[ -]VOUS|VISIO)\b',_norm(text)): return 'Rendez-vous planifié'
        return 'Échéance / événement planifié'
    if kind in {'milestone','undated_milestone'}:
        labels = {
            'controle_fiscal':'Engagement / contrôle fiscal','proposition_rectification':'Proposition de rectification',
            'taxpayer_observations':'Observations du contribuable','admin_response':'Réponse aux observations',
            'recours_hierarchique':'Recours hiérarchique','recours_hierarchique_1':'Recours hiérarchique 1',
            'recours_hierarchique_2':'Recours hiérarchique 2','amr':'Avis de mise en recouvrement',
            'mise_en_demeure':'Mise en demeure','requete_introductive':'Saisine / requête TA',
            'memoire_administration':'Mémoire de l’administration','memoire_contribuable':'Mémoire du contribuable',
            'memoire_contentieux':'Mémoire contentieux','ordonnance_cloture':'Ordonnance de clôture / report',
            'audience':'Audience','jugement_ta':'Jugement TA','appel_caa':'Appel CAA','pourvoi_ce':'Pourvoi Conseil d’État',
            'rescrit':'Rescrit','reclamation':'Réclamation','rejet_rpc':'Rejet de réclamation',
            'decision_reclamation':'Décision sur réclamation','demande_information':'Demande d’information / DIC',
            'reponse_dic':'Réponse à DIC','degrevement':'Dégrèvement','remboursement':'Remboursement','relance':'Relance',
        }
        if event_type in labels:
            return labels[event_type]
        _, op_label = _operational_category(text)
        return op_label if event_type == 'suivi' else 'Jalon du suivi'
    return 'Contexte utile'


def _meaningful_clause(text: str) -> bool:
    u = _norm(text)
    return bool(_date_matches(text) or _infer_comment_event_type(text,'') != 'suivi' or _ACTION_WORDS.search(u) or _WAITING_WORDS.search(u) or _DONE_WORDS.search(u) or _DECISION_WORDS.search(u) or _ISSUE_WORDS.search(u))


def _split_compound_line(line: str) -> List[str]:
    """Split obvious multi-act tracker lines without separating a date from its act."""
    line = _clean_line(line)
    if not line: return []
    raw_parts=[_clean_line(x) for x in re.split(r'\s+-\s+', line) if _clean_line(x)]
    # Tracker convention "18/12/2024 - rejet ..." is one fact, not a date fact followed
    # by an undated act. Re-attach a date-only prefix to the next clause.
    parts=[];i=0
    while i<len(raw_parts):
        cur=raw_parts[i]
        if _is_date_only(cur) and i+1<len(raw_parts):
            parts.append(_clean_line(cur+' - '+raw_parts[i+1]));i+=2;continue
        parts.append(cur);i+=1
    meaningful=[x for x in parts if _meaningful_clause(x)]
    if len(meaningful) >= 2:
        return meaningful
    return [line]

def _semantic_text(text: str) -> str:
    u=_norm(text)
    u=_DATE_ANY.sub(' DATE ',u)
    u=re.sub(r'\b(?:LE|LA|LES|DU|DE|DES|UN|UNE|AU|AUX|PAR|MAIL|COURRIEL|MESSAGE|VIA|ESCALE)\b',' ',u)
    u=re.sub(r'[^A-Z0-9]+',' ',u)
    return re.sub(r'\s+',' ',u).strip()


def _classify_segment(segment: str, status: str, context_event_type: str = '') -> Tuple[str,str,str,float,Dict[str,Any]]:
    event_date, date_flag, dates = _primary_date(segment)
    u=_norm(segment)
    ev_type=_infer_comment_event_type(segment,status or '')
    if ev_type=='suivi' and context_event_type=='demande_information' and re.search(r'\bR[ÉE]PONSE\b',_norm(segment),re.I):
        ev_type='reponse_dic'
    docs=_terms(segment,_DOC_TERMS); evidence_docs=_terms(segment,_EVIDENCE_DOC_TERMS); issues=_terms(segment,_ISSUE_TERMS)
    scoped_no_reply=bool(re.search(r'\b(?:CLIENT|AF|INSPECTEUR|INSPECTRICE|LEYTON|CABINET|ADMINISTRATION).{0,45}NE\s+R[ÉE]POND\s+PAS\b',u,re.I))
    owed_response=bool(_OWED_RESPONSE.search(u))
    waiting=(bool(_WAITING_WORDS.search(u)) or scoped_no_reply) and not owed_response; action=bool(_ACTION_WORDS.search(u)) or owed_response
    explicit_action=bool(re.search(r'^(?:A|À)?\s*(?:FAIRE|COMPLETER|COMPLÉTER|VERIFIER|VÉRIFIER|REPONDRE|RÉPONDRE|RELANCER|PREPARER|PRÉPARER|COMMUNIQUER|TRANSMETTRE|SOLLICITER|ENJOINDRE|APPELER|CONTACTER|VALIDER|FINALISER|REGULARISER|RÉGULARISER)\b|\b(?:COURRIER|REPONSE|RÉPONSE|RELANCE|SIMULATION|PROROGATION)\s+(?:A|À)\s+FAIRE\b|\b(?:A|À)\s+(?:ADRESSER|TRANSMETTRE|COMMUNIQUER|ENVOYER|FINALISER)\b',u,re.I)) or owed_response
    specific_waiting_doc=bool(re.search(r'\b(?:ATTENTE|ATTENDONS|EN\s+ATTENTE)\b.{0,35}\b(?:DOC(?:UMENTS?)?|PI[ÈE]CES?|[ÉE]L[ÉE]MENTS?|DTJ|CONTRATS?|FACTURES?|LIASSES?|NOTES?)\b',u,re.I))
    explicit_piece_request=bool(re.search(r'\bDEMANDE\s+(?:DE|DES|D[\'’])?.{0,24}\bPI[ÈE]CES?\b|\b(?:FOURNIR|FAIRE\s+PARVENIR|TRANSMETTRE|COMMUNIQUER)\b.{0,35}\b(?:PI[ÈE]CES?|DOCUMENTS?|[ÉE]L[ÉE]MENTS?|DTJ|CONTRATS?|FACTURES?|LIASSES?)\b',u,re.I))
    gap=(bool(_EVIDENCE_GAP.search(u)) and bool(evidence_docs)) or specific_waiting_doc or explicit_piece_request
    done=bool(_DONE_WORDS.search(u)); decision=bool(_DECISION_WORDS.search(u)); issue=bool(_ISSUE_WORDS.search(u))
    conditional=bool(_CONDITIONAL_WORDS.search(u))
    deadline=_deadline_date(segment,dates,event_date)

    # A malformed token is an anomaly in addition to any valid factual date present.
    metadata={'documents':docs,'evidence_documents':evidence_docs,'issues':issues,'all_dates':[x['date'] for x in dates],'date_tokens':[x['raw'] for x in dates],
              'date_precision':next((x['precision'] for x in dates if x['date']==event_date),''),'deadline_candidate':deadline}

    if date_flag == 'date_anomalie' and not event_date:
        return 'date_anomaly','review','',.98,metadata
    possession=bool(re.search(r'\b(?:RE[ÇC]U(?:E|S|ES)?|R[ÉE]CEPTION|R[ÉE]CEPTIONN[ÉE]E?|ENVOY[ÉE]S?|TRANSMIS|MAIL.{0,28}(?:AVEC|COMPRENANT)|COURRIEL.{0,28}(?:AVEC|COMPRENANT)|COMPRENANT)\b',u,re.I))
    received_for_review=bool(evidence_docs) and possession and bool(re.search(r'\b(?:A|À)\s+V[ÉE]RIFIER\b|\bREVUE\b',u,re.I))
    if received_for_review:
        return 'evidence_review','review',ev_type if ev_type!='suivi' else '',.94,metadata
    planned=_schedule_date(segment,dates)
    if planned and not event_date and not waiting and not action and not gap:
        metadata['deadline_candidate']=planned
        return 'scheduled','scheduled',ev_type if ev_type!='suivi' else '',.91,metadata
    # Explicit future/current needs win over a generic date in the sentence.
    if gap and (waiting or action or conditional or explicit_piece_request):
        return 'evidence_gap',('waiting' if waiting else 'required'),ev_type if ev_type!='suivi' else '',.93,metadata
    if explicit_action and not done:
        return 'next_action','required',ev_type if ev_type!='suivi' else '',.91,metadata
    if waiting and not done and ev_type=='suivi':
        return 'waiting','waiting','',.90,metadata
    if action and not done and (conditional or ev_type=='suivi'):
        return 'next_action','required',ev_type if ev_type!='suivi' else '',.89,metadata
    # Procedural act + a valid date is a true milestone, irrespective of generic words such as "envoi".
    if event_date and ev_type!='suivi':
        return 'milestone','done' if done else 'observed',ev_type,.96 if not date_flag else .88,metadata
    # A completed operational exchange with a date is a milestone, but not a legal act.
    if event_date and done:
        return 'milestone','done','suivi',.88 if not date_flag else .82,metadata
    if event_date and decision:
        return 'decision','done','',.90,metadata
    if event_date:
        # A date alone is kept as an observed operational fact, not promoted to a legal milestone.
        return 'milestone','observed','suivi',.78 if not date_flag else .70,metadata
    if done:
        return 'undated_milestone','done',ev_type if ev_type!='suivi' else 'suivi',.82,metadata
    if ev_type!='suivi':
        return 'undated_milestone','observed',ev_type,.72,metadata
    if gap:
        return 'evidence_gap','waiting' if waiting else 'required','',.90,metadata
    if waiting:
        return 'waiting','waiting','',.88,metadata
    if action and not done:
        return 'next_action','required','',.86,metadata
    if decision:
        return 'decision','observed','',.84,metadata
    if issue:
        return 'issue','review','',.82,metadata
    return 'context','','',.56,metadata


_OPER_OPEN_KINDS={'current_action','next_action','waiting','evidence_gap','evidence_review','scheduled'}
_GENERIC_DOC='documents / éléments'
_STOP_TOKENS={'FAIRE','REPONDRE','REPONSE','DEMANDER','DEMANDE','ENVOI','ENVOYE','ENVOYEE','RECEPTION','RECU','RECUE','ATTENTE','ATTENDONS','COURRIEL','MAIL','CLIENT','AF','ADMINISTRATION','DOSSIER','PROJET','ELEMENT','ELEMENTS','DOCUMENT','DOCUMENTS','PIECE','PIECES','COMPLEMENTAIRE','COMPLEMENTAIRES','AVEC','POUR','DANS','SOUS','SUITE'}


def _fact_pos(f: Dict[str,Any]) -> int:
    ln=(f.get('metadata') or {}).get('line_no')
    if isinstance(ln,str) and ln.startswith('lastdate'): return 100000+int((ln.split(':',1)+['0'])[1] or 0)
    try:return int(ln or 0)
    except Exception:return 0


def _fact_anchor_date(f: Dict[str,Any]) -> str:
    m=f.get('metadata') or {}
    return str(f.get('event_date') or m.get('deadline_candidate') or '')


def _content_tokens(text: str) -> set[str]:
    u=_semantic_text(text)
    return {x for x in u.split() if len(x)>=3 and x not in _STOP_TOKENS and not x.isdigit() and not re.fullmatch(r'20\d{2}',x)}


def _facts_related(a: Dict[str,Any], b: Dict[str,Any]) -> bool:
    ma=a.get('metadata') or {};mb=b.get('metadata') or {}
    da=set(ma.get('evidence_documents') or ma.get('documents') or [])
    db=set(mb.get('evidence_documents') or mb.get('documents') or [])
    if da and db and (da & db or _GENERIC_DOC in da or _GENERIC_DOC in db): return True
    ea=a.get('event_type') or '';eb=b.get('event_type') or ''
    if ea and eb and ea==eb and ea!='suivi': return True
    ta=_content_tokens(a.get('excerpt') or '');tb=_content_tokens(b.get('excerpt') or '')
    strong={'DIC','RPC','RH1','RH2','AMR','RII','REQUETE','MEMOIRE','COURRIER','RELANCE','PROROGATION','SIMULATION','DTJ','CONTRAT','FACTURE','LIASSE','AUDIENCE','CLOTURE','CLÔTURE','ROC','OC'}
    return bool((ta & tb) & strong) or len(ta & tb)>=2


def _mark_state(f: Dict[str,Any], state: str, reason: str='', resolved_by: Dict[str,Any]|None=None):
    m=f.setdefault('metadata',{})
    m['operational_state']=state
    if reason:m['resolution_reason']=reason
    if resolved_by:
        m['resolved_by']={'event_date':resolved_by.get('event_date') or '', 'label':resolved_by.get('label') or '', 'excerpt':resolved_by.get('excerpt') or ''}


def _resolve_operational_facts(facts: List[Dict[str,Any]], record: Dict[str,Any]) -> List[Dict[str,Any]]:
    """Separate what is still actionable from historical instructions/waits.

    Comments are a chronology: an old "à faire" must not remain an open alert after later
    milestones show that the dossier progressed. We never delete it; we mark it historical
    and keep the raw source for auditability.
    """
    for f in facts:
        if f.get('fact_kind')=='current_action': _mark_state(f,'open','étape structurée du suivi')
        elif f.get('fact_kind') in _OPER_OPEN_KINDS: _mark_state(f,'candidate')
        else: _mark_state(f,'not_applicable')
    progress=[f for f in facts if f.get('fact_kind') in {'milestone','undated_milestone','decision'} and f.get('action_state') in {'done','observed',''}]
    for f in facts:
        kind=f.get('fact_kind')
        if kind not in {'next_action','waiting','evidence_gap','evidence_review','scheduled'}: continue
        pos=_fact_pos(f);anchor=_fact_anchor_date(f)
        later=[]
        for g in progress:
            gp=_fact_pos(g);gd=_fact_anchor_date(g)
            if gp>pos or (anchor and gd and gd>anchor): later.append(g)
        later=sorted(later,key=lambda g:(_fact_anchor_date(g),_fact_pos(g)))
        related=[g for g in later if _facts_related(f,g)]
        meta=f.get('metadata') or {};docs=set(meta.get('evidence_documents') or [])
        later_doc=[g for g in later if (g.get('metadata') or {}).get('operational_category')=='document_submission' or _facts_related(f,g)]
        resolved_by=None;reason=''
        if kind=='waiting' and later:
            # A tracker wait followed by a later recorded step is historical. A final trailing
            # wait remains open (e.g. "ATTENDONS LE COURRIER RECAP").
            resolved_by=later[-1];reason='une étape postérieure est enregistrée dans la même chronologie'
        elif kind=='next_action':
            if related:
                resolved_by=related[-1];reason='une étape postérieure correspond à l’action demandée'
            elif anchor and any((_fact_anchor_date(g) or '')>anchor for g in later):
                resolved_by=later[-1];reason='le dossier a progressé après la date de cette instruction'
            elif later:
                resolved_by=later[-1];reason='une étape postérieure rend cette instruction historique dans la chronologie du commentaire'
        elif kind=='evidence_gap':
            if later_doc and (docs or _GENERIC_DOC in docs):
                resolved_by=later_doc[-1];reason='une transmission/réception documentaire postérieure est enregistrée'
            elif related:
                resolved_by=related[-1];reason='un fait documentaire postérieur correspond au besoin'
        elif kind=='evidence_review':
            if related:
                resolved_by=related[-1];reason='une étape postérieure liée à la pièce est enregistrée'
            elif len(later)>=2:
                resolved_by=later[-1];reason='la chronologie a progressé après la réception à vérifier'
        elif kind=='scheduled':
            deadline=(meta.get('deadline_candidate') or '')
            if related:
                resolved_by=related[-1];reason='l’événement planifié est suivi d’une étape correspondante'
            elif deadline and any((g.get('event_date') or '')>=deadline for g in later if g.get('event_date')):
                resolved_by=later[-1];reason='une étape postérieure est enregistrée après l’échéance planifiée'
        if resolved_by:
            _mark_state(f,'historical',reason,resolved_by)
        else:
            if kind=='scheduled':
                deadline=(f.get('metadata') or {}).get('deadline_candidate') or ''
                today=datetime.now().strftime('%Y-%m-%d')
                if deadline and deadline<today:
                    _mark_state(f,'stale','échéance planifiée dépassée sans matérialisation ultérieure dans le commentaire')
                    continue
            # task_current/deadline are the authoritative operational source. A comment-derived
            # instruction that is not demonstrably resolved is surfaced as a signal to confirm,
            # never as a second authoritative current task.
            _mark_state(f,'signal','signal extrait du commentaire à rapprocher de l’étape structurée')
    return facts


def _is_open_operational(f: Dict[str,Any]) -> bool:
    if f.get('fact_kind') not in _OPER_OPEN_KINDS:return False
    return (f.get('metadata') or {}).get('operational_state')=='open'


def _is_comment_signal(f: Dict[str,Any]) -> bool:
    return f.get('fact_kind') in _OPER_OPEN_KINDS and (f.get('metadata') or {}).get('operational_state') in {'signal','stale'}


def parse_source_record(record: Dict[str, Any]) -> List[Dict[str, Any]]:
    facts: List[Dict[str, Any]]=[]; ordinal=0
    task=_clean_line(record.get('task_current') or '')
    if task and _norm(task) not in {'AUCUNE','RAS','NEANT','N/A'}:
        op=_operational_category(task)
        facts.append({'ordinal':ordinal,'fact_kind':'current_action','event_date':'','event_type':'','action_state':'current',
                      'label':'Étape en cours','excerpt':task,'is_current_action':1,'confidence':.98,'quality_flag':'',
                      'metadata':{'deadline':record.get('deadline') or '','deadline_kind':record.get('deadline_kind') or '',
                                  'status':record.get('status') or '','procedure_family':_PROCEDURE_FAMILY.get(_infer_comment_event_type(task,record.get('status') or ''),'Suivi opérationnel'),
                                  'operational_category':op[0],'operational_label':op[1],'line_key':'task_current'}});ordinal+=1

    raw=str(record.get('comments') or '').replace('\r','\n')
    raw_lines=[_clean_line(x) for x in re.split(r'\n+',raw) if _clean_line(x)]
    for line_no,line in enumerate(raw_lines,1):
        previous_event_type=''
        for seg_idx,segment in enumerate(_split_compound_line(line),1):
            kind,state,ev_type,confidence,meta=_classify_segment(segment,record.get('status') or '',previous_event_type)
            if ev_type and ev_type!='suivi': previous_event_type=ev_type
            op_code,op_label=_operational_category(segment)
            meta.update({'status':record.get('status') or '', 'procedure_family':_PROCEDURE_FAMILY.get(ev_type,'Suivi opérationnel') if ev_type else '',
                         'step_rank':_STEP_RANK.get(ev_type,0),'operational_category':op_code,'operational_label':op_label,
                         'line_no':line_no,'segment_index':seg_idx,'raw_line':line,'semantic_key':_semantic_text(segment)})
            event_date, date_flag, _=_primary_date(segment)
            facts.append({'ordinal':ordinal,'fact_kind':kind,'event_date':event_date,'event_type':ev_type,'action_state':state,
                          'label':_label_for(kind,ev_type,segment),'excerpt':segment,'is_current_action':0,'confidence':confidence,
                          'quality_flag':date_flag,'metadata':meta});ordinal+=1
            # Preserve a malformed token as a separate quality alert even if another valid date exists.
            if date_flag=='date_anomalie_partielle':
                facts.append({'ordinal':ordinal,'fact_kind':'date_anomaly','event_date':'','event_type':'','action_state':'review',
                              'label':'Date à vérifier','excerpt':segment,'is_current_action':0,'confidence':.98,'quality_flag':'date_anomalie',
                              'metadata':{**meta,'origin':'same_line_malformed_token'}});ordinal+=1

    # LASTDATE is a structured source. It can itself contain several lines: never
    # collapse them into one synthetic fact (that used to mix e.g. a piece request and a MED).
    last_raw=str(record.get('lastdate') or '').replace('\r','\n')
    last_segments=[]
    for raw_last in re.split(r'\n+',last_raw):
        clean=_clean_line(raw_last)
        if not clean: continue
        last_segments.extend(_split_compound_line(clean))
    existing={_semantic_text(f.get('excerpt') or '') for f in facts}
    for last_idx,lastdate in enumerate(last_segments,1):
        last_key=_semantic_text(lastdate)
        if not last_key or last_key in existing: continue
        kind,state,ev_type,confidence,meta=_classify_segment(lastdate,record.get('status') or '')
        event_date,date_flag,_=_primary_date(lastdate)
        op=_operational_category(lastdate)
        meta.update({'origin':'lastdate','status':record.get('status') or '', 'procedure_family':_PROCEDURE_FAMILY.get(ev_type,'Suivi opérationnel') if ev_type else '',
                     'step_rank':_STEP_RANK.get(ev_type,0),'operational_category':op[0],'operational_label':op[1],
                     'line_no':f'lastdate:{last_idx}','segment_index':1,'raw_line':lastdate,'semantic_key':last_key})
        facts.append({'ordinal':ordinal,'fact_kind':kind,'event_date':event_date,'event_type':ev_type,'action_state':state,
                      'label':_label_for(kind,ev_type,lastdate),'excerpt':lastdate,'is_current_action':0,'confidence':max(.88,confidence),
                      'quality_flag':date_flag,'metadata':meta});ordinal+=1
        existing.add(last_key)
    return _resolve_operational_facts(facts,record)


def refresh_record_comment_facts(source_record_id: int) -> int:
    """Recalculate only one corrected source, not the entire portfolio.

    The raw record is preserved; the derived facts follow the user-reviewed text.
    """
    rec=row("""SELECT s.id,s.family_id,s.company,s.status,s.task_current,s.deadline,s.deadline_kind,
          COALESCE(cc.corrected_comment,s.comments) comments,s.lastdate,s.problematic,s.source_name,
          s.source_priority,s.fiscal_years,s.is_current FROM source_records s
          LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id
          WHERE s.id=?""",(int(source_record_id),))
    if not rec:return 0
    facts=parse_source_record(rec) if rec.get('family_id') else []
    with db() as con:
        con.execute('DELETE FROM source_comment_facts WHERE source_record_id=?',(int(source_record_id),))
        if rec.get('is_current',1):
            for f in facts:
                con.execute("""INSERT INTO source_comment_facts(source_record_id,family_id,ordinal,fact_kind,
                      event_date,event_type,action_state,label,excerpt,is_current_action,confidence,
                      quality_flag,metadata_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (rec['id'],rec['family_id'],f['ordinal'],f['fact_kind'],f['event_date'],f['event_type'],
                       f['action_state'],f['label'],f['excerpt'],f['is_current_action'],f['confidence'],
                       f['quality_flag'],json.dumps(f['metadata'],ensure_ascii=False)))
    return len(facts)


def refresh_comment_intelligence() -> Dict[str, Any]:
    recs=rows("""SELECT s.id,s.family_id,s.company,s.status,s.task_current,s.deadline,s.deadline_kind,
                   COALESCE(cc.corrected_comment,s.comments) comments,s.lastdate,s.problematic,s.source_name,s.source_priority,s.fiscal_years
                   FROM source_records s LEFT JOIN source_comment_corrections cc ON cc.source_record_id=s.id
                   WHERE s.is_current=1 AND s.family_id IS NOT NULL""")
    # Source fingerprint avoids rebuilding the 1 500+ comment facts on every launch.
    # Hash includes reviewed comments, status, deadline and record metadata, so a
    # changed source still invalidates the index without touching historical text.
    import hashlib
    fingerprint=hashlib.sha256(json.dumps(recs,ensure_ascii=False,sort_keys=True,default=str).encode('utf-8')).hexdigest()
    with db() as con:
        previous=con.execute("SELECT value FROM meta WHERE key='comment_index_fingerprint'").fetchone()
        count=con.execute('SELECT COUNT(*) FROM source_comment_facts').fetchone()[0]
        if previous and previous[0]==fingerprint and count:
            return {'records':len(recs),'facts':count,'cache':'unchanged','structured_facts':None}
    inserted=Counter(); total_lines=0
    with db() as con:
        con.execute('DELETE FROM source_comment_facts')
        for rec in recs:
            parsed=parse_source_record(rec)
            total_lines+=len([x for x in str(rec.get('comments') or '').splitlines() if x.strip()])
            for f in parsed:
                con.execute("""INSERT INTO source_comment_facts(source_record_id,family_id,ordinal,fact_kind,event_date,event_type,action_state,label,excerpt,is_current_action,confidence,quality_flag,metadata_json)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                            (rec['id'],rec['family_id'],f['ordinal'],f['fact_kind'],f['event_date'],f['event_type'],f['action_state'],f['label'],f['excerpt'],f['is_current_action'],f['confidence'],f['quality_flag'],json.dumps(f['metadata'],ensure_ascii=False)))
                inserted[f['fact_kind']]+=1
        con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('comment_index_fingerprint',?)",(fingerprint,))
    structured=sum(v for k,v in inserted.items() if k!='context')
    return {'records':len(recs),'facts':sum(inserted.values()),'structured_facts':structured,'comment_lines':total_lines,'kinds':dict(inserted)}


def _fact_rows_for_families(fids: Iterable[str]) -> List[Dict[str, Any]]:
    fids=[x for x in dict.fromkeys(str(x) for x in fids if x)]
    if not fids:return []
    qs=','.join('?' for _ in fids)
    out=rows(f"""SELECT f.*,s.company,s.status,s.task_current,s.deadline,s.deadline_kind,s.fiscal_years,s.administration,s.source_priority,s.source_name
                    FROM source_comment_facts f JOIN source_records s ON s.id=f.source_record_id
                    WHERE f.family_id IN ({qs}) AND s.is_current=1
                    ORDER BY COALESCE(f.event_date,''),f.source_record_id,f.ordinal""",tuple(fids))
    for x in out:
        try:x['metadata']=json.loads(x.get('metadata_json') or '{}')
        except Exception:x['metadata']={}
    return out


def _merge_years(*values: str) -> str:
    ys=[]
    for v in values:
        ys.extend(re.findall(r'(?<!\d)(20\d{2})(?!\d)',str(v or '')))
    return ' · '.join(sorted(dict.fromkeys(ys)))


def _scheduled_signature(x: Dict[str,Any]) -> str:
    u=_norm(x.get('excerpt') or '')
    if 'CLOTURE' in u or 'CLÔTURE' in u:return 'cloture'
    if re.search(r'\bRH2\b',u):return 'rh2'
    if re.search(r'\bRH1\b',u):return 'rh1'
    if 'AUDIENCE' in u:return 'audience'
    if re.search(r'\b(?:RDV|RENDEZ VOUS|VISIO)\b',u):return 'rdv'
    return x.get('event_type') or (x.get('metadata') or {}).get('operational_category') or 'scheduled'


def _semantic_similarity(a: str, b: str) -> float:
    """Similarity used only to collapse wording variants of operational signals."""
    aa=_semantic_text(a);bb=_semantic_text(b)
    if not aa or not bb:return 0.0
    if aa==bb:return 1.0
    ta={x for x in aa.split() if len(x)>2};tb={x for x in bb.split() if len(x)>2}
    jac=len(ta&tb)/max(1,len(ta|tb))
    seq=SequenceMatcher(None,aa,bb,autojunk=False).ratio()
    return max(jac,seq)


def _near_operational_duplicate(a: Dict[str,Any], b: Dict[str,Any]) -> bool:
    """Prudent fuzzy merge: never applies to procedural milestones/rounds."""
    if a.get('family_id')!=b.get('family_id') or a.get('fact_kind')!=b.get('fact_kind'):
        return False
    kind=a.get('fact_kind') or ''
    if kind not in {'next_action','waiting','evidence_gap','evidence_review'}:
        return False
    ma=a.get('metadata') or {};mb=b.get('metadata') or {}
    da=a.get('event_date') or ma.get('deadline_candidate') or ''
    db=b.get('event_date') or mb.get('deadline_candidate') or ''
    if da and db and da!=db:return False
    docs_a=set(ma.get('evidence_documents') or ma.get('documents') or [])
    docs_b=set(mb.get('evidence_documents') or mb.get('documents') or [])
    if docs_a and docs_b and docs_a!=docs_b:return False
    threshold=.88 if kind in {'evidence_gap','evidence_review'} else .92
    return _semantic_similarity(a.get('excerpt') or '',b.get('excerpt') or '')>=threshold


def _dedupe_fact_rows(facts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge repeated tracker facts without collapsing genuine repeated rounds."""
    chosen: Dict[Tuple[Any,...], Dict[str,Any]]={}
    for x in facts:
        meta=x.get('metadata') or {}
        kind=x.get('fact_kind') or ''
        if kind in {'milestone','undated_milestone'} and x.get('event_type') not in {'','suivi'}:
            key=(x.get('family_id'),kind,x.get('event_type'),x.get('event_date') or '',meta.get('semantic_key') if not x.get('event_date') else '')
        elif kind=='scheduled':
            key=(x.get('family_id'),kind,_scheduled_signature(x),meta.get('deadline_candidate') or '',meta.get('semantic_key') if not meta.get('deadline_candidate') else '')
        elif kind=='date_anomaly':
            key=(x.get('family_id'),kind,meta.get('semantic_key') or _semantic_text(x.get('excerpt') or ''))
        else:
            key=(x.get('family_id'),kind,meta.get('semantic_key') or _semantic_text(x.get('excerpt') or ''))
        cur=chosen.get(key)
        if cur is None and kind in {'next_action','waiting','evidence_gap','evidence_review'}:
            # Same operational request can be duplicated across exercise rows with tiny
            # wording changes. Merge only when document/date semantics also agree.
            for candidate in chosen.values():
                if _near_operational_duplicate(candidate,x):
                    cur=candidate
                    break
        if cur is None:
            y=dict(x);y['occurrences']=1;y['fiscal_years_merged']=_merge_years(x.get('fiscal_years') or '');chosen[key]=y;continue
        cur['occurrences']=int(cur.get('occurrences') or 1)+1
        cur['fiscal_years_merged']=_merge_years(cur.get('fiscal_years_merged') or '',x.get('fiscal_years') or '')
        # Prefer the higher-priority / higher-confidence source representation.
        if (int(x.get('source_priority') or 0),float(x.get('confidence') or 0))>(int(cur.get('source_priority') or 0),float(cur.get('confidence') or 0)):
            keep_occ=cur['occurrences'];keep_years=cur['fiscal_years_merged'];cur.update(x);cur['occurrences']=keep_occ;cur['fiscal_years_merged']=keep_years
    return list(chosen.values())


def comment_summary_for_families(fids: Iterable[str], limit: int = 8) -> Dict[str, Any]:
    raw=_fact_rows_for_families(fids);facts=_dedupe_fact_rows(raw)
    if not facts:
        return {'facts':0,'current_actions':0,'open_actions':0,'waiting':0,'evidence_gaps':0,'evidence_reviews':0,'scheduled':0,'comment_signals':0,'stale_signals':0,'waiting_signals':0,'evidence_gap_signals':0,'evidence_review_signals':0,'scheduled_signals':0,'action_signals':0,'resolved_operational':0,'date_anomalies':0,'milestones':0,'undated_milestones':0,'decisions':0,'issues':0,'top_actions':[],'latest_milestones':[],'coverage':0}
    kinds=Counter(x.get('fact_kind') for x in facts)
    actionable=[x for x in facts if _is_open_operational(x)]
    order={'current_action':0,'evidence_gap':1,'evidence_review':2,'waiting':3,'scheduled':4,'next_action':5}
    actionable=sorted(actionable,key=lambda z:(0 if int(z.get('source_priority') or 0)>=100 else 1,order.get(z.get('fact_kind'),9),z.get('deadline') or '9999-99-99',z.get('company') or ''))
    actions=[]
    for x in actionable[:max(limit*3,limit)]:
        actions.append({**{k:x.get(k) for k in ('family_id','company','fact_kind','label','excerpt','action_state','deadline','deadline_kind','administration')},
                        'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '', 'occurrences':x.get('occurrences',1)})
    milestones=[x for x in facts if x.get('fact_kind')=='milestone' and x.get('event_date')]
    milestones=sorted(milestones,key=lambda x:(x.get('event_date') or '',x.get('ordinal') or 0),reverse=True)
    source_lines={(x.get('source_record_id'),(x.get('metadata') or {}).get('line_no')) for x in raw if not x.get('is_current_action')}
    structured_lines={(x.get('source_record_id'),(x.get('metadata') or {}).get('line_no')) for x in raw if x.get('fact_kind') not in {'context'} and not x.get('is_current_action')}
    op_counts=Counter((x.get('metadata') or {}).get('operational_label') for x in facts if x.get('fact_kind') not in {'context'} and (x.get('metadata') or {}).get('operational_label') and (x.get('metadata') or {}).get('operational_label')!='Contexte opérationnel')
    proc_counts=Counter((x.get('metadata') or {}).get('procedure_family') for x in facts if x.get('fact_kind') in {'milestone','undated_milestone'} and (x.get('metadata') or {}).get('procedure_family') and (x.get('metadata') or {}).get('procedure_family')!='Suivi opérationnel')
    return {
        'facts':len(facts),'raw_facts':len(raw),
        'current_actions':sum(1 for x in facts if x.get('fact_kind')=='current_action' and _is_open_operational(x)),
        'open_actions':sum(1 for x in facts if x.get('fact_kind') in {'current_action','next_action'} and _is_open_operational(x)),
        'waiting':sum(1 for x in facts if x.get('fact_kind')=='waiting' and _is_open_operational(x)),
        'evidence_gaps':sum(1 for x in facts if x.get('fact_kind')=='evidence_gap' and _is_open_operational(x)),
        'evidence_reviews':sum(1 for x in facts if x.get('fact_kind')=='evidence_review' and _is_open_operational(x)),
        'scheduled':sum(1 for x in facts if x.get('fact_kind')=='scheduled' and _is_open_operational(x)),
        'comment_signals':sum(1 for x in facts if (x.get('metadata') or {}).get('operational_state')=='signal'),
        'stale_signals':sum(1 for x in facts if (x.get('metadata') or {}).get('operational_state')=='stale'),
        'waiting_signals':sum(1 for x in facts if x.get('fact_kind')=='waiting' and _is_comment_signal(x)),
        'evidence_gap_signals':sum(1 for x in facts if x.get('fact_kind')=='evidence_gap' and _is_comment_signal(x)),
        'evidence_review_signals':sum(1 for x in facts if x.get('fact_kind')=='evidence_review' and _is_comment_signal(x)),
        'scheduled_signals':sum(1 for x in facts if x.get('fact_kind')=='scheduled' and _is_comment_signal(x)),
        'action_signals':sum(1 for x in facts if x.get('fact_kind')=='next_action' and _is_comment_signal(x)),
        'resolved_operational':sum(1 for x in facts if x.get('fact_kind') in _OPER_OPEN_KINDS and (x.get('metadata') or {}).get('operational_state')=='historical'),
        'date_anomalies':kinds['date_anomaly'],
        'milestones':kinds['milestone'],'undated_milestones':kinds['undated_milestone'],'decisions':kinds['decision'],'issues':kinds['issue'],
        'context_lines':kinds['context'],'coverage':round(100*len(structured_lines)/max(1,len(source_lines)),1),
        'top_actions':actions[:limit],
        'top_signals':[{**{k:x.get(k) for k in ('family_id','company','fact_kind','label','excerpt','deadline','deadline_kind','administration')},'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '','state':(x.get('metadata') or {}).get('operational_state'),'reason':(x.get('metadata') or {}).get('resolution_reason','')} for x in facts if _is_comment_signal(x)][:limit],
        'latest_milestones':[{**{k:x.get(k) for k in ('family_id','company','event_date','event_type','label','excerpt','administration')},
                              'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '', 'occurrences':x.get('occurrences',1),
                              'procedure_family':(x.get('metadata') or {}).get('procedure_family',''),
                              'operational_label':(x.get('metadata') or {}).get('operational_label',''),
                              'deadline_candidate':(x.get('metadata') or {}).get('deadline_candidate','')} for x in milestones[:limit]],
        'operational_categories':[{'label':k,'count':v} for k,v in op_counts.most_common(8)],
        'procedure_families':[{'label':k,'count':v} for k,v in proc_counts.most_common(8)],
    }


def alert_detail(kind: str='open_actions', region: str='', sie: str='', inspector: str='', family_id: str='', limit: int=250) -> Dict[str,Any]:
    from .analytics import family_worklist
    wl=family_worklist('');by_id={str(x.get('family_id')):x for x in wl if x.get('family_id')};selected=[]
    for fid,f in by_id.items():
        if family_id and fid!=str(family_id):continue
        if region and (f.get('region') or '')!=region:continue
        if sie and (f.get('sie') or '')!=sie:continue
        if inspector and (f.get('inspector') or '')!=inspector:continue
        selected.append(fid)
    kind_map={
        'open_actions':{'current_action','next_action'},'signals':{'next_action','waiting','evidence_gap','evidence_review','scheduled'},'waiting':{'waiting'},'evidence_gaps':{'evidence_gap','evidence_review'},'scheduled':{'scheduled'},'date_anomalies':{'date_anomaly'},
        'milestones':{'milestone','undated_milestone'},'issues':{'issue'},
        'all':{'current_action','next_action','waiting','evidence_gap','evidence_review','scheduled','date_anomaly','milestone','undated_milestone','decision','issue'},
    }
    allowed=kind_map.get(kind,kind_map['open_actions']);allfacts=_dedupe_fact_rows(_fact_rows_for_families(selected))
    signal_kinds={'signals','waiting','evidence_gaps','scheduled'}
    facts=[x for x in allfacts if x.get('fact_kind') in allowed and ((kind in signal_kinds and _is_comment_signal(x)) or (kind not in signal_kinds and (x.get('fact_kind') not in _OPER_OPEN_KINDS or _is_open_operational(x))))]
    order={'current_action':0,'evidence_gap':1,'evidence_review':2,'waiting':3,'scheduled':4,'next_action':5,'date_anomaly':6,'issue':5,'milestone':6,'undated_milestone':7}
    items=[]
    for x in sorted(facts,key=lambda z:(order.get(z.get('fact_kind'),9),z.get('deadline') or '9999-99-99',-(int(z.get('source_priority') or 0)),z.get('event_date') or '9999-99-99',z.get('company') or '')):
        f=by_id.get(str(x.get('family_id')),{})
        items.append({'family_id':x.get('family_id'),'company':f.get('company') or x.get('company') or x.get('family_id'),
                      'region':f.get('region') or '','sie':f.get('sie') or '','inspector':f.get('inspector') or '',
                      'fact_kind':x.get('fact_kind'),'label':x.get('label') or '','excerpt':x.get('excerpt') or '',
                      'event_date':x.get('event_date') or '','deadline':x.get('deadline') or '','deadline_kind':x.get('deadline_kind') or '',
                      'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '','administration':x.get('administration') or '',
                      'source_name':x.get('source_name') or '','confidence':x.get('confidence'),'occurrences':x.get('occurrences',1),
                      'signal_state':(x.get('metadata') or {}).get('operational_state',''),'signal_reason':(x.get('metadata') or {}).get('resolution_reason','')})
    items=items[:max(1,min(int(limit or 250),500))]
    by_region=Counter(x.get('region') or 'Non localisé' for x in items);by_sie=Counter(x.get('sie') or 'SIE à qualifier' for x in items);by_family=Counter(x.get('family_id') for x in items)
    labels={'open_actions':'Actions structurées','signals':'Signaux commentaires à confirmer','waiting':'Attentes signalées à confirmer','evidence_gaps':'Pièces signalées à obtenir / vérifier','scheduled':'Échéances / événements signalés','date_anomalies':'Dates réellement à revoir','milestones':'Jalons extraits','issues':'Points de vigilance','all':'Alertes et jalons'}
    return {'kind':kind,'label':labels.get(kind,labels['open_actions']),'scope':{'region':region,'sie':sie,'inspector':inspector,'family_id':family_id},
            'count':len(items),'families':len(by_family),'by_region':[{'label':k,'count':v} for k,v in by_region.most_common()],
            'by_sie':[{'label':k,'count':v} for k,v in by_sie.most_common()],'items':items,
            'source_note':'Alertes issues du suivi opérationnel structuré. Elles organisent le travail mais ne remplacent jamais une preuve fiscale ou juridique.'}


def family_comment_intelligence(fid: str) -> Dict[str,Any]:
    summary=comment_summary_for_families([fid],limit=20);facts=_dedupe_fact_rows(_fact_rows_for_families([fid]))
    summary['evidence_items']=[{**{k:x.get(k) for k in ('source_record_id','fact_kind','label','excerpt','action_state','deadline','deadline_kind','administration','confidence')},
                                'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '', 'occurrences':x.get('occurrences',1)} for x in facts if x.get('fact_kind')=='evidence_gap' and _is_open_operational(x)][:20]
    summary['evidence_review_items']=[{**{k:x.get(k) for k in ('source_record_id','fact_kind','label','excerpt','action_state','deadline','deadline_kind','administration','confidence')},
                                       'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '', 'occurrences':x.get('occurrences',1)} for x in facts if x.get('fact_kind')=='evidence_review' and _is_open_operational(x)][:20]
    summary['date_quality']=[{**{k:x.get(k) for k in ('source_record_id','excerpt','quality_flag','administration')},'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or ''} for x in facts if x.get('fact_kind')=='date_anomaly'][:20]
    summary['waiting_items']=[{**{k:x.get(k) for k in ('label','excerpt','deadline','administration')},'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or ''} for x in facts if x.get('fact_kind')=='waiting' and _is_open_operational(x)][:20]
    summary['issue_items']=[{**{k:x.get(k) for k in ('label','excerpt','administration')},'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or ''} for x in facts if x.get('fact_kind')=='issue'][:20]
    summary['scheduled_items']=[{**{k:x.get(k) for k in ('label','excerpt','administration')},'deadline':(x.get('metadata') or {}).get('deadline_candidate',''),'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or ''} for x in facts if x.get('fact_kind')=='scheduled' and _is_open_operational(x)][:20]
    summary['resolved_items']=[{'fact_kind':x.get('fact_kind'),'label':x.get('label'),'excerpt':x.get('excerpt'),'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '','reason':(x.get('metadata') or {}).get('resolution_reason',''),'resolved_by':(x.get('metadata') or {}).get('resolved_by',{})} for x in facts if x.get('fact_kind') in _OPER_OPEN_KINDS and (x.get('metadata') or {}).get('operational_state')=='historical'][:30]
    summary['signal_items']=[{'fact_kind':x.get('fact_kind'),'label':x.get('label'),'excerpt':x.get('excerpt'),'deadline':(x.get('metadata') or {}).get('deadline_candidate',''),'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '','state':(x.get('metadata') or {}).get('operational_state'),'reason':(x.get('metadata') or {}).get('resolution_reason','')} for x in facts if _is_comment_signal(x)][:30]
    summary['timeline']=[{**{k:x.get(k) for k in ('source_record_id','event_date','event_type','label','excerpt','administration','confidence')},
                          'fiscal_years':x.get('fiscal_years_merged') or x.get('fiscal_years') or '',
                          'procedure_family':(x.get('metadata') or {}).get('procedure_family',''),'operational_category':(x.get('metadata') or {}).get('operational_category',''),
                          'operational_label':(x.get('metadata') or {}).get('operational_label',''),'documents':(x.get('metadata') or {}).get('documents',[]),
                          'issues':(x.get('metadata') or {}).get('issues',[]),'deadline_candidate':(x.get('metadata') or {}).get('deadline_candidate',''),
                          'occurrences':x.get('occurrences',1)}
                         for x in sorted([z for z in facts if z.get('fact_kind')=='milestone'],key=lambda z:(z.get('event_date') or '',z.get('ordinal') or 0),reverse=True)[:40]]
    summary['source_note']='Lecture structurée du suivi opérationnel Excel/TXT. Le moteur distingue actes procéduraux, actions, attentes, pièces, événements planifiés, décisions, points de vigilance et vraies anomalies de date. Les instructions anciennes sont conservées mais neutralisées des alertes ouvertes dès qu’une étape postérieure montre que le dossier a progressé ; aucun commentaire n’est transformé en preuve fiscale ou juridique.'
    return summary


def self_test() -> Dict[str,Any]:
    tests=[]
    def add(name,ok,detail=''):tests.append({'name':name,'ok':bool(ok),'detail':str(detail)})
    sample={'status':'CTX-TA','task_current':'Rédaction mémoire','deadline':'30/10/2026','comments':"23/07/2026 : demande de maintien de requête\nATTENDONS LE COURRIER RECAP\nManque DTJ\n27/041/2026 : courrier"}
    parsed=parse_source_record(sample);kinds=Counter(x['fact_kind'] for x in parsed)
    add('Étape en cours structurée',kinds['current_action']==1,kinds)
    add('Jalon daté reconnu',kinds['milestone']>=1,kinds)
    add('Attente reconnue sans faux jalon',kinds['waiting']>=1,kinds)
    add('Pièce manquante reconnue',kinds['evidence_gap']>=1,kinds)
    add('Date malformée jamais corrigée silencieusement',kinds['date_anomaly']>=1,kinds)
    p2=parse_source_record({'status':'RPC-DIC','comments':'26/06/24 : réponse DIC\nAttention contrôle fiscal en cours sur 20/21/22'})
    add('Date courte 26/06/24 reconnue comme 2024-06-26',any(x.get('event_date')=='2024-06-26' and x.get('event_type')=='reponse_dic' for x in p2),[(x['fact_kind'],x['event_date'],x['event_type']) for x in p2])
    add('Suite exercices 20/21/22 non classée comme anomalie date',not any(x.get('fact_kind')=='date_anomaly' for x in p2),[(x['fact_kind'],x['excerpt']) for x in p2])
    p3=parse_source_record({'status':'RPC-DIC','comments':'DIC adressée le 24/06/2024 - SIE Marseille - DTJ envoyés par courriel le 22/07/2024 - Réponse complémentaire à adresser dans les meilleurs délais.'})
    add('Ligne composée éclatée en faits utiles',sum(1 for x in p3 if x.get('fact_kind')!='context')>=2,[(x['fact_kind'],x['excerpt']) for x in p3])
    p4=parse_source_record({'status':'CTX-TA','comments':'Rejet daté du 23/10/2024, reçu par courriel le 14/11/2024 (DL 15/01/2025).'})
    add('Réception explicite utilisée comme date opérationnelle',any(x.get('event_date')=='2024-11-14' for x in p4),[(x['event_date'],x['event_type']) for x in p4])
    p5=parse_source_record({'status':'CTX-TA','comments':'Reçu contrats et factures (à vérifier par avocat)'})
    add('Pièce reçue à vérifier distincte d’une pièce manquante',any(x.get('fact_kind')=='evidence_review' for x in p5) and not any(x.get('fact_kind')=='evidence_gap' for x in p5),[(x['fact_kind'],x['excerpt']) for x in p5])
    p6=parse_source_record({'status':'','comments':"L'activité de la société ne répond pas aux conditions du bénéfice du dispositif."})
    add('« ne répond pas aux conditions » ne crée pas une fausse attente',not any(x.get('fact_kind')=='waiting' for x in p6),[(x['fact_kind'],x['excerpt']) for x in p6])
    p7=parse_source_record({'status':'RPC-DIC','comments':'DIC générale du 7/05/2024 - réponse envoyée le 06/06/24'})
    add('Réponse DIC d’une ligne composée garde le contexte procédural',any(x.get('event_type')=='reponse_dic' and x.get('event_date')=='2024-06-06' for x in p7),[(x['event_type'],x['event_date'],x['excerpt']) for x in p7])
    p8=parse_source_record({'status':'CTX-TA','comments':'18/12/2024 - rejet de la réclamation'})
    add('Date préfixe reste attachée à son acte',len(p8)==1 and p8[0].get('event_date')=='2024-12-18' and p8[0].get('event_type')=='rejet_rpc',[(x['fact_kind'],x['event_date'],x['event_type'],x['excerpt']) for x in p8])
    p9=parse_source_record({'status':'','comments':'Mail envoyé à M REVERDY pour demander info avancement traitement du dossier'})
    add('Action déjà envoyée non remontée comme action ouverte',not any(x.get('fact_kind')=='next_action' for x in p9),[(x['fact_kind'],x['action_state']) for x in p9])
    p10=parse_source_record({'status':'CONTRÔLE FISCAL','comments':'Prochain RDV AF le 25/11/2099'})
    add('Événement planifié distinct d’un jalon réalisé',any(x.get('fact_kind')=='scheduled' and (x.get('metadata') or {}).get('deadline_candidate')=='2099-11-25' for x in p10),[(x['fact_kind'],x['event_date'],(x.get('metadata') or {}).get('deadline_candidate')) for x in p10])
    p11=parse_source_record({'status':'CTX-TA','task_current':'Rédaction mémoire','comments':'FAIRE RELANCE COURRIEL'})
    add('Étape structurée prioritaire sur instruction libre',any(x.get('fact_kind')=='current_action' and (x.get('metadata') or {}).get('operational_state')=='open' for x in p11) and any(x.get('fact_kind')=='next_action' and (x.get('metadata') or {}).get('operational_state')=='signal' for x in p11),[(x['fact_kind'],(x.get('metadata') or {}).get('operational_state')) for x in p11])
    p12=parse_source_record({'status':'CTX-TA','comments':'FAIRE RELANCE COURRIEL\n13/07/2026 : réception de documents complémentaires'})
    add('Instruction ancienne neutralisée par étape postérieure',any(x.get('fact_kind')=='next_action' and (x.get('metadata') or {}).get('operational_state')=='historical' for x in p12),[(x['fact_kind'],(x.get('metadata') or {}).get('operational_state'),x['excerpt']) for x in p12])
    p13=parse_source_record({'status':'CTX-TA','lastdate':'03/08/2026 : demande de pièces pour compléter l’instruction\n28/10/2024 : mémoire en défense AF'})
    add('LASTDATE multiligne non fusionné artificiellement',len([x for x in p13 if (x.get('metadata') or {}).get('origin')=='lastdate'])==2,[(x['fact_kind'],x['event_type'],x['excerpt']) for x in p13])
    p14=parse_source_record({'status':'CTX-TA','comments':'Mail de Mouad comprenant DTJ correctives (à vérifier par avocat)'})
    add('Mail avec pièce à vérifier = revue, pas pièce manquante',any(x.get('fact_kind')=='evidence_review' for x in p14) and not any(x.get('fact_kind')=='evidence_gap' for x in p14),[(x['fact_kind'],x['excerpt']) for x in p14])
    fuzzy=[
        {'family_id':'FAM_X','fact_kind':'evidence_gap','event_type':'suivi','event_date':'','excerpt':'Un dossier justificatif dont vous trouverez le modèle ainsi que la notice et me faire parvenir les pièces justificatives correspondantes.','fiscal_years':'2022','source_priority':60,'confidence':.9,'metadata':{'semantic_key':_semantic_text('Un dossier justificatif dont vous trouverez le modèle ainsi que la notice et me faire parvenir les pièces justificatives correspondantes.'),'evidence_documents':['pièces justificatives']}},
        {'family_id':'FAM_X','fact_kind':'evidence_gap','event_type':'suivi','event_date':'','excerpt':'Un dossier justificatif avec un modèle ainsi que la notice et me faire parvenir les pièces justificatives correspondantes.','fiscal_years':'2023','source_priority':60,'confidence':.9,'metadata':{'semantic_key':_semantic_text('Un dossier justificatif avec un modèle ainsi que la notice et me faire parvenir les pièces justificatives correspondantes.'),'evidence_documents':['pièces justificatives']}},
    ]
    fuzzy_dedup=_dedupe_fact_rows(fuzzy)
    add('Variantes sémantiques d’une même demande regroupées',len(fuzzy_dedup)==1 and fuzzy_dedup[0].get('occurrences')==2 and fuzzy_dedup[0].get('fiscal_years_merged')=='2022 · 2023',[(x.get('occurrences'),x.get('fiscal_years_merged')) for x in fuzzy_dedup])
    actual=rows('SELECT fact_kind,COUNT(*) n FROM source_comment_facts GROUP BY fact_kind');cnt={x['fact_kind']:x['n'] for x in actual}
    add('Corpus matérialisé',sum(cnt.values())>100,sum(cnt.values()))
    add('Actions et attentes réelles exploitables',cnt.get('current_action',0)+cnt.get('next_action',0)+cnt.get('waiting',0)>20,cnt)
    add('Lexique procédural cohérent',_label_for('milestone','taxpayer_observations','OC')=='Observations du contribuable',_label_for('milestone','taxpayer_observations','OC'))
    add('Étapes opérationnelles qualifiées',_operational_category('RDV visio avec inspecteur')[0]=='hearing_meeting',_operational_category('RDV visio avec inspecteur'))
    priority=rows("""SELECT f.fact_kind,f.event_type,f.excerpt FROM source_comment_facts f JOIN source_records s ON s.id=f.source_record_id
                    WHERE s.source_name='SUIVI_OPERATIONNEL_PRIORITAIRE' AND s.is_current=1""")
    ptypes={x.get('event_type') for x in priority if x.get('event_type')}
    add('Suivi prioritaire réellement structuré',len(priority)>=450,len(priority))
    expected={'ordonnance_cloture','recours_hierarchique_2','mise_en_demeure','appel_caa','amr','proposition_rectification'}
    add('Jalons 2026 couverts par le corpus',expected.issubset(ptypes),sorted(expected-ptypes))
    add('Actions du suivi prioritaire exploitables',sum(1 for x in priority if x.get('fact_kind') in {'current_action','next_action','waiting','evidence_gap','evidence_review'})>=45,sum(1 for x in priority if x.get('fact_kind') in {'current_action','next_action','waiting','evidence_gap','evidence_review'}))
    # False-positive regression: valid short dates must no longer pollute date anomalies.
    bad_short=rows("""SELECT f.excerpt FROM source_comment_facts f JOIN source_records s ON s.id=f.source_record_id
                      WHERE f.fact_kind='date_anomaly' AND s.is_current=1 AND f.excerpt GLOB '*[0-9]/[0-9][0-9]/[0-9][0-9]*'""")
    add('Dates courtes valides hors file anomalies',len(bad_short)<=3,len(bad_short))
    drill=alert_detail('open_actions')
    add('Alertes décomposables Région / SIE / dossier',drill.get('count',0)>0 and bool(drill.get('items')) and bool(drill.get('by_region')),f"{drill.get('count',0)} alerte(s) · {drill.get('families',0)} dossier(s)")
    return {'ok':all(x['ok'] for x in tests),'passed':sum(1 for x in tests if x['ok']),'total':len(tests),'tests':tests}
