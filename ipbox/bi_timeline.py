"""Separate identified procedure lanes from observed milestone family counts."""
from .journey_engine import PROCESS_DEFS, build_family_journeys, year_tokens, bulk_journey_inputs
from .storage import rows
from .scope_policy import is_ipbox_record
from .portfolio_scope import active_family_ids

def aggregate_timeline(journeys, year='', manual_steps=()):
    year=str(year or '')
    lanes={typ:{'type':typ,'label':PROCESS_DEFS[typ]['short'],'ids':set(),'stage_ids':{code:set() for code,_,_ in PROCESS_DEFS[typ]['stages']}} for typ in ('DIC','CF','RPC','CONTENTIEUX','RESCRIT')}
    for fid,j in journeys.items():
        for p in j.get('processes',[]):
            typ=p.get('type'); lane=lanes.get(typ)
            if lane is None or (year and year not in {str(y) for y in p.get('years',[])}):continue
            lane['ids'].add(fid)
            for e in p.get('events',[]):
                if e.get('synthetic_anchor'):continue
                if year and year not in year_tokens(e.get('fiscal_years') or ''):continue
                code=e.get('stage_code_canonical') or e.get('stage_code')
                if code in lane['stage_ids']:lane['stage_ids'][code].add(fid)
    for step in manual_steps:
        if not is_ipbox_record(step):continue
        fid=step.get('family_id');typ=step.get('procedure_type')
        typ={'TA':'CONTENTIEUX','CAA':'CONTENTIEUX','PR':'CF','RH1':'CF','RH2':'CF'}.get(typ,typ)
        if fid not in journeys or typ not in lanes or (year and str(step.get('fiscal_year'))!=year):continue
        lane=lanes[typ];lane['ids'].add(fid)
        # A manually named round is not automatically a canonical stage.
        lane['stage_ids'].setdefault('manual_round',set()).add(fid)
    result=[]
    for typ,lane in lanes.items():
        labels=[(c,l) for c,l,_ in PROCESS_DEFS[typ]['stages']]
        if 'manual_round' in lane['stage_ids']:labels.append(('manual_round','Rounds saisis · jalon à qualifier'))
        count=len(lane['ids'])
        stages=[{'code':c,'label':label,'count':len(lane['stage_ids'][c]),
                 'family_ids':sorted(lane['stage_ids'][c]),'denominator':count,
                 'kind':'to_qualify' if c=='manual_round' else 'observed',
                 'definition':('Dossiers avec un round saisi manuellement, sans qualification automatique en jalon canonique.'
                               if c=='manual_round' else 'Dossiers distincts ayant au moins un événement non synthétique explicitement rattaché à ce jalon et à l’exercice sélectionné, le cas échéant.')}
                for c,label in labels]
        observed_ids=set().union(*(ids for code,ids in lane['stage_ids'].items() if code!='manual_round'))
        unobserved_ids=lane['ids']-observed_ids
        result.append({'type':typ,'label':lane['label'],'count':count,'family_ids':sorted(lane['ids']),
                       'scope_count':len(journeys),'observed_count':len(observed_ids),
                       'observed_family_ids':sorted(observed_ids),'unobserved_count':len(unobserved_ids),
                       'unobserved_family_ids':sorted(unobserved_ids),'stages':stages,
                       'definition':'Dossiers distincts avec cette voie identifiée dans le parcours ou un round saisi, y compris sans jalon observé. Un dossier peut figurer dans plusieurs voies.'})
    return {'lanes':result,'year':year,'scope_count':len(journeys),
            'method':'La voie compte les dossiers distincts identifiés, même sans jalon observé. Chaque jalon compte les dossiers avec un événement non synthétique, rapportés aux dossiers de sa voie. Les rounds saisis restent à qualifier. Les voies et jalons ne s’additionnent pas ; ils ne décrivent pas une position actuelle. Un exercice filtre les rattachements explicites ; la date du courrier ne vaut pas exercice fiscal. L’ordre est un repère de lecture, pas une chronologie obligatoire.'}

def build_timeline(family_ids, year=''):
    prefetched=bulk_journey_inputs()
    active_ids=active_family_ids()
    journeys={fid:build_family_journeys(fid,prefetched=prefetched.get(fid)) for fid in family_ids if fid in active_ids}
    exists=rows("SELECT name FROM sqlite_master WHERE type='table' AND name='sg_steps'")
    steps=rows('SELECT family_id,fiscal_year,procedure_type,device FROM sg_steps') if exists else []
    return aggregate_timeline(journeys,year,steps)
