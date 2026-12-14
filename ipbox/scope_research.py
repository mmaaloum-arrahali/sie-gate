"""Documentary scope research. Observed outcomes are never individual predictions."""
from collections import defaultdict
import json
import re
import unicodedata

from .procedure_truth import normalize_procedure, year_tokens
from .question_intelligence import extract_requests, question_signature
from .document_lessons import TOPICS, load_lessons, topic_summaries, document_positions, normalized_quote


AXES = {'all', 'sie', 'inspector', 'direction', 'region', 'sector', 'activity',
        'company', 'question', 'city', 'tribunal', 'consultant', 'group', 'outcome'}
ACTORS = {'sie', 'inspector', 'direction'}
EXCLUDED_SCHEMES = {'CIR', 'CIR/CF', 'CIR/IPBOX_ambigu', 'IS_non_qualifie'}


def _norm(value):
    value = unicodedata.normalize('NFKD', str(value or ''))
    return re.sub(r'[^a-z0-9]+', ' ', ''.join(x for x in value if not unicodedata.combining(x)).lower()).strip()


def _match(value, query):
    terms = _norm(query).split()
    return bool(terms) and all(t in _norm(value) for t in terms)


def _known_amount(record):
    return record.get('source_type') == 'human_edit' or any(float(record.get(k) or 0) > 0 for k in
        ('is_gain_claimed', 'is_gain_at_risk', 'is_gain_redressed', 'is_gain_accepted', 'is_gain_refunded'))


def _procedure(record):
    result = normalize_procedure(record.get('procedure_type') or record.get('procedure'))
    if result:
        return result
    stage = str(record.get('phase') or record.get('stage_code') or '')
    return next((kind for prefix, kind in [('rpc_', 'RPC'), ('cf_', 'CF'), ('dic_', 'DIC'),
                                           ('ta_', 'CONTENTIEUX'), ('caa_', 'CONTENTIEUX')]
                 if stage.startswith(prefix)), '')


def _in_context(record, year, procedure):
    return (not year or year in year_tokens(record.get('fiscal_years'))) and (
        not procedure or _procedure(record) == procedure)


def _fields(record, family=False):
    from .admin_units import normalize_sie
    activity = record.get('activity') or {}
    if not isinstance(activity, dict):
        activity = {}
    return {
        'sie': record.get('sie') or record.get('manual_sie') or normalize_sie(record.get('administration') or ''),
        'inspector': record.get('inspector') or record.get('manual_inspector') or '',
        'direction': record.get('control_direction') or record.get('manual_control_direction') or record.get('service') or
                     (record.get('administration') if not normalize_sie(record.get('administration') or '') else '') or '',
        'region': record.get('region') or record.get('learning_region') or '',
        'city': record.get('city') or record.get('service_city') or '',
        'tribunal': record.get('tribunal') or record.get('manual_tribunal') or '',
        'consultant': record.get('consultant_in_charge') or '',
        'group': record.get('group_name') or '',
        'outcome': record.get('outcome') or record.get('issue_outcome') or '',
        'company': ' '.join(str(record.get(k) or '') for k in ('company', 'company_display', 'siren', 'group_name')),
        'sector': ' '.join(str(activity.get(k) or '') for k in ('division', 'sector')),
        'activity': ' '.join(str(activity.get(k) or '') for k in ('code', 'label')),
    }


def _json(value):
    if isinstance(value, dict):
        return value
    try:
        return json.loads(value or '{}')
    except (ValueError, TypeError):
        return {}


def _questions(documents, pages, reviews):
    items = []
    seen = set()
    for doc in documents:
        if doc.get('fiscal_scheme') in EXCLUDED_SCHEMES or doc.get('source_quality') == 'taxpayer_submission':
            continue
        did = doc['document_id']
        stored = _json(doc.get('structured_json')).get('question_requests')
        source_pages = pages.get(did)
        result = extract_requests(source_pages, doc.get('phase') or '', doc.get('filename') or '') if source_pages else stored or {}
        if not result.get('applicable'):
            continue
        for q in result.get('questions') or []:
            schemes = q.get('dispositifs') or ['PÉRIMÈTRE NON PRÉCISÉ']
            if 'IP_BOX' not in schemes and any(s in schemes for s in ('CIR', 'CII', 'AUTRE')):
                continue
            scheme = 'IP_BOX' if 'IP_BOX' in schemes else 'PÉRIMÈTRE NON PRÉCISÉ'
            for theme in q.get('themes') or ['Autres éléments demandés']:
                signature = question_signature(did, q.get('page', 0), theme, scheme, q.get('passage', ''))
                verdict = reviews.get(signature, {}).get('verdict') or 'non validé'
                if verdict in ('rejected', 'excluded', 'dismissed') or signature in seen:
                    continue
                seen.add(signature)
                items.append({'document_id': did, 'case_id': doc.get('case_id'), 'family_id': doc['family_id'],
                              'filename': doc.get('filename') or '', 'page': q.get('page', 0),
                              'theme': theme, 'scheme': scheme, 'passage': q.get('passage') or '',
                              'validation': verdict, 'attribution': 'direct', 'sie': doc.get('sie') or '',
                              'inspector': doc.get('inspector') or '', 'direction': doc.get('service') or '',
                              'procedure': _procedure(doc), 'fiscal_years': doc.get('fiscal_years') or '',
                              'signature': signature})
    return items


def _status(family, year='', procedure='', allowed_procedures=None):
    if any(not year or year in year_tokens(x.get('fiscal_year'))
           for x in family.get('research_financial_conflicts') or []):
        return 'unknown'
    states = family.get('year_states') or {}
    relevant = []
    for y, state in states.items():
        p = state.get('procedural') or {}
        kind = normalize_procedure(p.get('procedure'))
        if year and str(y) != year or procedure and kind != procedure:
            continue
        if allowed_procedures is not None and kind not in allowed_procedures:
            continue
        relevant.append(p)
    if not relevant:
        if not year and not procedure and allowed_procedures is None:
            if family.get('lifecycle') == 'en_cours':
                return 'ongoing'
            if family.get('lifecycle') == 'cloture':
                return {'favorable': 'favorable', 'favorable_partiel': 'partial', 'defavorable': 'unfavorable'}.get(family.get('outcome'), 'unknown')
        return 'unknown'
    if any(p.get('kind') in ('open', 'contentious') or p.get('terminal') is False for p in relevant):
        return 'ongoing'
    if not all(p.get('terminal') and p.get('kind') == 'closed' for p in relevant):
        return 'unknown'
    outcomes = {p.get('outcome') for p in relevant}
    if outcomes == {'favorable'}:
        return 'favorable'
    if outcomes == {'defavorable'}:
        return 'unfavorable'
    if outcomes <= {'favorable', 'favorable_partiel', 'defavorable'}:
        return 'partial'
    return 'unknown'


def _cohort(label, families, documents, year, procedure, procedures_by_family=None, actor_axis='', actor_value='', actor_contexts=None, context_pairs=None):
    counts = {key: 0 for key in ('favorable', 'partial', 'unfavorable', 'ongoing', 'unknown')}
    documented = 0
    ids = []
    for f in families:
        fid = f['family_id']
        scoped_family = f
        actor_facts = []
        if context_pairs is not None:
            scoped_family = {**f, 'year_states': {y: state for y, state in (f.get('year_states') or {}).items()
                             if (str(y), normalize_procedure((state.get('procedural') or {}).get('procedure')))
                             in context_pairs.get(fid, set())}}
        if actor_axis:
            actor_facts = [r for r in (actor_contexts or {}).get(fid, []) if _match(_fields(r).get(actor_axis, ''), actor_value)]
            pairs = {(y, _procedure(r)) for r in actor_facts for y in year_tokens(r.get('fiscal_years')) if _procedure(r)}
            scoped_family = {**f, 'year_states': {y: state for y, state in (f.get('year_states') or {}).items()
                             if (str(y), normalize_procedure((state.get('procedural') or {}).get('procedure'))) in pairs}}
        status = _status(scoped_family, year, procedure, procedures_by_family.get(fid) if procedures_by_family is not None else None)
        if actor_axis and not scoped_family.get('year_states'):
            status = 'unknown'
        if context_pairs is not None and not scoped_family.get('year_states'):
            status = 'unknown'
        relevant = [(str(y), normalize_procedure(p.get('procedure')), p.get('outcome'))
                    for y, state in (scoped_family.get('year_states') or {}).items()
                    for p in [state.get('procedural') or {}]
                    if (not year or str(y) == year) and (not procedure or normalize_procedure(p.get('procedure')) == procedure)
                    and (procedures_by_family is None or normalize_procedure(p.get('procedure')) in procedures_by_family.get(fid, set()))]
        decisions = [d for d in documents if d['family_id'] == fid and d.get('validated') and
                     d.get('fiscal_scheme') not in EXCLUDED_SCHEMES and
                     d.get('source_quality') in ('decision_admin', 'decision_judiciaire', 'human_validated_document', 'human_validated') and
                     d.get('outcome') in ('favorable', 'favorable_partiel', 'defavorable')]
        proven = []
        attributed_closures = []
        for y, proc, outcome in relevant:
            same_context = [d for d in decisions if y in year_tokens(d.get('fiscal_years')) and _procedure(d) == proc]
            proof = [d for d in same_context if d.get('outcome') == outcome and
                     (not actor_axis or _match(_fields(d).get(actor_axis, ''), actor_value))]
            tracked = [r for r in actor_facts if not r.get('document_id') and
                       y in year_tokens(r.get('fiscal_years')) and _procedure(r) == proc and
                       (r.get('issue_outcome') or r.get('outcome')) == outcome and
                       re.search(r'clos|accept|rejet|decision|refus', _norm(r.get('stage_code') or r.get('status') or ''))]
            proven.append(bool(proof))
            attributed_closures.append(bool(proof or (not same_context and tracked)))
        if actor_axis and status in ('favorable', 'partial', 'unfavorable') and not (attributed_closures and all(attributed_closures)):
            status = 'unknown'
        counts[status] += 1
        ids.append(fid)
        if status in ('favorable', 'partial', 'unfavorable') and proven and all(proven):
            documented += 1
    closed = sum(counts[k] for k in ('favorable', 'partial', 'unfavorable'))
    return {'label': label, 'total': len(ids), 'closed': closed, **counts,
            'rate': round(100 * counts['favorable'] / closed, 1) if closed else None,
            'documented_closed': documented, 'small_sample': closed < 5, 'family_ids': ids,
            'family_names': {f['family_id']: f.get('company') or 'Dossier' for f in families},
            'method_note': 'Part des dossiers entièrement favorables parmi les dossiers clos du contexte retenu ; admissions partielles séparées. '
                           'Les clôtures proviennent du suivi annuel structuré, pas uniquement des PDF. '
                           'Chaque dossier compte une fois. Les dossiers ouverts et les issues inconnues sont exclus du dénominateur. '
                           'Les issues attribuées à un acteur exigent un fait de clôture portant cet acteur dans le même exercice et la même procédure. '
                           'Historique descriptif, sans probabilité individuelle de succès.'}


def build_research(families, documents, *, source_records=(), events=(), financials=(), pages=None,
                   question_reviews=(), lessons=(), lesson_reviews=None, axis='all', value='', year='', procedure='', naf_code=''):
    if axis not in AXES:
        raise ValueError('Axe de recherche inconnu.')
    raw_procedure = str(procedure or '')
    procedure = normalize_procedure(raw_procedure)
    if raw_procedure and not procedure:
        raise ValueError('Procédure non reconnue.')
    if year and not re.fullmatch(r'20\d{2}', str(year)):
        raise ValueError('Exercice attendu sur quatre chiffres.')
    value = str(value or '').strip()[:250]
    year = str(year or '')
    fam_by = {f['family_id']: f for f in families}
    documents = [d for d in documents if d.get('family_id') in fam_by]
    contexts = defaultdict(list)
    # Financial rollups inherit current family actors; they establish monetary context only.
    financial_contexts = [{k: r.get(k) for k in ('family_id', 'fiscal_years', 'procedure_type', 'procedure', 'stage_code')}
                          for r in financials]
    for record in [*documents, *source_records, *events, *financial_contexts]:
        if record.get('family_id') in fam_by and _in_context(record, year, procedure):
            contexts[record['family_id']].append(record)
    eligible = {}
    for fid, f in fam_by.items():
        activity = f.get('activity') or {}
        if naf_code and naf_code not in (activity.get('code'), str(activity.get('version')) + ':' + str(activity.get('code'))):
            continue
        if (year or procedure) and not contexts[fid]:
            continue
        eligible[fid] = f
    docs = [d for d in documents if d['family_id'] in eligible and _in_context(d, year, procedure)]
    all_questions = _questions(docs, pages or {}, {r['signature']: r for r in question_reviews})
    for question in all_questions:
        question['company'] = eligible[question['family_id']].get('company') or ''
    reviewed_requests = [e for e in lessons if e['kind'] == 'request']
    for q in all_questions:
        if q['scheme'] == 'PÉRIMÈTRE NON PRÉCISÉ' and any(
            (q['document_id'], q['page']) == (e['document_id'], e['page']) and
            (normalized_quote(e['quote']) in normalized_quote(q['passage']) or
             normalized_quote(q['passage']) in normalized_quote(e['quote'])) for e in reviewed_requests):
            q['scheme'] = 'IP_BOX'
            q['validation'] = 'lecture_documentaire_assistant'
    # General FEC/accounting formalities remain accessible, but cannot become
    # IP BOX lessons or make unrelated companies look substantively comparable.
    questions = [q for q in all_questions if q['scheme'] == 'IP_BOX' and q['theme'] != 'Autres éléments demandés']
    general_questions = [q for q in all_questions if q not in questions]
    doc_ids = {d['document_id'] for d in docs}
    scoped_lessons = [dict(e) for e in lessons if e['document_id'] in doc_ids and e['family_id'] in eligible
                     and _in_context(e, year, procedure)]
    for entry in scoped_lessons:
        entry['company'] = eligible[entry['family_id']].get('company') or entry.get('company') or ''
    lessons_by = defaultdict(list)
    for entry in scoped_lessons:
        lessons_by[entry['family_id']].append(entry)
    questions_by = defaultdict(list)
    for q in questions:
        q['company'] = eligible[q['family_id']].get('company') or ''
        questions_by[q['family_id']].append(q)
    option_members = defaultdict(set)
    option_labels = {}
    for fid, f in eligible.items():
        for source in [f, *contexts[fid]]:
            for name, raw in _fields(source, source is f).items():
                if raw and len(str(raw)) < 220:
                    k = (name, _norm(raw))
                    option_members[k].add(fid)
                    option_labels.setdefault(k, str(raw))
        for q in questions_by[fid]:
            k = ('question', _norm(q['theme']))
            option_members[k].add(fid)
            option_labels[k] = q['theme']
        for entry in lessons_by[fid]:
            k = ('question', _norm(TOPICS[entry['topic']]))
            option_members[k].add(fid)
            option_labels[k] = TOPICS[entry['topic']]
    options = [{'axis': k[0], 'value': option_labels[k], 'label': option_labels[k], 'families': len(members)}
               for k, members in option_members.items()]
    options.sort(key=lambda o: (o['axis'], -o['families'], _norm(o['label'])))
    selected = {}
    for fid, f in eligible.items():
        facts = contexts[fid]
        fields = [_fields(r) for r in facts]
        # A current actor without a dated source is useful context only when no cross-filter is requested.
        if not year and not procedure or axis not in ACTORS:
            fields.append(_fields(f, True))
        if axis == 'question':
            matched = any(_match(q['theme'] + ' ' + q['passage'], value) for q in questions_by[fid]) or any(
                _match(TOPICS[e['topic']] + ' ' + e['summary'] + ' ' + e['quote'], value) for e in lessons_by[fid])
        elif axis == 'all':
            matched = _match(' '.join(str(v) for field in fields for v in field.values()) + ' ' +
                             ' '.join(q['theme'] + ' ' + q['passage'] for q in questions_by[fid]) + ' ' +
                             ' '.join(TOPICS[e['topic']] + ' ' + e['summary'] + ' ' + e['quote'] for e in lessons_by[fid]), value)
        else:
            matched = any(_match(field.get(axis, ''), value) for field in fields)
        if matched:
            selected[fid] = f
    selected_questions = [q for q in questions if q['family_id'] in selected and
                          (axis not in ACTORS or _match(q.get(axis) or '', value)) and
                          (axis != 'question' or _match(q['theme'] + ' ' + q['passage'], value))]
    selected_general = [q for q in general_questions if q['family_id'] in selected and
                        axis != 'question' and (axis not in ACTORS or _match(q.get(axis) or '', value))]
    selected_lessons = [e for e in scoped_lessons if e['family_id'] in selected and
                       (axis not in ACTORS or _match(e.get(axis) or '', value)) and
                       (axis != 'question' or _match(TOPICS[e['topic']] + ' ' + e['summary'] + ' ' + e['quote'], value))]
    lesson_pairs = {(e['topic'], e['procedure']) for e in selected_lessons if e.get('procedure')}
    pairs = {(q['theme'], q['procedure']) for q in selected_questions
             if q['procedure'] and q['theme'] != 'Autres éléments demandés'}
    similar_matches = defaultdict(set)
    similar_procedures = defaultdict(set)
    similar_contexts = defaultdict(set)
    for q in questions:
        if q['family_id'] in selected or (q['theme'], q['procedure']) not in pairs:
            continue
        similar_matches[q['family_id']].add(q['theme'])
        similar_procedures[q['family_id']].add(q['procedure'])
        similar_contexts[q['family_id']].update((y,q['procedure']) for y in year_tokens(q['fiscal_years']))
    comparable_lessons = []
    for entry in scoped_lessons:
        if entry['family_id'] in selected or (entry['topic'], entry.get('procedure')) not in lesson_pairs:
            continue
        fid = entry['family_id']
        comparable_lessons.append(entry)
        similar_matches[fid].add(TOPICS[entry['topic']])
        similar_procedures[fid].add(entry['procedure'])
        similar_contexts[fid].update((y, entry['procedure']) for y in year_tokens(entry.get('fiscal_years')))
    similar = {fid: eligible[fid] for fid in similar_matches}

    def card(f, reasons):
        fid = f['family_id']
        amounts = {key: float(f['finance_' + key]) if f.get('finance_' + key) is not None else None
                   for key in ('tracked', 'active', 'secured', 'adverse')}
        if f.get('research_has_finance') is False:
            amounts = {key: None for key in amounts}
        if year or procedure:
            from .finance import _value
            records = [r for r in financials if r.get('family_id') == fid and _in_context(r, year, procedure) and _known_amount(r)]
            amounts = {key: round(sum(_value(r, key) for r in records), 2) if records else None for key in amounts}
        return {**{k: f.get(k) for k in ('family_id', 'company', 'region', 'sie', 'inspector', 'control_direction',
                                       'years', 'activity', 'group_name', 'group_parent_label', 'outcome')},
                **{'finance_' + k: v for k, v in amounts.items()}, 'match_reasons': reasons}

    selected_cards = [card(f, ['Correspond au périmètre demandé']) for f in selected.values()]
    similar_cards = [card(similar[fid], ['Point documentaire commun : ' + t for t in sorted(themes)] +
                         ['Même procédure : ' + p for p in sorted(similar_procedures[fid])])
                     for fid, themes in sorted(similar_matches.items(), key=lambda x: (-len(x[1]), x[0]))]
    scoped_docs = [d for d in docs if d['family_id'] in selected]
    warnings = []
    if selected and not selected_questions and not selected_lessons:
        warnings.append('Aucun point IP BOX substantiel sourcé dans les pièces exploitées de ce périmètre. Les formalités générales ne constituent pas un apprentissage.')
    if pairs and not similar:
        warnings.append('Aucun autre dossier avec les mêmes types de questions dans la même procédure et les filtres retenus.')
    if axis in ACTORS:
        warnings.append('Les questions proviennent des pièces portant cet intervenant. Les autres intervenants historiques du dossier ne lui sont pas attribués.')
    unknown_money = sum(f['finance_tracked'] is None for f in selected_cards)
    if unknown_money:
        warnings.append(f'Enjeux non renseignés pour {unknown_money} dossier(s) de ce périmètre ; le total porte uniquement sur les montants connus.')
    for f in selected.values():
        for conflict in f.get('research_financial_conflicts') or []:
            if not year or year in year_tokens(conflict.get('fiscal_year')):
                warnings.append((f.get('company') or 'Dossier') + ' : ' + conflict['detail'])
    actor_stats = _cohort('Même acteur / périmètre recherché', list(selected.values()), scoped_docs, year, procedure,
                          actor_axis=axis if axis in ACTORS else '', actor_value=value, actor_contexts=contexts)
    similar_stats = _cohort('Autres dossiers : mêmes questions et procédure', list(similar.values()),
                            [d for d in docs if d['family_id'] in similar], year, procedure, similar_procedures,
                            context_pairs=similar_contexts)
    actor_stats['document_positions'] = document_positions(selected_lessons)
    similar_stats['document_positions'] = document_positions(comparable_lessons)
    review_by_id = (lesson_reviews or {}).get('reviewed_documents') or {}
    scoped_doc_ids = {d['document_id'] for d in scoped_docs}
    reviewed = {did: r for did, r in review_by_id.items() if did in scoped_doc_ids}
    learning = {'topics': topic_summaries(selected_lessons), 'coverage': {
        'reviewed_documents': len(reviewed), 'substantive_documents': len({e['document_id'] for e in selected_lessons}),
        'lessons': len(selected_lessons), 'skipped_generic_documents': sum(r.get('status') == 'generic' for r in reviewed.values()),
        'scope_documents': len(scoped_docs)},
        'method_note': 'Lectures documentaires avec extraits vérifiés sur leur page. Un point de préparation est une synthèse du cas, pas une règle générale. '
                       'Les arguments du contribuable et les positions de l’administration restent séparés ; une décision peut être contestée dans un recours encore ouvert.'}
    # A request with several themes remains one passage/card for the consultant.
    display_questions = {}
    for q in selected_questions:
        key = (q['document_id'], q['page'], q['passage'])
        if key not in display_questions:
            display_questions[key] = {**q, 'themes': [q['theme']]}
        elif q['theme'] not in display_questions[key]['themes']:
            display_questions[key]['themes'].append(q['theme'])
    for q in display_questions.values():
        q['theme'] = ' / '.join(q['themes'])
    types = defaultdict(lambda: {'families': set(), 'documents': set(), 'passages': set()})
    for q in selected_questions:
        types[q['theme']]['families'].add(q['family_id'])
        types[q['theme']]['documents'].add(q['document_id'])
        types[q['theme']]['passages'].add((q['document_id'],q['page'],q['passage']))
    return {'options': options, 'scope': {'axis': axis, 'value': value, 'year': year, 'procedure': procedure,
                                         'naf_code': naf_code, 'family_count': len(selected), 'document_count': len(scoped_docs),
                                         'unknown_amount_families': unknown_money,
                                         'finance': {key: round(sum(f['finance_' + key] or 0 for f in selected_cards), 2)
                                                     if any(f['finance_' + key] is not None for f in selected_cards) else None
                                                     for key in ('tracked', 'active', 'secured', 'adverse')}},
            'families': sorted(selected_cards, key=lambda f: _norm(f.get('company'))), 'questions': list(display_questions.values()),
            'general_questions': selected_general, 'learning': learning,
            'question_types': [{'theme':theme,'families':len(t['families']),'documents':len(t['documents']),
                                'questions':len(t['passages'])} for theme,t in sorted(types.items())],
            'success': {'actor': actor_stats, 'similar': similar_stats}, 'similar_families': similar_cards,
            'warnings': warnings, 'method_note': 'Recherche documentaire du portefeuille IP BOX. Questions proposées à vérifier sur leurs pages sources. '
                                               'Périmètre fiscal non précisé signalé séparément. Les deux cohortes ne s’additionnent pas ; '
                                               'les comparables excluent les dossiers déjà présents dans le premier périmètre.'}


def research_payload(axis='all', value='', year='', procedure='', naf_code='', owned=None):
    from .storage import rows
    from .analytics import family_worklist
    from .finance import financial_rows
    from .scope_policy import is_ipbox_record, classify_device
    families = family_worklist('')
    if owned is not None:
        families = [f for f in families if f['family_id'] in owned]
    conflicts = defaultdict(list)
    for alert in rows("SELECT * FROM scope_quality_alerts WHERE status NOT IN ('resolved','dismissed','closed')"):
        if 'contradiction' in _norm(alert.get('label')) and 'montant' in _norm(str(alert.get('label') or '') + ' ' + str(alert.get('detail') or '')):
            conflicts[alert['family_id']].append(alert)
    for family in families:
        family['research_financial_conflicts'] = conflicts[family['family_id']]
    documents = rows('''SELECT d.id document_id,d.case_id,d.filename,d.sha256,c.*,
                        a.structured_json,f.fiscal_scheme FROM documents d JOIN cases c ON c.id=d.case_id
                        LEFT JOIN document_analysis a ON a.document_id=d.id
                        LEFT JOIN curated_document_findings f ON f.document_id=d.id''')
    documents = [d for d in documents if (owned is None or d['family_id'] in owned) and d.get('fiscal_scheme') not in EXCLUDED_SCHEMES and
                 not (set(classify_device((d.get('filename') or '') + ' ' + (d.get('document_type') or ''))['devices'])
                      & {'CIR', 'CII'} and 'IP BOX' not in classify_device((d.get('filename') or '') + ' ' + (d.get('document_type') or ''))['devices'])]
    pages = defaultdict(list)
    for p in rows('SELECT document_id,page_no page,text FROM document_pages ORDER BY document_id,page_no'):
        pages[p['document_id']].append(p)
    readings = load_lessons(documents, pages)
    finance = [{**f, 'fiscal_years': f.get('fiscal_year')} for f in financial_rows()]
    known_money = {r['family_id'] for r in finance if _known_amount(r)}
    for family in families:
        family['research_has_finance'] = family['family_id'] in known_money
    records = rows('SELECT * FROM source_records WHERE COALESCE(is_current,1)=1')
    excluded = {r['id'] for r in records if not is_ipbox_record(r)}
    return build_research(families, documents, source_records=[r for r in records if r['id'] not in excluded],
                          events=[e for e in rows('SELECT * FROM case_events') if e.get('source_record_id') not in excluded], financials=finance, pages=pages,
                          lessons=readings['entries'], lesson_reviews=readings,
                          question_reviews=rows('SELECT * FROM document_question_reviews'), axis=axis, value=value,
                          year=year, procedure=procedure, naf_code=naf_code)
