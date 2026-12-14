"""Explainable criterion proximity, independent of legal outcomes and proof quality."""
from .admin_units import normalize_sie
from .learning_insights import city_key
from .procedure_truth import normalize_procedure


def relevance(candidate, context):
    criteria=[]
    def add(key,label,weight,observed,state,points=None):
        criteria.append({'key':key,'label':label,'requested':context.get(key,''),'observed':observed,
                         'state':state,'weight':weight,'points':weight if state=='matched' else points or 0})
    for key,label,weight in [('region','Région',10),('city','Ville',15),('sie','SIE',25)]:
        target=context.get(key)
        if not target:continue
        values=candidate.get('cities',[]) if key=='city' else [candidate.get(key)]
        if isinstance(values,str):values=[values]
        values=[v for v in values if v and city_key(v) not in {'a qualifier','non localise','non localisee'}]
        norm=normalize_sie if key=='sie' else city_key
        state='matched' if any(norm(v)==norm(target) for v in values) else 'different' if values else 'missing'
        add(key,label,weight,values,state)
    a=candidate.get('activity') or {}
    if context.get('activity'):
        version,_,code=context['activity'].partition(':')
        state=('matched' if a.get('version')==version and a.get('code')==code else
               'partial' if a.get('version')==version and a.get('division')==code[:2] else 'different' if a.get('code') else 'missing')
        add('activity','Sous-activité NAF',35,a.get('code',''),state,20 if state=='partial' else 0)
    elif context.get('sector'):
        version,_,division=context['sector'].partition(':')
        state='matched' if a.get('version')==version and a.get('division')==division else 'different' if a.get('code') else 'missing'
        add('sector','Secteur',25,a.get('division',''),state)
    if context.get('procedure'):add('procedure','Procédure',15,normalize_procedure(context['procedure']),'matched')
    if context.get('year'):
        years=[str(v) for v in candidate.get('matching_years',[])]
        add('year','Exercice',10,years,'matched' if str(context['year']) in years else 'different' if years else 'missing')
    weight=sum(c['weight'] for c in criteria);points=sum(c['points'] for c in criteria)
    score=round(100*points/weight) if weight else 0
    specific=any(c['key'] in ('city','sie','activity') and c['state']=='matched' for c in criteria)
    activity_criterion=next((c for c in criteria if c['key'] in ('activity','sector')),None)
    activity_level=('subactivity' if activity_criterion and activity_criterion['key']=='activity' and activity_criterion['state']=='matched' else
                    'sector' if activity_criterion and activity_criterion['state'] in ('matched','partial') else
                    'different' if activity_criterion and activity_criterion['state']=='different' else 'missing')
    territory_criteria={c['key']:c['state'] for c in criteria if c['key'] in ('region','city','sie')}
    territory_level=next((key for key in ('sie','city','region') if territory_criteria.get(key)=='matched'),
                         'different' if 'different' in territory_criteria.values() else 'missing')
    activity_requested=activity_criterion is not None
    territory_requested=bool(territory_criteria)
    return {'score':score,'level':'forte' if score>=80 and specific else 'proche' if score>=50 else 'à explorer',
            'matched':[c['label'] for c in criteria if c['state']=='matched'],
            'partial':[c['label'] for c in criteria if c['state']=='partial'],
            'different':[c['label'] for c in criteria if c['state']=='different'],
            'missing':[c['label'] for c in criteria if c['state']=='missing'],
            'criteria':criteria,'matched_weight':points,'total_weight':weight,'legal_prediction':False,
            'activity_match':{'level':activity_level,'requested':activity_requested,
                              'label':{'subactivity':'Même sous-activité NAF','sector':'Même secteur NAF',
                              'different':'Activité différente','missing':'Activité du comparable non renseignée' if activity_requested else
                              'Activité à préciser dans votre dossier'}[activity_level]},
            'territory_match':{'level':territory_level,'requested':territory_requested,
                               'label':{'sie':'Même SIE','city':'Même ville','region':'Même région',
                               'different':'Territoire différent','missing':'Territoire du comparable non renseigné' if territory_requested else
                               'Territoire à préciser dans votre dossier'}[territory_level]}}


def relevance_sort_key(candidate,context=None):
    """Activity specificity precedes territorial proximity, before display limits."""
    result=relevance(candidate,context) if context is not None else candidate['relevance']
    activity_rank={'subactivity':2,'sector':1}.get(result['activity_match']['level'],0)
    territory_rank={'sie':3,'city':2,'region':1}.get(result['territory_match']['level'],0)
    same_city=any(c['key']=='city' and c['state']=='matched' for c in result['criteria'])
    return (-activity_rank,-territory_rank,-int(same_city),-result['score'],str(candidate.get('company','')).casefold(),candidate['family_id'])


def mission_comparables(*,region='',city='',sie='',sector='',activity='',naf_version='',procedure='',year='',exclude='',limit=20):
    from .local_context import related_cases, _validated_context
    ptype,year=_validated_context(procedure,year)
    limit=max(1,min(50,int(limit)))
    context={'region':region,'city':city,'sie':sie,'sector':sector,'activity':activity,
             'naf_version':naf_version,'procedure':ptype,'year':year,'exclude':exclude}
    geo=next(((k,context[k]) for k in ['region','city','sie'] if context[k]),None)
    act=('activity',activity) if activity else ('sector',sector) if sector else None
    geo_filters={geo[0]:geo[1]} if geo else {}
    activity_filters={k:context[k] for k in ['sector','activity','naf_version']}
    if activity:
        version,separator,code=str(activity).partition(':')
        if separator and version and len(code)>=2 and code[:2].isdigit():
            parent_sector=version+':'+code[:2]
            act=('sector',parent_sector)
            activity_filters={'sector':parent_sector,'naf_version':naf_version}
    axes={}
    shared={}
    def query(name,scope,geo_filters,activity_filters):
        result=related_cases(*scope,**geo_filters,**activity_filters,procedure=ptype,year=year,
                             exclude=exclude,limit=limit,rank_context=context,shared=shared)
        for case in result['cases']:case['relevance']=relevance(case,context)
        result['axis']=name;axes[name]=result
    if geo:query('territory',geo,geo_filters,{})
    if act:query('sector',act,{},activity_filters)
    if geo and act:query('cross',geo,geo_filters,activity_filters)
    combined={}
    for name,result in axes.items():
        for case in result['cases']:
            item=combined.setdefault(case['family_id'],{**case,'comparison_axes':[]})
            item['comparison_axes'].append(name)
    cases=sorted(combined.values(),key=relevance_sort_key)[:limit]
    all_ids={fid for result in axes.values() for fid in result.get('family_ids',[])}
    return {'context':context,'axes':axes,'cases':cases,'total':len(all_ids),'shown':len(cases),
            'method':'Classement par sous-activité et secteur, puis proximité territoriale (SIE, ville, région), avant la limite d’affichage. Le score départage ensuite les critères renseignés. Les pièces et les issues sont présentées séparément ; ce score ne prédit pas une décision.'}


def mission_discovery_options(*,region='',city='',sie='',sector='',activity='',naf_version='',procedure='',year='',exclude=''):
    from .local_context import discovery_options, _validated_context
    ptype,year=_validated_context(procedure,year)
    common={'procedure':ptype,'year':year,'exclude':exclude,'shared':{}}
    territory=discovery_options(**common,region=region,city=city,sie=sie)
    sectors=discovery_options(**common,sector=sector,activity=activity,naf_version=naf_version)
    facets={**{key:territory['facets'].get(key,[]) for key in ['regions','cities','sies']},
            **{key:sectors['facets'].get(key,[]) for key in ['sectors','activities']}}
    return {'procedure':ptype,'year':year,'facets':facets,'unclassified':sectors.get('unclassified',{}),
            'filters':{'region':region,'city':city,'sie':sie,'sector':sector,'activity':activity,'naf_version':naf_version,'exclude':exclude},
            'counts_basis':'independent_axes'}
