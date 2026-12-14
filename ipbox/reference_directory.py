"""Référentiels suggérés, jamais une attribution automatique de compétence.

Juridictions: liste du Conseil d'État, consultée le 13/10/2026.
Communes: recherche officielle via geo.api.gouv.fr, avec repli local hors ligne.
SIE: service-public, via /api/sie-directory/lookup déjà disponible.
"""
from __future__ import annotations
import json, urllib.parse, urllib.request
from .storage import rows

TA_CITIES = [
    'Amiens','Bastia','Besançon','Bordeaux','Caen','Cergy','Châlons-en-Champagne',
    'Clermont-Ferrand','Dijon','Grenoble','Lille','Limoges','Lyon','Marseille','Melun',
    'Montpellier','Montreuil','Nancy','Nantes','Nice','Nîmes','Orléans','Paris','Pau',
    'Poitiers','Rennes','Rouen','Strasbourg','Toulon','Toulouse','Versailles',
    'Guadeloupe','Guyane','Martinique','La Réunion','Mayotte','Nouvelle-Calédonie',
    'Polynésie française','Saint-Barthélemy','Saint-Martin','Saint-Pierre-et-Miquelon',
    'Wallis-et-Futuna'
]
CAA_CITIES = ['Bordeaux','Douai','Lyon','Marseille','Nancy','Nantes','Paris','Toulouse','Versailles']

def jurisdictions():
    existing=[v['manual_tribunal'] for v in rows("SELECT DISTINCT manual_tribunal FROM case_families WHERE manual_tribunal<>''")]
    values=[{'value':f'TA {c}','kind':'TA','basis':'Conseil d’État'} for c in TA_CITIES]
    values += [{'value':f'CAA {c}','kind':'CAA','basis':'Conseil d’État'} for c in CAA_CITIES]
    known={x['value'].casefold() for x in values}
    for v in existing:
        if v.casefold() not in known:values.append({'value':v,'kind':'personnalisé','basis':'Saisie utilisateur'})
    return {'items':values,'source':'Conseil d’État – carte des juridictions administratives',
            'reference_url':'https://www.conseil-etat.fr/site/qui-sommes-nous/les-tribunaux-et-cours/la-carte-des-juridictions-administratives',
            'note':'Choisir une juridiction ne prouve pas sa compétence pour le dossier : valider avec la pièce source.'}

def city_suggestions(query):
    q=' '.join(str(query or '').split())[:90]
    # Dataset of known local cities. This list is usable when internet is unavailable.
    local=set()
    for r in rows("SELECT DISTINCT manual_city AS city FROM case_families WHERE manual_city<>'' UNION SELECT DISTINCT service_city AS city FROM source_records WHERE service_city<>''"):
        if r.get('city'):local.add(r['city'].strip())
    local=sorted(x for x in local if not q or q.casefold() in x.casefold())[:40]
    if len(q)<2:return {'items':[{'name':x,'source':'base locale'} for x in local], 'online':False,'coverage':'local'}
    try:
        params=urllib.parse.urlencode({'nom':q,'fields':'nom,code,codeDepartement,codeRegion','boost':'population','limit':30})
        req=urllib.request.Request('https://geo.api.gouv.fr/communes?'+params,headers={'User-Agent':'IPBoxCaseIntelligence/1.0'})
        with urllib.request.urlopen(req,timeout=4) as resp:data=json.load(resp)
        found=[{'name':x['nom'],'code':x.get('code',''),'source':'API Géo – communes'} for x in data if x.get('nom')]
        names={x['name'].casefold() for x in found}
        found.extend({'name':x,'source':'base locale'} for x in local if x.casefold() not in names)
        return {'items':found,'online':True,'coverage':'recherche nationale'}
    except Exception:
        return {'items':[{'name':x,'source':'base locale'} for x in local], 'online':False,'coverage':'local / saisie libre'}
