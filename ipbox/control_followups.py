"""Read-only procedural chronology, separate from origin and litigation threads.

An observed succession is never a finding that a declaration triggered an audit.
The pure builder only considers the supplied family and never edits its processes.
"""
from __future__ import annotations

from datetime import date
import re
import unicodedata


METHOD_NOTE = ('Même dossier uniquement ; demande RPC/DIC antérieure à l’ouverture du contrôle, '
               'ou au premier acte connu si la chronologie est incomplète. Exercices comparés '
               'explicitement. La succession temporelle ne démontre aucun déclenchement causal '
               'par une déclaration ou une réclamation.')


def _norm(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', str(value or '').lower())
                   if not unicodedata.combining(c))


def _valid(value, today):
    raw = str(value or '').strip()
    if not re.fullmatch(r'(?:19|20|21)\d{2}-\d{2}-\d{2}', raw):
        return ''
    try:
        parsed = date.fromisoformat(raw)
        return raw if date(1990, 1, 1) <= parsed <= today else ''
    except ValueError:
        return ''


def _text(event):
    return str(event.get('summary') or event.get('summary_clean') or '').strip()


_MONTHS = ['janvier','fevrier','mars','avril','mai','juin','juillet','aout','septembre','octobre','novembre','decembre']
_DATE_PATTERN = r'(\d{1,2})\s*(?:[/.-]\s*(\d{1,2})\s*[/.-]|\s+(' + '|'.join(_MONTHS) + r')\s+)(\d{4})'


def _document_anchor(events, typ, pages, today):
    if typ == 'DIC':
        return None
    context = (r'(?:date de reclamation\s*:?|(?:votre|la) reclamation (?:contentieuse )?du)\s*' if typ == 'RPC' else
               r'(?:reunion d[’\x27]ouverture du|avis de verification[^.\n]{0,45}(?:du|le))\s*')
    found = []
    for event in events:
        ids = {d.get('id') for d in event.get('documents', [])}
        for page in pages:
            if page.get('document_id') not in ids:
                continue
            for match in re.finditer(context + _DATE_PATTERN, _norm(page.get('text'))):
                day, numeric_month, month, year = match.groups()
                month = int(numeric_month) if numeric_month else _MONTHS.index(month) + 1
                when = _valid(f'{year}-{month:02d}-{int(day):02d}', today)
                if when:
                    found.append({**event,'event_date':when,'_followup_page':page,
                                  '_followup_quote':_excerpt(page['text'],re.escape(match.group(0)))})
    return min(found,key=lambda e:e['event_date']) if found else None


def _anchor(process, family_id, today, pages):
    events = [e for e in process.get('events', [])
              if e.get('family_id', family_id) == family_id]
    typ = process.get('type')
    if typ == 'CF':
        # A reference to an existing or merely contemplated notice is not its
        # receipt. Exclude it before both literal and document-derived anchors.
        events = [e for e in events if not re.search(
            r'\bcopie\b|demande de communication|\b(?:pourrait|serait|hypothetique|eventuel\w*|envisag\w*|prevu\w*|projet|deja|existant\w*)\b|en cours',
            _norm(_text(e)))]
        literal_openings = [e for e in events if _valid(e.get('event_date'), today)
                            and not e.get('synthetic_anchor') and re.search(
            r'avis de verification|engagement du controle|ouverture du controle|debut du controle', _norm(_text(e)))]
        if literal_openings:
            return min(literal_openings,key=lambda e:e['event_date']), True
    documented = _document_anchor(events, typ, pages, today)
    if documented:
        return documented, True
    events = [e for e in events if _valid(e.get('event_date'), today)]
    events.sort(key=lambda e: e['event_date'])
    typ = process.get('type')
    if typ == 'CF':
        # Classifier context can turn an acknowledgement or an OC into cf_start.
        # Only literal opening language supports an opening date.
        known = [e for e in events if not e.get('synthetic_anchor') and re.search(
            r'proposition (?:interruptive )?de rectification|observations du contribuable|reponse aux observations|avis de mise en recouvrement|\bpr\b|\boc\b',
            _norm(_text(e))) and not re.search(r'demande de (?:communication|la proposition)', _norm(_text(e)))]
        return (events[0], False) if known else (None, False)
    preferred = 'rpc_filed' if typ == 'RPC' else 'dic_request'
    requests = [e for e in events if e.get('stage_code_canonical') == preferred
                and not re.search(r'projet|preparation|sur amr|rejet rh|\boc\b', _norm(_text(e)))]
    if requests:
        return requests[0], True
    events = [e for e in events if e.get('stage_code_canonical') != 'rpc_preparation'
              and not re.search(r'projet|preparation', _norm(_text(e)))]
    return (events[0], False) if events else (None, False)


def _excerpt(text, pattern=None):
    text = str(text or '')
    match = re.search(pattern, _norm(text)) if pattern else None
    start = max(0, match.start() - 160) if match else 0
    return text[start:start + 700].strip()


def _evidence(event, role, pages):
    if event.get('_followup_page'):
        page = event['_followup_page']
        return {'document_id':page['document_id'],'page':page.get('page_no',page.get('page')),
                'quote':event['_followup_quote'],'role':role}
    linked = {d.get('id') for d in event.get('documents', [])}
    # A source page is only attributed when it actually belongs to this event.
    candidates = [p for p in pages if p.get('document_id') in linked and p.get('text')]
    if candidates:
        iso = str(event.get('event_date') or '')
        parts = iso.split('-')
        dates = [iso, '/'.join(reversed(parts)), '.'.join(reversed(parts))]
        def rank(page):
            return any(token in page['text'] for token in dates if token)
        page = max(candidates, key=rank)
        return {'document_id': page['document_id'], 'page': page.get('page_no', page.get('page')),
                'quote': _excerpt(page['text'], '|'.join(re.escape(d) for d in dates)), 'role': role}
    return {'document_id': None, 'page': None, 'quote': _text(event), 'role': role}


def _explicit_link(earlier, control, typ, pages, control_years=()):
    # Both procedure names and an explicit linking expression must be in the SAME
    # sentence. Mentioning both elsewhere on a page is not an established link.
    request = r'(?:reclamation|rpc)' if typ == 'RPC' else r'(?:\bdic\b|demande d.information)'
    control_word = r'(?:controle fiscal|verification de comptabilite)'
    relation = r'(?:a la suite de|fait suite a|consecuti\w+ a|declench\w+ par|en raison de)'
    ids = {d.get('id') for e in (earlier, control) for d in e.get('documents', [])}
    for page in pages:
        if page.get('document_id') not in ids:
            continue
        for sentence in re.split(r'(?<=[.!?])\s+|\n\s*\n', str(page.get('text') or '')):
            normalized = _norm(sentence)
            if re.search(r"\b(?:ne|pas|jamais|sans|aucun|pourrait|pourraient|peut|peuvent|serait|seraient|aurait|auraient|si|hypothese|eventuel\w*|susceptible\w*|risque\w*|envisag\w*)\b|\bn[’']", normalized):
                continue
            # A dated link to another request cannot qualify the selected process.
            references = []
            for match in re.finditer(request + r'[^.\n]{0,40}?\bdu\s*' + _DATE_PATTERN, normalized):
                day, numeric_month, month, year = match.groups()
                month = int(numeric_month) if numeric_month else _MONTHS.index(month) + 1
                references.append(f'{year}-{month:02d}-{int(day):02d}')
            if references and earlier.get('event_date') not in references:
                continue
            linked = re.search(control_word + r'(.{0,140}?)' + relation + r'.{0,100}' + request, normalized)
            if linked:
                # A page attached to the current process can describe an older
                # control. Check the control's own identifiers independently of
                # the request date before accepting the stated relationship.
                control_clause = linked.group(1)
                dated_controls = []
                for match in re.finditer(r'\bdu\s*' + _DATE_PATTERN, control_clause):
                    day, numeric_month, month, year = match.groups()
                    month = int(numeric_month) if numeric_month else _MONTHS.index(month) + 1
                    dated_controls.append(f'{year}-{month:02d}-{int(day):02d}')
                if dated_controls and control.get('event_date') not in dated_controls:
                    continue
                period = re.search(r'\bexercices?\s+((?:\d{4}[\s,;/-]*(?:(?:et|a)\s*)?)+)',control_clause)
                if period:
                    years = set(re.findall(r'\b\d{4}\b',period.group(1)))
                    if not years or not years.issubset(set(control_years)):
                        continue
                elif not dated_controls:
                    years = set(re.findall(r'\b(?:19|20|21)\d{2}\b',control_clause))
                    if years and years != {str(control.get('event_date') or '')[:4]}:
                        continue
                return {'document_id': page['document_id'], 'page': page.get('page_no',page.get('page')),
                        'quote': sentence.strip()[:1000], 'role': 'explicit_link'}
    return None


def build_control_followups(family_id, processes, *, pages=None, today=None):
    """Return at most one preceding RPC and DIC per CF, retaining both sequence steps.

    ``pages`` are read-only document_pages dictionaries for the same family. Missing
    pages leave an honest tracker quotation with null document/page provenance.
    """
    today = today or date.today()
    pages = pages or []
    processes = [p for p in processes if p.get('family_id', family_id) == family_id]
    requests = [(p, *_anchor(p, family_id, today, pages)) for p in processes if p.get('type') in ('RPC', 'DIC')]
    result = []
    for control in processes:
        if control.get('type') != 'CF':
            continue
        opening, opening_known = _anchor(control, family_id, today, pages)
        if opening is None:
            continue
        for typ in ('RPC', 'DIC'):
            candidates = [(p,e,known) for p,e,known in requests if p['type'] == typ and e
                          and e['event_date'] < opening['event_date']
                          and p.get('origin_process_id') != control['id']]
            if not candidates:
                continue
            prior, earlier, request_known = max(candidates, key=lambda x: (x[1]['event_date'],x[0]['id']))
            from_years = sorted(set(prior.get('years') or []))
            to_years = sorted(set(control.get('years') or []))
            shared = sorted(set(from_years) & set(to_years))
            evidence = [_evidence(earlier,'earlier_request',pages),_evidence(opening,'control_opening',pages)]
            explicit = _explicit_link(earlier, opening, typ, pages, control.get('years') or [])
            if explicit:
                evidence.append(explicit)
            years_note = ('Exercices communs : ' + ', '.join(shared) + '.') if shared else (
                'Exercices distincts.' if from_years and to_years else 'Exercices incomplets : rapprochement à qualifier.')
            detail = ('Ouverture du contrôle postérieure à la demande.' if request_known and opening_known else
                      'Chronologie incomplète : comparaison avec le premier acte connu ; date de demande ou d’ouverture non établie.')
            result.append({'from_process_id':prior['id'],'to_process_id':control['id'],
                           'from_type':typ,'to_type':'CF','from_date':earlier['event_date'],'to_date':opening['event_date'],
                           'from_years':from_years,'to_years':to_years,'shared_years':shared,
                           'status':'documented_link' if explicit else 'chronological_followup',
                           'label':f'{typ} puis contrôle fiscal' + (' · lien documenté' if explicit else ' · succession chronologique'),
                           'explanation':f'{detail} {years_note} ' + (
                               'Lien formulé dans la pièce citée ; portée limitée à cette formulation.' if explicit else
                               'Aucun lien causal ni déclenchement par une déclaration n’est démontré.'),
                           'evidence':evidence})
    return sorted(result,key=lambda x:(x['to_date'],x['to_process_id'],x['from_date'],x['from_type']))


def family_control_followups(family_id, processes, *, pages=None):
    """Load only the family's linked source pages, then use the pure builder."""
    if not any(p.get('type') == 'CF' for p in processes) or not any(p.get('type') in ('RPC','DIC') for p in processes):
        return []
    if pages is None:
        from .storage import rows
        pages = rows('''SELECT DISTINCT dp.document_id,dp.page_no,dp.text
                        FROM document_pages dp JOIN event_documents ed ON ed.document_id=dp.document_id
                        JOIN case_events e ON e.id=ed.event_id WHERE e.family_id=?
                        ORDER BY dp.document_id,dp.page_no''', (family_id,))
    return build_control_followups(family_id, processes, pages=pages)


def portfolio_control_followups(family_ids=None):
    """Read active worklist families in bulk; never modify raw or validated facts."""
    from collections import defaultdict
    from .analytics import family_worklist
    from .journey_engine import bulk_journey_inputs, build_family_journeys
    from .storage import rows
    preloaded = bulk_journey_inputs()
    by_family = defaultdict(list)
    for page in rows('''SELECT DISTINCT e.family_id,dp.document_id,dp.page_no,dp.text
                        FROM document_pages dp JOIN event_documents ed ON ed.document_id=dp.document_id
                        JOIN case_events e ON e.id=ed.event_id ORDER BY e.family_id,dp.document_id,dp.page_no'''):
        by_family[page['family_id']].append(page)
    items = []
    for family in family_worklist():
        fid = family['family_id']
        if family_ids is not None and fid not in family_ids:
            continue
        data = dict(preloaded.get(fid) or {'recs':[],'docs':[],'events':[],'finance':[]})
        data['_followup_pages'] = by_family[fid]
        journey = build_family_journeys(fid, prefetched=data)
        for item in journey.get('control_followups', []):
            items.append({'family_id':fid,'company':family.get('company_display') or family.get('company') or fid, **item})
    documented = sum(item['status']=='documented_link' for item in items)
    return {'items':items,'summary':{'families':len({x['family_id'] for x in items}),
            'links':len(items),'documented_links':documented,'chronological_links':len(items)-documented},
            'method_note':METHOD_NOTE}
