from __future__ import annotations
from collections import Counter, defaultdict
from datetime import datetime
import re

from .storage import rows
from .bi_timeline import build_timeline
from .bi_traceability import scope_metadata
from .analytics import bulk_operational_snapshots, region_operational, REGIONS, normalize_unit, _is_regional_direction
from .finance import financial_rows,kpi_detail,_value,portfolio_kpis
from .posture import posture_intelligence
from .authority_directory import family_authority_context
from .procedure_truth import year_procedure_membership, annual_procedures
from .journey_engine import build_family_journeys
from .learning_insights import document_fiscal_years
from .procedure_truth import normalize_procedure
from .scope_policy import is_ipbox_record
from .portfolio_scope import scope_registry
from .motif_taxonomy import FAMILIES, UNQUALIFIED, AXIS_LABELS, project_motif, primary_axis, matches_motif, rejection_classification
from .activity import activity_map
from .rejection_motifs import confirmed_rejection_observations, summarize_rejection_motifs
from .sector_bi import build_sector_bi, build_rejection_region_matrix, build_rejection_sector_matrix, activity_filter_options, matches_bi_activity

AXES=list(FAMILIES)


def _axis(category):
    return primary_axis(category)


def _clean_city(value):
    x=' '.join(str(value or '').strip().split())
    if not x:return ''
    return x.title() if x.upper()==x else x

def _city_dimension(value):
    """Return a navigable locality, excluding department/region labels."""
    raw=_clean_city(value)
    norm=re.sub(r'[^A-Z0-9]+',' ',str(raw or '').upper()).strip()
    broad={
        'IDF','ILE DE FRANCE','ILE DE FRANCE EST','ILE DE FRANCE OUEST',
        'HAUTS DE SEINE','SEINE SAINT DENIS','YVELINES','VAL D OISE','VAL DOISE','VAL D OISE EST','VAL DOISE EST',
        'VAL D OISE OUEST','VAL DOISE OUEST','ESSONNE','VAL DE MARNE','SEINE ET MARNE',
        'GIRONDE','DORDOGNE','GERS','HERAULT','HAUTE GARONNE','HAUTES PYRENEES','SAVOIE','SOMME',
        'BOUCHES DU RHONE','MEURTHE ET MOSELLE','COTE D OR','CHARENTE MARITIME','LOIRE ATLANTIQUE',
        'ILLE ET VILAINE','NORD','SARTHE','LANDES','FINANCES PUBLIQUES','DVNI','COEUR D HERAULT',
    }
    if norm in broad or norm.startswith('DEPARTEMENT ') or norm.startswith('DIRECTION '):return ''
    if norm=='LILLE METROPOLE':return 'Lille'
    return raw

def _city_from_sie(sie):
    """Best-effort display city used only for filtering/navigation, never as fiscal competence proof.

    Broad regional/departmental labels are deliberately rejected: they must not appear
    as cities in the synchronized BI filter.
    """
    x=str(sie or '').strip()
    if not x:return ''
    x=re.sub(r'(?i)^\s*(?:SERVICE\s+DES\s+IMP[ÔO]TS\s+DES\s+ENTREPRISES|SIE)\s*[-:]?\s*','',x)
    x=re.sub(r'(?i)\bCEDEX\b.*$','',x).strip(' -')
    if not x:return ''
    m=re.search(r'(?i)PARIS\s*(1[0-9]|20|[1-9])\s*E?',x)
    if m:return f"Paris {int(m.group(1))}e"
    raw=_city_dimension(x)
    if not raw:return ''
    # A bare directional suffix is useful for a SIE label but not a city dimension.
    raw=re.sub(r'(?i)\s+(?:EST|OUEST|NORD|SUD|CENTRE)\s*$','',raw).strip(' -')
    return _city_dimension(raw)

def _family_context():
    fams={r['id']:r for r in rows("SELECT id,company_display,manual_region,manual_city,manual_sie,manual_inspector,manual_control_direction,manual_tribunal FROM case_families")}
    scope=scope_registry()
    fams={fid:f for fid,f in fams.items() if fid not in scope['excluded_family_ids']}
    authorities=family_authority_context()
    reg_cases=defaultdict(Counter); reg_src=defaultdict(Counter); sie_cases=defaultdict(Counter); sie_src=defaultdict(Counter); inspectors=defaultdict(Counter)
    city_cases=defaultdict(Counter); city_src=defaultdict(Counter); postcode_cases=defaultdict(Counter); postcode_src=defaultdict(Counter)
    for r in rows("SELECT family_id,learning_region,sie,inspector,service_city,service_postcode,COUNT(*) n FROM cases WHERE family_id IS NOT NULL AND validated=1 GROUP BY family_id,learning_region,sie,inspector,service_city,service_postcode"):
        fid=r['family_id'];n=int(r.get('n') or 0)
        if r.get('learning_region'):reg_cases[fid][r['learning_region']]+=n
        if r.get('sie') and 'NON INDIQU' not in str(r.get('sie')).upper():sie_cases[fid][normalize_unit(r['sie'])]+=n
        if r.get('inspector'):inspectors[fid][r['inspector']]+=n
        if r.get('service_city'):
            v=_city_dimension(r['service_city'])
            if v:city_cases[fid][v]+=n
        if r.get('service_postcode'):postcode_cases[fid][str(r['service_postcode']).strip()]+=n
    for r in scope['records']:
        fid=r['family_id'];n=1
        if fid not in fams:continue
        if r.get('learning_region'):reg_src[fid][r['learning_region']]+=n
        if r.get('administration') and not _is_regional_direction(r.get('administration')):sie_src[fid][normalize_unit(r['administration'])]+=n
        if r.get('service_city'):
            v=_city_dimension(r['service_city'])
            if v:city_src[fid][v]+=n
        if r.get('service_postcode'):postcode_src[fid][str(r['service_postcode']).strip()]+=n
    out={}
    for fid,f in fams.items():
        region=(f.get('manual_region') or '').strip()
        if not region:
            region=(reg_cases[fid].most_common(1)[0][0] if reg_cases[fid] else (reg_src[fid].most_common(1)[0][0] if reg_src[fid] else ''))
        if region.casefold()=="auvergne-rh?ne-alpes":region="Auvergne-Rhône-Alpes"
        sie=normalize_unit(f.get('manual_sie')) if (f.get('manual_sie') or '').strip() else ''
        if not sie:
            sie=(sie_cases[fid].most_common(1)[0][0] if sie_cases[fid] else (sie_src[fid].most_common(1)[0][0] if sie_src[fid] else ''))
        inspector=(f.get('manual_inspector') or '').strip()
        if not inspector and inspectors[fid]:inspector=inspectors[fid].most_common(1)[0][0]
        city=(f.get('manual_city') or '').strip()
        if not city:
            city=(city_cases[fid].most_common(1)[0][0] if city_cases[fid] else (city_src[fid].most_common(1)[0][0] if city_src[fid] else ''))
        if not city and sie:
            tentative=_city_from_sie(sie)
            # Un SIE couvrant plusieurs communes ne détermine pas une ville unique.
            if tentative and '/' not in tentative and ' / ' not in tentative:city=tentative
        postcode=(postcode_cases[fid].most_common(1)[0][0] if postcode_cases[fid] else (postcode_src[fid].most_common(1)[0][0] if postcode_src[fid] else ''))
        a=authorities.get(fid,{})
        out[fid]={'company':f.get('company_display') or fid,'region':region,'sie':sie,'inspector':inspector,'city':city,'city_basis':('manual' if (f.get('manual_city') or '').strip() else 'document' if city_cases[fid] else 'tracker' if city_src[fid] else 'sie_estimate' if city else 'missing'),'postcode':postcode,
                  'control_direction':(f.get('manual_control_direction') or '').strip() or a.get('control_direction') or '', 'control_unit':a.get('control_unit') or '',
                  'tribunal':(f.get('manual_tribunal') or '').strip() or a.get('tribunal') or '', 'tribunals_all':a.get('tribunals_all') or []}
    return out


def _motifs_by_family(year='', procedure=''):
    """Group all confirmed source observations without reducing their identity."""
    aggregated={}
    for x in confirmed_rejection_observations(year, procedure):
        navigation=x['navigation']; statistical_axis=x['rejection_axis']
        key=(x['family_id'],x['category'],navigation['group'],statistical_axis)
        entry=aggregated.setdefault(key,{'family_id':x['family_id'],'category':x['category'],
            'group':navigation['group'],'families':[statistical_axis],'axes':[statistical_axis],
            'evidence':[],'principal':0,'submotives':set(),'observations':0})
        entry['evidence'].append(x)
        entry['observations']+=1
        if x.get('importance')=='Principal':entry['principal']=1
        if x.get('submotive'):entry['submotives'].add(x['submotive'])
    out=defaultdict(list)
    for entry in aggregated.values():
        entry['axis']=entry['axes'][0] if len(entry['axes'])==1 else UNQUALIFIED
        entry['importance']='Principal' if entry['principal'] else 'Subsidiaire'
        entry['submotive']=', '.join(sorted(entry.pop('submotives')))
        out[entry['family_id']].append(entry)
    return out


def _money_by_family(data):
    out=defaultdict(lambda:{'active':0.0,'secured':0.0,'refunded':0.0,'adverse':0.0,'contested':0.0,'tracked':0.0,'years':set()})
    for x in data:
        d=out[x['family_id']];d['years'].add(str(x.get('fiscal_year') or ''))
        d['active']+=_value(x,'active');d['secured']+=_value(x,'secured')
        d['refunded']+=_value(x,'refunded');d['adverse']+=_value(x,'adverse');d['contested']+=_value(x,'contested');d['tracked']+=_value(x,'tracked')
    for d in out.values():d['years']=sorted(x for x in d['years'] if x)
    return out


def _process_match(paths, value):
    if not value:return True
    canonical=normalize_procedure(value)
    if canonical and any(normalize_procedure(path)==canonical for path in (paths or [])):return True
    v={'DIC':'dic','RPC':'rpc','CF':'control','CONTENTIEUX':'contentieux','RESCRIT':'rescrit'}.get(canonical,value.lower())
    ps=' | '.join(paths or []).lower()
    if v=='dic':return 'dic' in ps
    if v=='rpc':return 'rpc' in ps or 'réclamation' in ps or 'reclamation' in ps
    if v=='control':return 'contrôle fiscal' in ps or 'controle fiscal' in ps
    if v=='contentieux':return 'contentieux' in ps or 'ta' in ps
    return v in ps


def _learning_label(pdf_count, learning_count, total):
    if total<=0:return 'Non documenté'
    if pdf_count==0:return 'Suivi à documenter'
    if learning_count>=5 and pdf_count>=5:return 'Corpus structuré'
    if learning_count>=2:return 'Signal répété'
    return 'Corpus émergent'


def _perimeter_evidence_signals(selected, year, snaps, ctx, confirmed_motifs, procedure=''):
    """Descriptive signals: tracker claims != validated adverse documentary grounds.

    Dedup by family, filter exact selected scope/year, never infer rejection
    from keywords or from a pending administrative procedure.
    """
    import re, unicodedata
    def clean(x):
        t=unicodedata.normalize('NFKD',str(x or '').lower())
        return ''.join(c for c in t if not unicodedata.combining(c))
    lexicon=[
        ('rd_nexus','R&D et lien dépenses–actif (Nexus)',r'\br\s*&?\s*d\b|recherche|nexus|\bcir\b|\bcii\b|frascati'),
        ('revenus','Revenus de concession et ventilation',r'revenus?|concession|ventilat|factur|licen[cs]e|maintenance|hebergement'),
        ('originalite','Originalité / éligibilité de l’actif',r'originalit|droit d.auteur|actif eligible|logiciel embarque'),
        ('preuves','Justificatifs et traçabilité',r'justificatif|preuve|document|tracabilit|contrat'),
        ('option','Option, recevabilité et délais',r'option|prescri|recevab|delai|reclamation'),
        ('calculs','Résultat net et cohérence des calculs',r'calcul|resultat net|imput|assiette|base imposable'),
    ]
    ids=set(selected)
    matched={k:set() for k,_,_ in lexicon}
    for source in rows("SELECT * FROM source_records WHERE COALESCE(TRIM(problematic),'')<>''"):
        fid=source.get('family_id')
        if not is_ipbox_record(source):continue
        if fid not in ids:continue
        if year and str(year) not in str(source.get('fiscal_years') or ''):continue
        if procedure and normalize_procedure(source.get('procedure_type')) != normalize_procedure(procedure):continue
        msg=clean(source.get('problematic'))
        for key,_,expr in lexicon:
            if re.search(expr,msg):matched[key].add(fid)
    table=[{'key':key,'label':label,'families':len(matched[key]),'cases':[{'family_id':fid,'company':ctx.get(fid,{}).get('company') or snaps.get(fid,{}).get('company') or fid} for fid in sorted(matched[key])]} for key,label,_ in lexicon if matched[key]]
    table.sort(key=lambda x:(-x['families'],x['label']))
    doc={}
    for fid in selected:
        for x in confirmed_motifs.get(fid,[]):doc.setdefault(x.get('category') or '',set()).add(fid)
    docrows=[{'label':label,'families':len(ids_)} for label,ids_ in doc.items() if label]
    docrows.sort(key=lambda x:(-x['families'],x['label']))
    outcomes={'favorable':0,'partial':0,'adverse':0,'pending':0,'unknown':0}
    for fid in selected:
        o=(snaps[fid].get('outcome') or 'non_qualifie')
        if o=='favorable':outcomes['favorable']+=1
        elif o=='favorable_partiel':outcomes['partial']+=1
        elif o=='defavorable':outcomes['adverse']+=1
        elif o in ('en_cours','contentieux'):outcomes['pending']+=1
        else:outcomes['unknown']+=1
    return {'tracker_families':len(set().union(*matched.values())) if matched else 0,'tracker_themes':table,'document_motifs':docrows,'outcomes':outcomes,'method':'Sources de suivi : thèmes suggérés, non validés. Documents : motifs confirmés par revue humaine sur décision défavorable. Familles uniques, même périmètre BI.'}


def _tribunal_values(context):
    """Explicit court associations, including named courts before an unresolved appeal."""
    return {str(value).strip() for value in [context.get('tribunal'), *(context.get('tribunals_all') or [])]
            if str(value or '').strip()}


def regional_bi(region='',city='',sie='',inspector='',control_direction='',tribunal='',year='',procedure='',outcome='',axis='',motif='',q='',amount_nature='',sector='',activity='',naf_version='', *, family_ids=None):
    snaps=bulk_operational_snapshots(); ctx=_family_context(); motifs=_motifs_by_family(year,procedure)
    activities=activity_map()
    if family_ids is not None:
        snaps={fid:value for fid,value in snaps.items() if fid in family_ids}
        ctx={fid:value for fid,value in ctx.items() if fid in family_ids}
        motifs={fid:value for fid,value in motifs.items() if fid in family_ids}
        activities={fid:value for fid,value in activities.items() if fid in family_ids}
    # Legacy long-label bookmarks still select the exclusive statistical class.
    selected_axis=next((family for family,label in AXIS_LABELS.items() if axis==label),axis)
    scoped_motifs={fid:[item for item in entries
                       if (not selected_axis or selected_axis==item['axis']) and (not motif or matches_motif(item,motif))]
                   for fid,entries in motifs.items()}
    # Financial nature is an explicit family filter. It never reclassifies a
    # taxable IP BOX result as an IS gain; the two amounts retain distinct units.
    from .finance import scope_financial_lines
    fin_rows=scope_financial_lines(financial_rows(),year,procedure)
    if family_ids is not None:
        fin_rows=[r for r in fin_rows if r["family_id"] in family_ids]
    money=_money_by_family(fin_rows)
    procedure_amounts=defaultdict(dict)
    family_natures=defaultdict(set)
    for fr in fin_rows:
        if year and str(fr.get('fiscal_year') or '')!=str(year):continue
        fid=fr.get('family_id');code=fr.get('amount_basis') or 'unqualified'
        lane=normalize_procedure(fr.get('procedure_type'))
        if lane and fr.get('money_known') and not (year and 'multi_year_unallocated' in str(fr.get('characteristics'))):
            amounts=procedure_amounts[fid]
            amounts[lane]=round(amounts.get(lane,0)+float(fr.get('canonical_total') or 0),2)
        if code=='ipbox_result_and_is_gain':family_natures[fid].update(('ipbox_result','is_gain'))
        else:family_natures[fid].add(code)
    qn=(q or '').strip().lower()
    selected=[]
    annual_processes={}
    for fid,s in snaps.items():
        c=ctx.get(fid,{})
        if not matches_bi_activity(activities.get(fid),sector,activity,naf_version):continue
        if region and c.get('region')!=region:continue
        if city and c.get('city')!=city:continue
        if sie and c.get('sie')!=sie:continue
        if inspector and c.get('inspector')!=inspector:continue
        if control_direction and c.get('control_direction')!=control_direction:continue
        if tribunal and tribunal not in _tribunal_values(c):continue
        if year and str(year) not in {str(x) for x in s.get('years',[])} and str(year) not in set(money.get(fid,{}).get('years',[])):continue
        # P0: an audit on FY2023 cannot turn FY2021/22 into a CF by inheritance.
        # The full-family process lanes are used only when no year is requested.
        if year:
            journey = build_family_journeys(fid)
            year_lanes = annual_procedures(journey, str(year))
            if procedure:
                membership = year_procedure_membership(fid, str(year), procedure, journey=journey)
                if membership['status'] not in ('confirmed', 'inferred'):
                    continue
            annual_processes[fid] = year_lanes
        elif procedure and not _process_match(s.get('process_lanes') or s.get('paths',[]),procedure):
            continue
        if outcome and s.get('outcome')!=outcome:continue
        if amount_nature and amount_nature not in family_natures.get(fid,{'unqualified'}):continue
        fm=scoped_motifs.get(fid,[])
        if (axis or motif) and not fm:continue
        family_activity=activities.get(fid) or {}
        if qn and qn not in (' '.join([c.get('company',''),c.get('region',''),c.get('sie',''),c.get('inspector',''),c.get('control_direction',''),c.get('tribunal',''),s.get('current_stage',''),
                                     family_activity.get('code',''),family_activity.get('label',''),family_activity.get('sector',''),family_activity.get('division','')])).lower():continue
        selected.append(fid)
    selected_set=set(selected)

    # Filter options are always built from the full corpus so a restrictive filter never empties the controls.
    all_years=sorted({str(y) for s in snaps.values() for y in s.get('years',[]) if y},reverse=True)
    all_regions=sorted({c.get('region') for c in ctx.values() if c.get('region')},key=lambda x:(REGIONS.index(x) if x in REGIONS else 999,x))
    all_motifs=Counter(x['group'] for vv in motifs.values() for x in vv)
    if motif and motif not in all_motifs and any(x['category']==motif for vv in motifs.values() for x in vv):all_motifs[motif]=1
    region_scope=[c for c in ctx.values() if not region or c.get('region')==region]
    all_cities=sorted({c.get('city') for c in region_scope if c.get('city')})
    city_scope=[c for c in region_scope if not city or c.get('city')==city]
    all_sies=sorted({c.get('sie') for c in city_scope if c.get('sie')})
    sie_scope=[c for c in city_scope if not sie or c.get('sie')==sie]
    all_inspectors=sorted({c.get('inspector') for c in sie_scope if c.get('inspector')})
    authority_scope=[c for c in sie_scope if (not inspector or c.get('inspector')==inspector)]
    all_control_directions=sorted({c.get('control_direction') for c in authority_scope if c.get('control_direction')})
    all_tribunals=sorted({value for c in authority_scope for value in _tribunal_values(c)})
    filter_options={'regions':all_regions,'cities':all_cities,'sies':all_sies,'inspectors':all_inspectors,'control_directions':all_control_directions,'tribunals':all_tribunals,'years':all_years,'procedures':[{'value':'dic','label':'DIC'},{'value':'rpc','label':'RPC / réclamation contentieuse'},{'value':'control','label':'Contrôle fiscal'},{'value':'contentieux','label':'Contentieux TA / CAA'}],
                    'outcomes':['en_cours','favorable','favorable_partiel','defavorable','contentieux','mixte','non_qualifie'],'axes':[*AXES,UNQUALIFIED],
                    'motifs':[x for x,_ in all_motifs.most_common()], 'amount_natures':[{'value':'ipbox_result','label':'Résultat IP BOX'},{'value':'is_gain','label':'Gain / enjeu d’IS'},{'value':'unqualified','label':'Nature à qualifier'}]}
    filter_options.update(activity_filter_options(snaps,activities,sector,naf_version))

    reg=defaultdict(lambda:{'fids':set(),'in_progress':0,'closed':0,'accepted':0,'adverse':0,'contentious':0,'mixed':0,'pdf':0,'learning':set(),'obs':0,
                            'axes':{a:set() for a in AXES},'axis_obs':Counter(),'motifs':Counter(),'submotifs':Counter(),'stages':Counter(),'processes':Counter(),
                            'active':0.0,'secured':0.0,'refunded':0.0,'redressed':0.0,'contested':0.0,'tracked':0.0,'sies':Counter(),'inspectors':Counter()})
    outcome_tot=Counter();proc_tot=Counter();axis_tot={a:set() for a in AXES};stage_tot=Counter();motif_tot=Counter();submotif_tot=Counter()
    pdf_for_year=None if not year else {r['family_id'] for r in rows("SELECT DISTINCT c.family_id FROM cases c JOIN documents d ON d.case_id=c.id WHERE c.validated=1 AND c.fiscal_years LIKE ?",('%'+str(year)+'%',))}
    kpi={'families':len(selected),'in_progress':0,'closed':0,'accepted':0,'adverse':0,'contentious':0,'pdf_families':0,'learning_families':0,'observations':0,
         'active':0.0,'secured':0.0,'refunded':0.0,'redressed':0.0,'contested':0.0,'tracked':0.0}
    learning_fams=set()
    motif_navigation={family:{'families':set(),'groups':defaultdict(set)} for family in (*FAMILIES,UNQUALIFIED)}
    for fid in selected:
        s=snaps[fid];c=ctx.get(fid,{});rname=c.get('region') or 'Non localisé';d=reg[rname];d['fids'].add(fid)
        out=s.get('outcome') or 'non_qualifie';outcome_tot[out]+=1
        if s.get('lifecycle')=='en_cours':d['in_progress']+=1;kpi['in_progress']+=1
        if s.get('lifecycle')=='cloture':d['closed']+=1;kpi['closed']+=1
        if out in {'favorable','favorable_partiel'}:d['accepted']+=1;kpi['accepted']+=1
        if out=='defavorable':d['adverse']+=1;kpi['adverse']+=1
        if out=='contentieux':d['contentious']+=1;kpi['contentious']+=1
        if out=='mixte':d['mixed']+=1
        if (s.get('has_pdf') if pdf_for_year is None else fid in pdf_for_year):d['pdf']+=1;kpi['pdf_families']+=1
        d['stages'][s.get('current_stage') or 'À qualifier']+=1;stage_tot[s.get('current_stage') or 'À qualifier']+=1
        for p in (s.get('process_lanes') or s.get('paths') or []):
            if p and p!='Non qualifié':d['processes'][p]+=1;proc_tot[p]+=1
        if c.get('sie'):d['sies'][c['sie']]+=1
        if c.get('inspector'):d['inspectors'][c['inspector']]+=1
        fm=scoped_motifs.get(fid,[])
        if fm:learning_fams.add(fid);d['learning'].add(fid)
        seen_groups=set()
        for x in fm:
            for a in x['axes']:
                if a in AXES:
                    d['axes'][a].add(fid);axis_tot[a].add(fid);d['axis_obs'][a]+=len(x['evidence'])
            d['obs']+=len(x['evidence']);kpi['observations']+=len(x['evidence'])
            cat=x['group'];sub=x.get('submotive') or 'À qualifier'
            if cat not in seen_groups:
                d['motifs'][cat]+=1;motif_tot[cat]+=1;seen_groups.add(cat)
            d['submotifs'][sub]+=1;submotif_tot[sub]+=1
            for family in x['families']:
                motif_navigation[family]['families'].add(fid)
                motif_navigation[family]['groups'][cat].add(fid)
        m=money.get(fid,{})
        for key,src in [('active','active'),('secured','secured'),('refunded','refunded'),('redressed','adverse'),('contested','contested'),('tracked','tracked')]:
            val=float(m.get(src,0) or 0);d[key]+=val;kpi[key]+=val
    kpi['learning_families']=len(learning_fams);kpi['regions']=len([r for r in reg if r!='Non localisé']);kpi['pdf_coverage']=round(100*kpi['pdf_families']/max(1,kpi['families']),1);kpi['learning_coverage']=round(100*kpi['learning_families']/max(1,kpi['families']),1)
    for k in ('active','secured','refunded','redressed','contested','tracked'):kpi[k]=round(kpi[k],2)

    # Three separate notions. A pending TA proves a disputed position in the
    # workflow, NOT a documented final rejection or a rejection motif.
    # A PR contains a proposed rectification, not an established final debt.
    def _procedural_indicators(ids):
        present={"ta":[], "ta_inferred_prior_refusal":[], "cf":[], "dic":[], "rpc":[], "multi_process":[], "pr":[]}
        for family_id in ids:
            snap=snaps[family_id]
            lanes=' | '.join(snap.get('process_lanes') or snap.get('paths') or []).lower()
            names=[x for x in (snap.get('process_lanes') or snap.get('paths') or []) if x and x!='Non qualifié']
            outcome_value=snap.get('outcome') or 'non_qualifie'
            if 'contentieux' in lanes or 'ta /' in lanes or outcome_value=='contentieux':
                present['ta'].append(family_id)
                # Prior unfavorable administrative position is inferred only as
                # a procedural antecedent of this court appeal.
                present['ta_inferred_prior_refusal'].append(family_id)
            if 'contrôle fiscal' in lanes or 'controle fiscal' in lanes:present['cf'].append(family_id)
            if 'dic' in lanes:present['dic'].append(family_id)
            if 'rpc' in lanes or 'réclamation' in lanes:present['rpc'].append(family_id)
            if len(names)>1:present['multi_process'].append(family_id)
        # PR detection is restricted to real event stage codes and these
        # selected families; a generic family outcome cannot imply PR.
        if ids:
            selected_ids=set(ids)
            pr_ids=set()
            for rec in rows("SELECT family_id,stage_code,procedure_path,summary FROM case_events"):
                if rec.get('family_id') not in selected_ids:continue
                stage=str(rec.get('stage_code') or '').lower()
                is_pr=stage in {'cf_proposal','proposition_rectification'}
                in_cf=rec.get('procedure_path')=='control' or stage.startswith('cf_') or stage in {'controle_en_cours','recours_hierarchique'}
                if is_pr or (in_cf and re.search(r'\bPR\b|proposition de rectification',str(rec.get('summary') or ''),flags=re.I)):
                    pr_ids.add(rec['family_id'])
            present['pr']=sorted(pr_ids)
        return {"counts":{key:len(set(fids)) for key,fids in present.items()},
                "family_ids":{key:sorted(set(fids)) for key,fids in present.items()},
                "method":"TA : position administrative défavorable préalable présumée dans le parcours, non assimilée à un rejet final prouvé. PR : rectification proposée, non définitivement établie. Les familles peuvent apparaître dans plusieurs voies."}

    def _issue_distribution(ids):
        counts={'rejected':0,'validated':0,'in_progress':0,'mixed':0,'unqualified':0}
        for _fid in ids:
            outcome_value=(snaps[_fid].get('outcome') or 'non_qualifie')
            if outcome_value=='defavorable':counts['rejected']+=1
            elif outcome_value in {'favorable','favorable_partiel'}:counts['validated']+=1
            elif outcome_value in {'en_cours','contentieux'}:counts['in_progress']+=1
            elif outcome_value=='mixte':counts['mixed']+=1
            else:counts['unqualified']+=1
        counts['classified']=counts['rejected']+counts['validated']+counts['in_progress']
        counts['total']=len(ids)
        # Mixed/unknown outcomes are excluded; they remain visible, never
        # silently interpreted as validations or rejections.
        counts['rejection_pct']=round(100*counts['rejected']/counts['classified'],1) if counts['classified'] else None
        counts['basis']='Statut de dossier actuel, hors historique des rejets préalables au TA. Taux non assimilable à la fréquence des refus.'
        return counts
    issue_kpis=_issue_distribution(selected)
    procedure_indicators=_procedural_indicators(selected)
    # Nature totals are informational, not combined with the IS bucket KPIs.
    nature_totals={'ipbox_result':0.0,'is_gain':0.0,'unqualified_rows':0}
    for _fin in fin_rows:
        if _fin.get('family_id') not in selected_set:continue
        if year and str(_fin.get('fiscal_year') or '')!=str(year):continue
        nature_totals['ipbox_result']+=float(_fin.get('ipbox_result_amount') or 0)
        nature_totals['is_gain']+=float(_fin.get('is_gain_amount') or 0)
        if _fin.get('amount_basis')=='unqualified':nature_totals['unqualified_rows']+=1
    for _k in ('ipbox_result','is_gain'):nature_totals[_k]=round(nature_totals[_k],2)
    # Existing documentary maturity is retained as a separate, explainable corpus indicator.
    base_scores={}
    for rname in [r for r in reg if r!='Non localisé']:
        try:
            ro=region_operational(rname,snaps);base_scores[rname]={'knowledge':ro.get('knowledge_score',{}),'vigilance':ro.get('vigilance_index',{}),'collection':ro.get('collection_priority',{})}
        except Exception:base_scores[rname]={}

    region_rows=[]
    for rname,d in reg.items():
        n=len(d['fids']);pdf=d['pdf'];learn=len(d['learning'])
        top_axis=max(AXES,key=lambda a:len(d['axes'][a])) if any(d['axes'].values()) else ''
        region_rows.append({'region':rname,'families':n,'in_progress':d['in_progress'],'closed':d['closed'],'accepted':d['accepted'],'adverse':d['adverse'],'contentious':d['contentious'],'mixed':d['mixed'],
            'pdf_families':pdf,'pdf_coverage':round(100*pdf/max(1,n),1),'learning_families':learn,'learning_coverage':round(100*learn/max(1,n),1),'observations':d['obs'],
            'axes':{a:len(d['axes'][a]) for a in AXES},'axis_observations':dict(d['axis_obs']),'dominant_axis':top_axis,'top_motifs':[{'label':k,'count':v} for k,v in d['motifs'].most_common(5)],
            'top_submotifs':[{'label':k,'count':v} for k,v in d['submotifs'].most_common(5)],'top_stages':[{'label':k,'count':v} for k,v in d['stages'].most_common(5)],
            'top_sies':[{'label':k,'count':v} for k,v in d['sies'].most_common(5)],'top_inspectors':[{'label':k,'count':v} for k,v in d['inspectors'].most_common(5)],
            'amounts':{'active':round(d['active'],2),'secured':round(d['secured'],2),'refunded':round(d['refunded'],2),'redressed':round(d['redressed'],2),'contested':round(d['contested'],2),'tracked':round(d['tracked'],2)},
            'learning_label':_learning_label(pdf,learn,n),'issue_kpis':_issue_distribution(d['fids']),'procedure_indicators':_procedural_indicators(d['fids']),**base_scores.get(rname,{})})
    region_rows.sort(key=lambda x:(x['families'],x['learning_families'],x['pdf_families']),reverse=True)

    top_motif_labels=[x for x,_ in motif_tot.most_common(8)]
    heat_axes={'columns':AXES,'rows':[{'region':r['region'],'values':[r['axes'].get(a,0) for a in AXES]} for r in region_rows if r['region']!='Non localisé']}
    heat_motifs={'columns':top_motif_labels,'rows':[]}
    for r in region_rows:
        if r['region']=='Non localisé':continue
        d=reg[r['region']];heat_motifs['rows'].append({'region':r['region'],'values':[int(d['motifs'].get(m,0)) for m in top_motif_labels]})

    outcomes=[]
    for r in region_rows:
        outcomes.append({'region':r['region'],'favorable':r['accepted'],'defavorable':r['adverse'],'contentieux':r['contentious'],'en_cours':r['in_progress'],'mixte':r['mixed']})

    # Annual view: number of selected families covering each year, classified by current state.
    timeline=defaultdict(lambda:Counter())
    for fid in selected:
        s=snaps[fid];years=[str(x) for x in s.get('years',[]) if x]
        if year:years=[x for x in years if x==str(year)]
        for y in years:
            timeline[y]['families']+=1;timeline[y][s.get('outcome') or 'non_qualifie']+=1
    timeline_rows=[{'year':y,**dict(c)} for y,c in sorted(timeline.items())]

    # Financial ventilation by fiscal year for the exact filtered family set.
    # This is deliberately recomputed from annual canonical rows so a multi-year family
    # never has its total duplicated across every year displayed in the BI.
    finance_year=defaultdict(lambda:{'families':set(),'tracked':0.0,'active':0.0,'secured':0.0,'refunded':0.0,'redressed':0.0,'contested':0.0})
    for fr in fin_rows:
        fid=fr.get('family_id')
        if fid not in selected_set:continue
        fy=str(fr.get('fiscal_year') or '').strip() or 'À qualifier'
        if year and fy!=str(year):continue
        d=finance_year[fy];d['families'].add(fid)
        d['tracked']+=_value(fr,'tracked');d['active']+=_value(fr,'active');d['secured']+=_value(fr,'secured');d['refunded']+=_value(fr,'refunded');d['redressed']+=_value(fr,'adverse');d['contested']+=_value(fr,'contested')
    finance_by_year=[]
    for fy,d in sorted(finance_year.items(),key=lambda kv:kv[0],reverse=True):
        finance_by_year.append({'year':fy,'families':len(d['families']),**{k:round(float(d[k]),2) for k in ('tracked','active','secured','refunded','redressed','contested')}})

    table=[]
    for fid in selected:
        s=snaps[fid];c=ctx.get(fid,{});fm=scoped_motifs.get(fid,[]);axis_c=Counter();mot_c=Counter()
        for x in fm:
            for a in x['axes']:axis_c[a]+=len(x['evidence'])
            mot_c[x['group']]=1
        mm=money.get(fid,{})
        table.append({'family_id':fid,'company':c.get('company') or s.get('company'),'region':c.get('region') or 'Non localisé','activity':activities.get(fid),'city':c.get('city') or 'À qualifier','postcode':c.get('postcode') or '','city_basis':c.get('city_basis') or 'missing','sie':c.get('sie') or 'À qualifier','inspector':c.get('inspector') or '',
                      'control_direction':c.get('control_direction') or '', 'control_unit':c.get('control_unit') or '', 'tribunal':c.get('tribunal') or '', 'tribunals_all':c.get('tribunals_all') or [],
                      'years':s.get('years',[]),'processes':[p for p in (s.get('process_lanes') or s.get('paths') or []) if p!='Non qualifié'],
                      'map_lanes':[k for k,ys in (s.get('procedure_years') or {}).items() if not year or str(year) in map(str,ys)],
                      'procedure_amounts':procedure_amounts[fid],
                      'annual_procedures':annual_processes.get(fid,[]) if year else [],
                      'annual_procedure_status':('confirmed' if any(x['status']=='confirmed' for x in annual_processes.get(fid,[])) else
                                                 'inferred' if annual_processes.get(fid) else 'unqualified') if year else '',
                      'current_stage':s.get('current_stage'),'lifecycle':s.get('lifecycle'),'outcome':s.get('outcome'),
                      'cf_related_devices':s.get('cf_related_devices',[]),'cf_scope_sources':s.get('cf_scope_sources',[]),
                      'has_pdf':bool(s.get('has_pdf') if pdf_for_year is None else fid in pdf_for_year),'learning':bool(fm),'axis':axis_c.most_common(1)[0][0] if axis_c else 'Non qualifié','motif':mot_c.most_common(1)[0][0] if mot_c else '',
                      'motif_families':[family for family in (*FAMILIES,UNQUALIFIED) if any(family in x['families'] for x in fm)],
                      'motif_groups':list(mot_c),'motif_evidence':[e for x in fm for e in x['evidence']],
                      'rejection_motifs':summarize_rejection_motifs([e for x in fm for e in x['evidence']],year=year,procedure=procedure),
                      'tracked':round(float(mm.get('tracked',0) or 0),2),'active':round(float(mm.get('active',0) or 0),2),'secured':round(float(mm.get('secured',0) or 0),2),'refunded':round(float(mm.get('refunded',0) or 0),2),'redressed':round(float(mm.get('adverse',0) or 0),2),'contested':round(float(mm.get('contested',0) or 0),2),
                      'needs_qualification':bool(float(mm.get('adverse',0) or 0)>0 and not fm),
                      'multi_process':len([p for p in (s.get('process_lanes') or s.get('paths') or []) if p!='Non qualifié'])>1})
    table.sort(key=lambda x:(x['active']+x['redressed'],x['learning'],x['company']),reverse=True)

    # Quality gate: only realized adverse money needs a rejection motif. Active exposure is not a motif.
    q_adv=kpi_detail('adverse',region,family_ids=selected,year=year,procedure=procedure) if selected else {'qualification':{},'lines':[]}
    qsrc=q_adv.get('qualification',{}) or {}
    # Scope before the ranked display limit: excluded dossiers/years must not
    # displace selected lines from the queue or change its complete totals.
    backlog=[x for x in (qsrc.get('backlog') or []) if x.get('family_id') in selected_set
             and (not year or str(x.get('fiscal_year') or '')==str(year))]
    unqualified_lines=[x for x in q_adv.get('lines',[]) if not x.get('motif_qualification',{}).get('qualified')]
    unqualified_amount=round(float(qsrc.get('unqualified_amount') or 0),2)
    adverse_total=round(float(kpi.get('redressed') or 0),2)
    qualified_amount=max(0.0,round(adverse_total-unqualified_amount,2))
    qscope={**qsrc,'backlog':backlog,'unqualified_amount':unqualified_amount,'qualified_amount':qualified_amount,
            'unqualified_lines':len(unqualified_lines),'coverage_pct':round(100*qualified_amount/max(.01,adverse_total),1) if adverse_total else 100.0}
    qual={
      'adverse':qscope,
      'total_unqualified':unqualified_amount,
      'families_to_review':len({x.get('family_id') for x in unqualified_lines if x.get('family_id')})
    }
    # A family may have several documented adverse themes while the redressed amount
    # still cannot be attributed to ONE dominant cause. Keep that distinction visible.
    q_by_family=defaultdict(list)
    for x in unqualified_lines:
        q_by_family[x.get('family_id')].append(x)
    for item in table:
        if item.get('family_id') in q_by_family:
            item['needs_qualification']=True
            item['qualification_years']=[x.get('fiscal_year') for x in q_by_family[item['family_id']] if x.get('fiscal_year')]
            item['qualification_amount']=round(sum(float(x.get('metric_amount') or 0) for x in q_by_family[item['family_id']]),2)
    restricted_posture=bool(city or inspector or control_direction or tribunal or year or procedure or outcome or axis or motif or q or amount_nature or sector or activity or naf_version)
    # Posture: un suivi longitudinal régional n'est PAS un résultat d'un filtre exercice/ville.
    # Ne pas afficher des séries issues d'un autre dénominateur sous les KPIs du périmètre.
    posture=({'sies':[],'shifts':[],'amount_effects':[],'composition_adjusted':[],
              'insights':[],'region_shifts':[],'region_amount_effects':[],
              'filter_note':'Non calculé sur cette sélection : les indicateurs de posture nécessitent une analyse longitudinale et un corpus comparable.'}
             if restricted_posture else posture_intelligence(region))
    if sie:
        posture={**posture,'sies':[x for x in posture.get('sies',[]) if x.get('sie')==sie],'shifts':[x for x in posture.get('shifts',[]) if x.get('sie')==sie],'amount_effects':[x for x in posture.get('amount_effects',[]) if x.get('sie')==sie],'composition_adjusted':[x for x in posture.get('composition_adjusted',[]) if x.get('sie')==sie],'insights':[x for x in posture.get('insights',[]) if not x.get('sie') or x.get('sie')==sie]}
    if inspector:
        posture={**posture,'filter_note':"Le filtre inspecteur s'applique au portefeuille, aux montants et aux motifs. Les séries de posture restent calculées au niveau SIE faute d'un échantillon individuel suffisamment robuste."}
    insights=[]
    # Beyond-eye insights: temporal posture shifts and amount effects come first.
    insights.extend(posture.get('insights',[])[:6])
    if qual['total_unqualified']>0:
        insights.append({'kind':'data_quality','title':'Qualification nécessaire avant conclusion','value':f"{qual['families_to_review']} dossier(s)",
                         'detail':f"{qual['total_unqualified']:,.0f} € de refus/redressement n'ont pas encore de motif attribuable avec assez de fiabilité. Ils sont exclus des statistiques de motifs.".replace(',',' ')})
    # A dominant motive is only surfaced when it repeats across distinct families.
    if motif_tot:
        m,cnt=motif_tot.most_common(1)[0]
        if cnt>=2:insights.append({'kind':'risk_pattern','title':'Motif adverse récurrent','value':m,'detail':f"Documenté dans {cnt} famille(s) distincte(s) du filtre courant."})
    low=[r for r in region_rows if r['families']>=3 and r['pdf_coverage']<30]
    if low:
        low.sort(key=lambda x:x['families'],reverse=True);insights.append({'kind':'collection','title':'Priorité de collecte','value':low[0]['region'],'detail':f"{low[0]['families']-low[0]['pdf_families']} dossier(s) sans PDF sur {low[0]['families']}."})

    # Explicit nature of the financial amount per dossier. A result IP BOX and an IS gain are distinct notions.
    fin_natures=defaultdict(set)
    for fr in fin_rows:
        if fr.get('family_id') in selected_set:
            lbl=fr.get('amount_basis_label') or ''
            if lbl:fin_natures[fr.get('family_id')].add(lbl)
    for item in table:
        labels=sorted(fin_natures.get(item.get('family_id'),set()))
        item['amount_basis_label']=' + '.join(labels) if labels else 'Nature du montant à qualifier'

    _primary=round(float(kpi.get('active') or 0)+float(kpi.get('secured') or 0)+float(kpi.get('redressed') or 0),2)
    _tracked=round(float(kpi.get('tracked') or 0),2)
    fin_integrity={'ok':abs(_tracked-_primary)<.01,'tracked_total':_tracked,'primary_total':_primary,'difference':round(_tracked-_primary,2),
                   'scope_note':'Réconciliation calculée sur le périmètre exact des filtres BI actifs.'}
    try:
        from .comment_intelligence import comment_summary_for_families
        operational_intelligence=comment_summary_for_families(selected,limit=8)
    except Exception:
        operational_intelligence={'open_actions':0,'evidence_gaps':0,'date_anomalies':0,'top_actions':[],'latest_milestones':[]}
    # Smart business-rule signals: these are derived controls, not legal conclusions.
    smart_rules=[]
    if float(kpi.get('contested') or 0)>0:
        smart_rules.append({'kind':'contentious_stock','title':'Stock défavorable actuellement contesté','value':round(float(kpi['contested']),2),
          'detail':"Ce montant est déjà inclus dans « refusé/redressé » : le contentieux est une phase de protestation, pas une exposition encore neutre."})
    if float(kpi.get('refunded') or 0)>0:
        smart_rules.append({'kind':'secured_subset','title':'Remboursement inclus dans le sécurisé','value':round(float(kpi['refunded']),2),
          'detail':"Le remboursé n'est jamais additionné une seconde fois au sécurisé."})
    if fin_integrity.get('ok'):
        smart_rules.append({'kind':'money_conservation','title':'Conservation financière contrôlée','value':round(float(fin_integrity.get('tracked_total') or 0),2),
          'detail':"Enjeu suivi = actif + sécurisé + refusé/redressé ; les sous-ensembles remboursé et contesté restent inclus dans leur parent."})

    scope_filters={'region':region,'city':city,'sie':sie,'inspector':inspector,'control_direction':control_direction,'tribunal':tribunal,'year':year,'procedure':procedure,'outcome':outcome,'axis':axis,'motif':motif,'q':q,'amount_nature':amount_nature,'sector':sector,'activity':activity,'naf_version':naf_version}
    traceability=scope_metadata(scope_filters,table)
    return {
      'generated_at':traceability['generated_at'],'traceability':traceability,
      'filters':scope_filters,'filter_options':filter_options,'kpis':kpi,
      'sector_bi':build_sector_bi(table),'rejection_region_matrix':build_rejection_region_matrix(table),
      'rejection_sector_matrix':build_rejection_sector_matrix(table),
      'regions':region_rows,'heatmap_axes':heat_axes,'heatmap_motifs':heat_motifs,'outcomes':outcomes,'timeline':timeline_rows,'finance_by_year':finance_by_year,
      'motif_navigation':[{'family':family,'support_families':len(value['families']),
                           'groups':[{'label':label,'count':len(ids)} for label,ids in sorted(value['groups'].items(),key=lambda pair:(-len(pair[1]),pair[0]))]}
                          for family,value in motif_navigation.items() if family in FAMILIES or value['families']],
      'issue_kpis':issue_kpis,'procedure_indicators':procedure_indicators,'milestone_timeline':build_timeline(selected,year),'nature_totals':nature_totals,'top_motifs':[{'label':k,'count':v} for k,v in motif_tot.most_common(12)],'top_submotifs':[{'label':k,'count':v} for k,v in submotif_tot.most_common(12)],
      'processes':[{'label':k,'count':v} for k,v in proc_tot.most_common()], 'stages':[{'label':k,'count':v} for k,v in stage_tot.most_common(12)],
      'families':table,'evidence_signals':_perimeter_evidence_signals(selected,year,snaps,ctx,scoped_motifs,procedure),'insights':insights,'posture':posture,'qualification':qual,'financial_integrity':fin_integrity,'smart_rules':smart_rules,'operational_intelligence':operational_intelligence,
      'scope_note':('Exercice filtré : les montants sont uniquement ceux de l’exercice et la procédure est reliée explicitement au même exercice. Les issues sont les situations actuelles des dossiers, pas une décision historique reconstituée par exercice.' if year else 'Toutes les agrégations chiffrées ci-dessus suivent les filtres actifs ; une ville estimée depuis un libellé SIE doit être confirmée.'),
      'method_note':"Les heatmaps et motifs portent uniquement sur des objections défavorables confirmées sur PDF. Le suivi Excel sert au portefeuille, aux montants et à la posture opérationnelle mais ne crée jamais un motif juridique. Les acceptations/remboursements n'ont pas besoin d'un motif de risque. Une exposition encore active n'est pas forcée dans une taxonomie tant qu'aucune objection adverse n'est documentée. Un dossier au TA/contentieux est déjà compté dans refusé/redressé et le montant contesté n'est qu'un sous-ensemble. Seuls les montants refusés/redressés sans attribution suffisamment fiable entrent dans la file de qualification utilisateur. Les signaux de changement de posture et d'effet d'enjeu sont descriptifs, datés et accompagnés de leur taille d'échantillon."
    }


def self_test():
    import time
    tests=[]
    t0=time.perf_counter();base=regional_bi();elapsed=round((time.perf_counter()-t0)*1000,1)
    tests.append({'name':'Vue BI nationale charge le portefeuille','ok':base['kpis']['families']>=100,'detail':f"{base['kpis']['families']} familles · {elapsed} ms à froid"})
    tests.append({'name':'Heatmap axes cohérente','ok':len(base.get('heatmap_axes',{}).get('columns',[]))==3 and len(base.get('heatmap_axes',{}).get('rows',[]))>=1,'detail':f"{len(base.get('heatmap_axes',{}).get('rows',[]))} région(s)"})
    tests.append({'name':'Drill-down dossiers présent','ok':len(base.get('families',[]))==base['kpis']['families'],'detail':f"{len(base.get('families',[]))} lignes"})
    reg='Nouvelle-Aquitaine';d=regional_bi(region=reg)
    tests.append({'name':'Filtre région strict','ok':bool(d['families']) and all(x.get('region')==reg for x in d['families']),'detail':f"{len(d['families'])} dossier(s)"})
    nonzero_regions=[x for x in d.get('regions',[]) if int(x.get('families') or 0)>0]
    tests.append({'name':'Région sélectionnée sans cartes zéro parasites','ok':len(nonzero_regions)==1 and nonzero_regions[0].get('region')==reg,'detail':str([(x.get('region'),x.get('families')) for x in nonzero_regions])})
    unresolved_city=[x for x in d.get('families',[]) if not str(x.get('city') or '').strip() or x.get('city')=='À qualifier']
    tests.append({'name':'Backlog ville identifiable dossier par dossier','ok':len(unresolved_city)>=0 and all(x.get('family_id') for x in unresolved_city),'detail':f"{len(unresolved_city)} dossier(s) à qualifier sur {len(d.get('families',[]))}"})
    bad_city_labels={'Gironde','Dordogne','Gers','Hérault','Haute-Garonne','Hautes-Pyrénées','Savoie','Somme','Bouches-du-Rhône','Meurthe-et-Moselle'}
    na_cities=set(d.get('filter_options',{}).get('cities') or [])
    tests.append({'name':'Composition Nouvelle-Aquitaine sans départements déguisés en villes','ok':not (na_cities & bad_city_labels) and 'Bordeaux' in na_cities,'detail':', '.join(sorted(na_cities))})
    idf=regional_bi(region='Île-de-France');idf_sies=set(idf.get('filter_options',{}).get('sies') or [])
    tests.append({'name':'SIE régionaux/génériques non fabriqués','ok':'SIE Idf' not in idf_sies and not any('Ddfi' in x for x in idf_sies),'detail':f"{len(idf_sies)} SIE/service(s) qualifié(s) en Île-de-France"})
    ctrl_opts=base.get('filter_options',{}).get('control_directions') or []
    if ctrl_opts:
        ctrl=ctrl_opts[0];dcx=regional_bi(control_direction=ctrl)
        tests.append({'name':'Filtre direction de contrôle strict','ok':bool(dcx['families']) and all(x.get('control_direction')==ctrl for x in dcx['families']),'detail':f"{ctrl} · {len(dcx['families'])} dossier(s)"})
    caa='CAA · juridiction à qualifier';dca=regional_bi(tribunal=caa)
    tests.append({'name':'CAA non nommée conservée à qualifier','ok':len(dca['families'])>=1 and all(x.get('tribunal')==caa or caa in (x.get('tribunals_all') or []) for x in dca['families']),'detail':f"{len(dca['families'])} dossier(s) dans le périmètre CAA à qualifier"})
    cities=base.get('filter_options',{}).get('cities') or []
    if cities:
        city=cities[0];dc=regional_bi(city=city)
        tests.append({'name':'Filtre ville strict et synchronisé','ok':bool(dc['families']) and all(x.get('city')==city for x in dc['families']),'detail':f"{city} · {len(dc['families'])} dossier(s)"})
    tech=regional_bi(axis=AXES[0])
    tests.append({'name':'Filtre axe technique exploitable','ok':tech['kpis']['families']>0 and tech['kpis']['learning_families']>0,'detail':f"{tech['kpis']['families']} famille(s)"})
    checks=[]
    for key,regkey in [('active','active'),('secured','secured'),('refunded','refunded'),('redressed','redressed'),('contested','contested'),('tracked','tracked')]:
        lhs=round(float(base['kpis'].get(key) or 0),2);rhs=round(sum(float(r.get('amounts',{}).get(regkey) or 0) for r in base['regions']),2);checks.append(abs(lhs-rhs)<.01)
    tests.append({'name':'Montants BI réconciliés avec les régions','ok':all(checks),'detail':'tracked / active / secured / refunded / redressed / contested'})
    fy=base.get('finance_by_year') or [];fy_sum=round(sum(float(x.get('tracked') or 0) for x in fy),2);tests.append({'name':'Ventilation annuelle réconciliée','ok':abs(fy_sum-round(float(base['kpis'].get('tracked') or 0),2))<.01,'detail':f"{len(fy)} exercice(s) · {fy_sum:.0f} €"})
    note=base.get('method_note') or ''
    tests.append({'name':'Règle de preuve affichée','ok':'PDF' in note and 'Excel' in note,'detail':'motifs PDF distincts du suivi Excel'})
    # Reliability gate: favorable money must never be classified as an adverse risk motif.
    secured=kpi_detail('secured');refunded=kpi_detail('refunded');active=kpi_detail('active');adverse=kpi_detail('adverse')
    tests.append({'name':'Succès sans faux motif de risque','ok':not secured.get('by_axis') and not refunded.get('by_axis') and not secured.get('risk_analysis_applicable') and not refunded.get('risk_analysis_applicable'),'detail':f"{secured['total']:.0f} € sécurisé · {refunded['total']:.0f} € remboursé"})
    tests.append({'name':'Exposition active non forcée dans un motif','ok':not active.get('risk_analysis_applicable') and not active.get('by_axis') and not active.get('qualification',{}).get('unqualified_amount'),'detail':f"{active['total']:.0f} € suivis sans taxonomie forcée"})
    qa=adverse.get('qualification',{});classified=sum(float(x.get('amount') or 0) for x in adverse.get('by_axis',[]))
    tests.append({'name':'Motifs redressés limités à la part qualifiée','ok':abs(classified-float(qa.get('qualified_amount') or 0))<.01 and classified<=adverse['total'],'detail':f"{classified:.0f} € qualifiés / {adverse['total']:.0f} € redressés"})
    tests.append({'name':'File de qualification adverse explicite','ok':float(qa.get('unqualified_amount') or 0)>=0 and qa.get('coverage_pct') is not None,'detail':f"couverture {qa.get('coverage_pct')} % · {qa.get('unqualified_lines')} ligne(s) à qualifier"})
    posture=base.get('posture') or {}
    tests.append({'name':'Posture et ruptures datées disponibles','ok':posture.get('points',0)>0 and 'region_shifts' in posture and 'amount_thresholds' in posture,'detail':f"{posture.get('points',0)} signaux · {len(posture.get('region_shifts',[]))} rupture(s) régionale(s)"})
    fin=portfolio_kpis();rec=fin.get('reconciliation',{});tests.append({'name':'Conservation financière stricte','ok':bool(rec.get('ok')),'detail':f"suivi {rec.get('tracked_total',0):.0f} € = primaire {rec.get('primary_total',0):.0f} €"})
    occ=portfolio_kpis('Occitanie');om={x['key']:x['amount'] for x in occ.get('kpis',[])};tests.append({'name':'Occitanie : rejets/contentieux visibles','ok':om.get('adverse',0)>0 and om.get('contested',0)>0 and om.get('active',0)<om.get('adverse',0),'detail':f"actif {om.get('active',0):.0f} € · refusé {om.get('adverse',0):.0f} € · contesté {om.get('contested',0):.0f} €"})
    tests.append({'name':'Sous-ensembles financiers bornés','ok':om.get('refunded',0)<=om.get('secured',0)+.01 and om.get('contested',0)<=om.get('adverse',0)+.01,'detail':'remboursé ≤ sécurisé ; contesté ≤ refusé'})
    # Drill-down financial scope must remain identical to the active BI scope.
    bd=regional_bi(region='Nouvelle-Aquitaine',city='Bordeaux')
    bd_ids=[x.get('family_id') for x in bd.get('families',[]) if x.get('family_id')]
    bd_fin=kpi_detail('tracked','Nouvelle-Aquitaine',family_ids=bd_ids)
    tests.append({'name':'Drill-down financier Ville = KPI Ville','ok':abs(float(bd_fin.get('total') or 0)-float(bd.get('kpis',{}).get('tracked') or 0))<.01,
                  'detail':f"Bordeaux {bd.get('kpis',{}).get('tracked',0):.0f} € · détail {bd_fin.get('total',0):.0f} €"})
    bd20=regional_bi(region='Nouvelle-Aquitaine',city='Bordeaux',year='2020')
    bd20_ids=[x.get('family_id') for x in bd20.get('families',[]) if x.get('family_id')]
    bd20_fin=kpi_detail('tracked','Nouvelle-Aquitaine',family_ids=bd20_ids,year='2020')
    tests.append({'name':'Drill-down financier conserve exercice actif','ok':abs(float(bd20_fin.get('total') or 0)-float(bd20.get('kpis',{}).get('tracked') or 0))<.01,
                  'detail':f"Bordeaux 2020 {bd20.get('kpis',{}).get('tracked',0):.0f} € · détail {bd20_fin.get('total',0):.0f} €"})
    return {'ok':all(t['ok'] for t in tests),'elapsed_ms':elapsed,'tests':tests}

