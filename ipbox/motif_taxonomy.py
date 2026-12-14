"""Taxonomie de lecture des motifs : non juridique, sans effacement des libellés.

Les familles regroupent l'AFFICHAGE, sans confondre conditions d'éligibilité,
Nexus et calcul du résultat net. Une simple mention du suivi n'est jamais un
motif de rejet confirmé.
"""
from __future__ import annotations
import re
import unicodedata

FAMILIES = ('Technique', 'Financier', 'Procédural')
UNQUALIFIED = 'À qualifier'
AXIS_LABELS = dict(zip(FAMILIES, ('Technique / éligibilité', 'Financier / valorisation', 'Procédural / documentaire')))
RD_GROUP = 'R&D et lien dépenses-actif'
MOTIF_GROUPS = {
    RD_GROUP: ('R&D éligible', 'Nexus / lien dépenses-actif'),
    'Revenus de concession et ventilation': ('Nature des revenus / concession', 'Ventilation des revenus'),
}

def _norm(value):
    s=unicodedata.normalize('NFKD',str(value or ''))
    s=''.join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r'\s+',' ',s).strip()

def group_for(category: str) -> str:
    original=str(category or '').strip()
    key=_norm(original)
    if not key:return 'À qualifier'
    if 'rd et lien depenses' in key or 'r&d et lien depenses' in key or 'r&d et lien depenses' in key:
        return RD_GROUP
    if 'revenus de concession et ventilation' in key:return 'Revenus de concession et ventilation'
    # Classer un sous-motif juridique dans une famille de navigation, sans le
    # fusionner avec un autre sous-motif au niveau de la preuve ni de la décision.
    if any(x in key for x in ('nexus','cir/cii','cir / cii','lien depenses-actif','lien depenses actif','lien direct entre la r&d','lien direct entre la rd','rd eligible','r&d eligible','recherche et developpement')):
        return RD_GROUP
    if any(x in key for x in ('ventilation des revenus','ventilation du revenu','nature des revenus','revenus de concession','revenus eligibles','repartition des revenus','royalties','redevances de concession')):
        return 'Revenus de concession et ventilation'
    return original

def group_members(group: str) -> tuple[str,...]:
    if group == 'R&D et lien dépenses–actif (Nexus)':group = RD_GROUP
    return MOTIF_GROUPS.get(group,(group,))


def project_motif(category: str, submotive: str = '', fact: str = '') -> dict:
    """Navigation of existing facts, never a new validation or a legal conclusion.

    Documentary insufficiency is transversal. Only its stated subject determines
    its navigation families; a generic request for annexes remains unqualified.
    Several explicit subjects may place the same observation in several families.
    The source category, fact and observation identity are never rewritten.
    """
    key = _norm(category)
    documentary = bool(re.search(r'justificatif|tracabilit|\bpreuves?\b', key))
    subject = _norm(' '.join((str(submotive or ''), str(fact or '')))) if documentary else key
    technical = bool(re.search(r'originalit|droit d.auteur|\br\s*&?\s*d\b|recherche|nexus|verrou|frascati|eligib|techniqu|personnel|chercheur|developpement experimental|lien.{0,20}depenses.{0,8}actif', subject))
    financial = bool(re.search(r'revenu|concession|redevance|ventilat|valoris|calcul|coheren|resultat net|comptab|assiette|marge|taux|charges?|materiel|outillage|factur', subject))
    procedural = bool(re.search(r'option|recevab|delai|prescri|declarat|formal|procedur', subject))
    families = [family for family, found in zip(FAMILIES, (technical, financial, procedural)) if found] or [UNQUALIFIED]
    group = group_for(category)
    subjects = []
    if documentary:
        if re.search(r'personnel|chercheur|qualification|fonctions?', subject):
            subjects.append('personnel et travaux de R&D')
        elif technical:
            subjects.append('originalité de l’actif' if re.search(r'originalit|droit d.auteur', subject) else 'R&D et lien dépenses-actif')
        if financial:
            subjects.append('revenus et contrats de concession' if re.search(r'revenu|concession|redevance|ventilat', subject) else 'dépenses et calculs')
        if procedural:subjects.append('option, recevabilité et délais')
        group = 'Justificatifs — ' + (' ; '.join(subjects) if subjects else 'objet à préciser')
    return {'families': families, 'axes': [AXIS_LABELS.get(f, f) for f in families],
            'group': group, 'display_label': group, 'documentary': documentary,
            'classification_basis': 'objet_documenté' if documentary and subjects else 'objet_à_préciser' if documentary else 'catégorie_source'}


def primary_axis(category: str, submotive: str = '', fact: str = '', *, short: bool = False) -> str:
    """Compatibility for places requiring one axis; ambiguous attribution stays open."""
    value = project_motif(category, submotive, fact)
    if len(value['families']) != 1:return UNQUALIFIED
    return value['families'][0] if short else value['axes'][0]


def rejection_classification(category: str, submotive: str = '', fact: str = '', manual_axis: str = '') -> dict:
    """One statistical axis per observation, independent of navigation families.

    A category supplies the ground; documentary grounds need an explicit subject.
    Ambiguous subjects remain available for consultant qualification. No source
    category, fact or legacy navigation tag is changed by this read-only projection.
    """
    if not isinstance(manual_axis, str) or manual_axis not in ('', *FAMILIES):
        raise ValueError('Axe de rejet attendu : Technique, Financier, Procédural ou automatique (valeur vide).')
    key = _norm(category)
    documentary = bool(re.search(r'justificatif|tracabilit|\bpreuves?\b|documentaire', key))
    subject = _norm(' '.join((str(submotive or ''), str(fact or '')))) if documentary else key
    procedural = bool(re.search(r'\boptions?\b|recevab|delai|prescri|declarat|form[ae]l|procedur|date de depot', subject))
    if manual_axis:
        return {'axis': manual_axis, 'basis': 'manual', 'reason': 'Qualification explicite du consultant.', 'procedural': procedural}

    nexus = bool(re.search(r'nexus|lien.{0,25}depenses.{0,12}actif|lien direct entre la r&?d', subject))
    # R&D mentioned as the numerator/subject of a Nexus calculation does not
    # itself create an additional technical rejection.
    technical_pattern = r'originalit|droit d.auteur|verrou|frascati|techniqu|personnel|chercheur|qualification|fonctions?|developpement experimental'
    technical = bool(re.search(technical_pattern, subject))
    if not nexus:
        technical = technical or bool(re.search(r'\br\s*&?\s*d\b|recherche', subject))
    financial = nexus or bool(re.search(r'revenu|concession|redevance|ventilat|valoris|calcul|coheren|resultat net|comptab|assiette|marge|taux|charges?|materiel|outillage|factur', subject))
    if not financial:
        technical = technical or bool(re.search(r'eligib', subject))
    # An explicit Nexus category is financial even if its label mentions R&D.
    if nexus and not documentary:
        axes = ['Financier']
    else:
        axes = [axis for axis, found in zip(FAMILIES, (technical, financial, procedural)) if found]
    if len(axes) == 1:
        return {'axis': axes[0], 'basis': 'documented_subject' if documentary else 'category',
                'reason': 'Objet documenté univoque du justificatif.' if documentary else 'Catégorie du motif source.',
                'procedural': procedural}
    return {'axis': UNQUALIFIED, 'basis': 'unqualified',
            'reason': 'Plusieurs objets de rejet : qualification du consultant requise.' if axes else 'Objet du rejet insuffisamment précisé.',
            'procedural': procedural}


def matches_motif(value: dict, selected: str) -> bool:
    """Accept both raw category bookmarks and current navigation subthemes."""
    return not selected or selected in (value.get('category'), value.get('group'))

def _split(value):
    if not value:return []
    if isinstance(value,(tuple,list)):
        return [piece for x in value for piece in _split(x)]
    return [x.strip(' .•-') for x in re.split(r'\s+[·•|]\s+|\n+|\s*;\s*',str(value)) if x.strip(' .•-')]

def summarize(labels, max_groups=3):
    """Synthèse canonique, avec détail et surplus séparés; aucune validation induite."""
    groups={}
    for raw in _split(labels):
        group=group_for(raw)
        if group not in groups:groups[group]=[]
        if _norm(raw) not in {_norm(x) for x in groups[group]}:groups[group].append(raw)
    keys=list(groups)
    return {'groups':keys[:max_groups], 'all_groups':keys, 'details':groups,
            'additional':max(0,len(keys)-max_groups), 'total_groups':len(keys)}
