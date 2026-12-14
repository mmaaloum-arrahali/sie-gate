from __future__ import annotations
import re, unicodedata

REGIONS=[
    'Bretagne','Normandie','Hauts-de-France','Île-de-France','Grand Est',
    'Pays de la Loire','Centre-Val de Loire','Bourgogne-Franche-Comté',
    'Nouvelle-Aquitaine','Auvergne-Rhône-Alpes','Provence-Alpes-Côte d’Azur',
    'Occitanie','Corse','Guadeloupe','Martinique','Guyane','La Réunion','Mayotte'
]

# The application intentionally separates the *physical location* of a tax service from
# the territory to which a case can safely be attributed for learning. A multi-regional
# DIRCOFI headquarters is never, by itself, a regional-learning anchor.
OFFICIAL_SERVICES={
    'DIRCOFI CENTRE OUEST':{
        'canonical':'DIRCOFI Centre-Ouest','address':'17 boulevard Solférino, 35000 Rennes','city':'Rennes','postcode':'35000','department':'Ille-et-Vilaine','location_region':'Bretagne',
        'scope':'multi-regional','territorial_regions':['Bretagne','Pays de la Loire','Centre-Val de Loire'],'source':'Légifrance / annuaire administratif','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DSCF CENTRE OUEST':{
        'canonical':'DIRCOFI Centre-Ouest','address':'17 boulevard Solférino, 35000 Rennes','city':'Rennes','postcode':'35000','department':'Ille-et-Vilaine','location_region':'Bretagne',
        'scope':'multi-regional','territorial_regions':['Bretagne','Pays de la Loire','Centre-Val de Loire'],'source':'Légifrance / annuaire administratif','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DIRCOFI CENTRE EST':{
        'canonical':'DIRCOFI Centre-Est','address':'53 boulevard Vivier-Merle, 69003 Lyon','city':'Lyon','postcode':'69003','department':'Rhône','location_region':'Auvergne-Rhône-Alpes',
        'scope':'multi-regional','territorial_regions':['Auvergne-Rhône-Alpes','Bourgogne-Franche-Comté'],'source':'Légifrance / annuaire administratif','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DIRCOFI NORD':{
        'canonical':'DIRCOFI Nord','address':'Lille (siège)','city':'Lille','postcode':'59000','department':'Nord','location_region':'Hauts-de-France',
        'scope':'multi-regional','territorial_regions':['Hauts-de-France','Normandie'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DIRCOFI SUD EST OUTRE MER':{
        'canonical':'DIRCOFI Sud-Est Outre-mer','address':'Marseille (siège)','city':'Marseille','postcode':'13000','department':'Bouches-du-Rhône','location_region':'Provence-Alpes-Côte d’Azur',
        'scope':'multi-regional','territorial_regions':['Provence-Alpes-Côte d’Azur','Corse','Guadeloupe','Martinique','Guyane','La Réunion','Mayotte'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DIRCOFI SUD EST':{
        'canonical':'DIRCOFI Sud-Est Outre-mer','address':'Marseille (siège)','city':'Marseille','postcode':'13000','department':'Bouches-du-Rhône','location_region':'Provence-Alpes-Côte d’Azur',
        'scope':'multi-regional','territorial_regions':['Provence-Alpes-Côte d’Azur','Corse','Guadeloupe','Martinique','Guyane','La Réunion','Mayotte'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DIRCOFI EST':{
        'canonical':'DIRCOFI Est','address':'Nancy (siège)','city':'Nancy','postcode':'54000','department':'Meurthe-et-Moselle','location_region':'Grand Est',
        'scope':'regional','learning_region':'Grand Est','territorial_regions':['Grand Est'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DSCF EST':{
        'canonical':'DIRCOFI Est','address':'Nancy (siège)','city':'Nancy','postcode':'54000','department':'Meurthe-et-Moselle','location_region':'Grand Est',
        'scope':'regional','learning_region':'Grand Est','territorial_regions':['Grand Est'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DIRCOFI ILE DE FRANCE':{
        'canonical':'DIRCOFI Île-de-France','address':'Saint-Denis (siège)','city':'Saint-Denis','postcode':'93210','department':'Seine-Saint-Denis','location_region':'Île-de-France',
        'scope':'regional','learning_region':'Île-de-France','territorial_regions':['Île-de-France'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    'DCF ILE DE FRANCE':{
        'canonical':'DIRCOFI Île-de-France','address':'Saint-Denis (siège)','city':'Saint-Denis','postcode':'93210','department':'Seine-Saint-Denis','location_region':'Île-de-France',
        'scope':'regional','learning_region':'Île-de-France','territorial_regions':['Île-de-France'],'source':'Légifrance','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
    # Historical/current labels observed in the user's trackers are retained as aliases.
    'DIRCOFI NOUVELLE AQUITAINE':{
        'canonical':'Direction spécialisée de contrôle fiscal - secteur Nouvelle-Aquitaine','address':'Bordeaux (siège / ancrage documentaire)','city':'Bordeaux','postcode':'33000','department':'Gironde','location_region':'Nouvelle-Aquitaine',
        'scope':'regional','learning_region':'Nouvelle-Aquitaine','territorial_regions':['Nouvelle-Aquitaine'],'source':'corpus + libellés tracker','source_url':''},
    'DSCF NOUVELLE AQUITAINE':{
        'canonical':'Direction spécialisée de contrôle fiscal - secteur Nouvelle-Aquitaine','address':'Bordeaux (siège / ancrage documentaire)','city':'Bordeaux','postcode':'33000','department':'Gironde','location_region':'Nouvelle-Aquitaine',
        'scope':'regional','learning_region':'Nouvelle-Aquitaine','territorial_regions':['Nouvelle-Aquitaine'],'source':'corpus + libellés tracker','source_url':''},
    'DIRCOFI OCCITANIE':{
        'canonical':'Direction spécialisée de contrôle fiscal - secteur Occitanie','address':'Toulouse (siège / ancrage tracker)','city':'Toulouse','postcode':'31000','department':'Haute-Garonne','location_region':'Occitanie',
        'scope':'regional','learning_region':'Occitanie','territorial_regions':['Occitanie'],'source':'corpus + libellés tracker','source_url':''},
    'DICOFI OCCITANIE':{
        'canonical':'Direction spécialisée de contrôle fiscal - secteur Occitanie','address':'Toulouse (siège / ancrage tracker)','city':'Toulouse','postcode':'31000','department':'Haute-Garonne','location_region':'Occitanie',
        'scope':'regional','learning_region':'Occitanie','territorial_regions':['Occitanie'],'source':'corpus + libellés tracker','source_url':''},
    'DSCF OCCITANIE':{
        'canonical':'Direction spécialisée de contrôle fiscal - secteur Occitanie','address':'Toulouse (siège / ancrage tracker)','city':'Toulouse','postcode':'31000','department':'Haute-Garonne','location_region':'Occitanie',
        'scope':'regional','learning_region':'Occitanie','territorial_regions':['Occitanie'],'source':'corpus + libellés tracker','source_url':''},
    'DIRCOFI SUD PYRENEES':{
        'canonical':'DIRCOFI Sud-Pyrénées / secteur Occitanie','address':'Toulouse (siège)','city':'Toulouse','postcode':'31000','department':'Haute-Garonne','location_region':'Occitanie',
        'scope':'regional','learning_region':'Occitanie','territorial_regions':['Occitanie'],'source':'Légifrance + tracker','source_url':'https://www.legifrance.gouv.fr/loda/id/JORFTEXT000025577742'},
}

# Exact/local SIE labels found in the integrated Excel trackers. The objective is not to
# invent a street address: when the workbook only gives a locality, we preserve the label,
# enrich city/department/region, and leave the street address blank. That is enough for
# reliable regional attribution and remains auditable.
LOCALITIES={
    # Île-de-France
    'CLICHY':('Clichy','92110','Hauts-de-Seine','Île-de-France'),
    'MASSY':('Massy','91300','Essonne','Île-de-France'),
    'NANTERRE RUEIL':('Nanterre / Rueil-Malmaison','','Hauts-de-Seine','Île-de-France'),
    'NEUILLY':('Neuilly-sur-Seine','92200','Hauts-de-Seine','Île-de-France'),
    'SCEAUX':('Sceaux','92330','Hauts-de-Seine','Île-de-France'),
    'SAINT DENIS':('Saint-Denis','93200','Seine-Saint-Denis','Île-de-France'),
    'VERSAILLES':('Versailles','78000','Yvelines','Île-de-France'),
    'VAL D OISE EST':('Val-d’Oise Est','','Val-d’Oise','Île-de-France'),
    'ST QUENTIN EN YVELINES':('Saint-Quentin-en-Yvelines','','Yvelines','Île-de-France'),
    'SAINT QUENTIN EN YVELINES':('Saint-Quentin-en-Yvelines','','Yvelines','Île-de-France'),
    'PARIS 1E':('Paris 1er','75001','Paris','Île-de-France'),'PARIS 2E':('Paris 2e','75002','Paris','Île-de-France'),
    'PARIS 3E':('Paris 3e','75003','Paris','Île-de-France'),'PARIS 8E':('Paris 8e','75008','Paris','Île-de-France'),
    'PARIS 9E':('Paris 9e','75009','Paris','Île-de-France'),'PARIS 14E':('Paris 14e','75014','Paris','Île-de-France'),
    'PARIS 17E':('Paris 17e','75017','Paris','Île-de-France'),'YVELINES':('Yvelines','','Yvelines','Île-de-France'),
    'HAUTS DE SEINE':('Hauts-de-Seine','','Hauts-de-Seine','Île-de-France'),'SEINE ST DENIS':('Seine-Saint-Denis','','Seine-Saint-Denis','Île-de-France'),
    # Hauts-de-France
    'BEAUVAIS':('Beauvais','60000','Oise','Hauts-de-France'),'CLERMONT DE L OISE':('Clermont','60600','Oise','Hauts-de-France'),
    'GRAND LILLE':('Lille Métropole','','Nord','Hauts-de-France'),'LILLE':('Lille','59000','Nord','Hauts-de-France'),
    'LILLE SECLIN':('Lille / Seclin','','Nord','Hauts-de-France'),'SOMME':('Somme','','Somme','Hauts-de-France'),
    # Grand Est
    'MEURTHE ET MOSELLE':('Meurthe-et-Moselle','','Meurthe-et-Moselle','Grand Est'),'NANCY':('Nancy','54000','Meurthe-et-Moselle','Grand Est'),
    'STRASBOURG':('Strasbourg','67000','Bas-Rhin','Grand Est'),'MOLSHEIM':('Molsheim','67120','Bas-Rhin','Grand Est'),
    # Bretagne
    'RENNES':('Rennes','35000','Ille-et-Vilaine','Bretagne'),'SAINT MALO':('Saint-Malo','35400','Ille-et-Vilaine','Bretagne'),
    'VANNES':('Vannes','56000','Morbihan','Bretagne'),'LORIENT':('Lorient','56100','Morbihan','Bretagne'),'ILLE ET VILAINE':('Ille-et-Vilaine','','Ille-et-Vilaine','Bretagne'),
    # Normandie
    'CAEN':('Caen','14000','Calvados','Normandie'),'ROUEN':('Rouen','76000','Seine-Maritime','Normandie'),
    # Pays de la Loire
    'NANTES':('Nantes','44000','Loire-Atlantique','Pays de la Loire'),'LE MANS':('Le Mans','72000','Sarthe','Pays de la Loire'),
    'SARTHE':('Sarthe','','Sarthe','Pays de la Loire'),'LOIRE ATLANTIQUE':('Loire-Atlantique','','Loire-Atlantique','Pays de la Loire'),
    # Centre-Val de Loire
    'TOURS':('Tours','37000','Indre-et-Loire','Centre-Val de Loire'),'BOURGES':('Bourges','18000','Cher','Centre-Val de Loire'),
    # Bourgogne-Franche-Comté
    'CHALON SUR SAONE':('Chalon-sur-Saône','71100','Saône-et-Loire','Bourgogne-Franche-Comté'),'DIJON':('Dijon','21000','Côte-d’Or','Bourgogne-Franche-Comté'),
    # Nouvelle-Aquitaine
    'ANGOULEME':('Angoulême','16000','Charente','Nouvelle-Aquitaine'),'BORDEAUX':('Bordeaux','33000','Gironde','Nouvelle-Aquitaine'),
    'DAX':('Dax','40100','Landes','Nouvelle-Aquitaine'),'LA ROCHELLE':('La Rochelle','17000','Charente-Maritime','Nouvelle-Aquitaine'),
    'MERIGNAC CASTELNAU':('Mérignac / Castelnau-de-Médoc','','Gironde','Nouvelle-Aquitaine'),'MONT DE MARSAN':('Mont-de-Marsan','40000','Landes','Nouvelle-Aquitaine'),
    'PESSAC':('Pessac','33600','Gironde','Nouvelle-Aquitaine'),'SOYAUX':('Soyaux','16800','Charente','Nouvelle-Aquitaine'),
    'DORDOGNE':('Dordogne','','Dordogne','Nouvelle-Aquitaine'),'GIRONDE':('Gironde','','Gironde','Nouvelle-Aquitaine'),
    # Auvergne-Rhône-Alpes
    'ANNECY':('Annecy','74000','Haute-Savoie','Auvergne-Rhône-Alpes'),'CHAMBERY':('Chambéry','73000','Savoie','Auvergne-Rhône-Alpes'),
    'CLERMONT FERRAND':('Clermont-Ferrand','63000','Puy-de-Dôme','Auvergne-Rhône-Alpes'),'GRENOBLE':('Grenoble','38000','Isère','Auvergne-Rhône-Alpes'),
    'LYON':('Lyon','69000','Rhône','Auvergne-Rhône-Alpes'),'SAINT ETIENNE':('Saint-Étienne','42000','Loire','Auvergne-Rhône-Alpes'),
    'THONON LES BAINS':('Thonon-les-Bains','74200','Haute-Savoie','Auvergne-Rhône-Alpes'),'VALENCE':('Valence','26000','Drôme','Auvergne-Rhône-Alpes'),
    'DROME':('Drôme','','Drôme','Auvergne-Rhône-Alpes'),'SAVOIE':('Savoie','','Savoie','Auvergne-Rhône-Alpes'),
    # Occitanie
    'ALBI':('Albi','81000','Tarn','Occitanie'),'COEUR D HERAULT':('Cœur d’Hérault','','Hérault','Occitanie'),
    'HERAULT':('Hérault','','Hérault','Occitanie'),'MILLENAIRE':('Montpellier - Millénaire','34000','Hérault','Occitanie'),
    'MOSSON':('Montpellier - Mosson','34000','Hérault','Occitanie'),'MURET':('Muret','31600','Haute-Garonne','Occitanie'),
    'PERPIGNAN':('Perpignan','66000','Pyrénées-Orientales','Occitanie'),'HAUTES PYRENEES':('Hautes-Pyrénées','','Hautes-Pyrénées','Occitanie'),
    'GERS':('Gers','','Gers','Occitanie'),'TARN ENVOYEE GARONNE':('Tarn-et-Garonne','','Tarn-et-Garonne','Occitanie'),'TARN ET GARONNE':('Tarn-et-Garonne','','Tarn-et-Garonne','Occitanie'),
    'TOULOUSE':('Toulouse','31000','Haute-Garonne','Occitanie'),'HAUTE GARONNE':('Haute-Garonne','','Haute-Garonne','Occitanie'),
    # Provence-Alpes-Côte d’Azur
    'CAGNES SUR MER':('Cagnes-sur-Mer','06800','Alpes-Maritimes','Provence-Alpes-Côte d’Azur'),
    'ISTRES':('Istres','13800','Bouches-du-Rhône','Provence-Alpes-Côte d’Azur'),'LA CIOTAT':('La Ciotat','13600','Bouches-du-Rhône','Provence-Alpes-Côte d’Azur'),
    'MARSEILLE':('Marseille','13000','Bouches-du-Rhône','Provence-Alpes-Côte d’Azur'),'NICE':('Nice','06000','Alpes-Maritimes','Provence-Alpes-Côte d’Azur'),
    'TOULON':('Toulon','83000','Var','Provence-Alpes-Côte d’Azur'),'BOUCHES DU RHONE':('Bouches-du-Rhône','','Bouches-du-Rhône','Provence-Alpes-Côte d’Azur'),
}

TRIBUNALS={
    'TA PARIS':'Île-de-France','TA VERSAILLES':'Île-de-France','TA CERGY':'Île-de-France','TA MONTREUIL':'Île-de-France',
    'TA LILLE':'Hauts-de-France','TA AMIENS':'Hauts-de-France','TA NANCY':'Grand Est','TA STRASBOURG':'Grand Est',
    'TA NANTES':'Pays de la Loire','TA RENNES':'Bretagne','TA CAEN':'Normandie','TA ROUEN':'Normandie',
    'TA BORDEAUX':'Nouvelle-Aquitaine','TA POITIERS':'Nouvelle-Aquitaine','TA LIMOGES':'Nouvelle-Aquitaine',
    'TA GRENOBLE':'Auvergne-Rhône-Alpes','TA LYON':'Auvergne-Rhône-Alpes','TA CLERMONT FERRAND':'Auvergne-Rhône-Alpes',
    'TA DIJON':'Bourgogne-Franche-Comté','TA BESANCON':'Bourgogne-Franche-Comté','TA ORLEANS':'Centre-Val de Loire',
    'TA MONTPELLIER':'Occitanie','TA TOULOUSE':'Occitanie','TA NIMES':'Occitanie',
    'TA MARSEILLE':'Provence-Alpes-Côte d’Azur','TA NICE':'Provence-Alpes-Côte d’Azur','TA TOULON':'Provence-Alpes-Côte d’Azur'
}


REGIONAL_DIRECTION_HINTS={
    'DRFIP BRETAGNE':'Bretagne','DDFIP ILLE ET VILAINE':'Bretagne','DDFIP FINISTERE':'Bretagne','DDFIP MORBIHAN':'Bretagne','DDFIP COTES D ARMOR':'Bretagne',
    'DRFIP PAYS DE LA LOIRE':'Pays de la Loire','DDFIP LOIRE ATLANTIQUE':'Pays de la Loire','DDFIP MAINE ET LOIRE':'Pays de la Loire','DDFIP VENDEE':'Pays de la Loire','DDFIP SARTHE':'Pays de la Loire','DDFIP MAYENNE':'Pays de la Loire',
    'DRFIP NOUVELLE AQUITAINE':'Nouvelle-Aquitaine','DDFIP GIRONDE':'Nouvelle-Aquitaine','DDFIP CHARENTE':'Nouvelle-Aquitaine','DDFIP CHARENTE MARITIME':'Nouvelle-Aquitaine','DDFIP DORDOGNE':'Nouvelle-Aquitaine','DDFIP LANDES':'Nouvelle-Aquitaine','DDFIP PYRENEES ATLANTIQUES':'Nouvelle-Aquitaine',
    'DRFIP OCCITANIE':'Occitanie','DDFIP HAUTE GARONNE':'Occitanie','DDFIP HERAULT':'Occitanie','DDFIP GARD':'Occitanie','DDFIP TARN':'Occitanie',
    'DRFIP AUVERGNE RHONE ALPES':'Auvergne-Rhône-Alpes','DDFIP DROME':'Auvergne-Rhône-Alpes','DDFIP RHONE':'Auvergne-Rhône-Alpes','DDFIP ISERE':'Auvergne-Rhône-Alpes','DDFIP SAVOIE':'Auvergne-Rhône-Alpes','DDFIP HAUTE SAVOIE':'Auvergne-Rhône-Alpes','DDFIP PUY DE DOME':'Auvergne-Rhône-Alpes',
    'DRFIP PROVENCE ALPES COTE D AZUR':'Provence-Alpes-Côte d’Azur','DDFIP BOUCHES DU RHONE':'Provence-Alpes-Côte d’Azur','DDFIP ALPES MARITIMES':'Provence-Alpes-Côte d’Azur','DDFIP VAR':'Provence-Alpes-Côte d’Azur',
    'DRFIP HAUTS DE FRANCE':'Hauts-de-France','DDFIP NORD':'Hauts-de-France','DDFIP PAS DE CALAIS':'Hauts-de-France','DDFIP OISE':'Hauts-de-France','DDFIP SOMME':'Hauts-de-France',
    'DRFIP GRAND EST':'Grand Est','DDFIP MEURTHE ET MOSELLE':'Grand Est','DDFIP BAS RHIN':'Grand Est','DDFIP HAUT RHIN':'Grand Est','DDFIP MOSELLE':'Grand Est',
    'DRFIP NORMANDIE':'Normandie','DDFIP SEINE MARITIME':'Normandie','DDFIP CALVADOS':'Normandie','DDFIP EURE':'Normandie',
    'DRFIP BOURGOGNE FRANCHE COMTE':'Bourgogne-Franche-Comté','DDFIP COTE D OR':'Bourgogne-Franche-Comté','DDFIP DOUBS':'Bourgogne-Franche-Comté',
    'DRFIP CENTRE VAL DE LOIRE':'Centre-Val de Loire','DDFIP LOIRET':'Centre-Val de Loire','DDFIP INDRE ET LOIRE':'Centre-Val de Loire',
    'DRFIP ILE DE FRANCE':'Île-de-France','DDFIP PARIS':'Île-de-France','DDFIP HAUTS DE SEINE':'Île-de-France','DDFIP SEINE SAINT DENIS':'Île-de-France','DDFIP YVELINES':'Île-de-France','DDFIP ESSONNE':'Île-de-France','DDFIP VAL D OISE':'Île-de-France'
}

# Services with a national remit: their physical office must not become a regional learning signal.
NATIONAL_SERVICES=('DVNI','DIRECTION DES VERIFICATIONS NATIONALES ET INTERNATIONALES')

# Exact document-derived addresses from the supplied corpus. These are the highest-priority
# geography sources because they come from the PDF actually used as evidence.
CASE_GEO={
    'SIAGILUS_2024_REJET':{'region':'Grand Est','city':'Nancy','postcode':'54036','address':'50 rue des Ponts, 54036 Nancy Cedex','basis':'PDF décision de rejet p.1','confidence':1.0},
    'TELECOM_DESIGN_2025_REJET':{'region':'Nouvelle-Aquitaine','city':'Bordeaux','postcode':'33060','address':'24 rue François de Sourdis, BP 908, 33060 Bordeaux Cedex','basis':'PDF rejet p.1','confidence':1.0},
    'CAFEYN_2025_REJET':{'region':'Île-de-France','city':'Paris','postcode':'75009','address':'5 rue de Londres, 75315 Paris Cedex 09','basis':'PDF rejet p.1','confidence':1.0},
    'CAFEYN_2024_RPC':{'region':'Île-de-France','city':'Paris','postcode':'75009','address':'SIE Paris 9e, Centre des finances publiques, Paris','basis':'Réclamation contribuable p.1','confidence':0.95},
    'SOLID_2024_SAISINE_TA':{'region':'Hauts-de-France','city':'Lille','postcode':'59033','address':'82 avenue Kennedy, BP 70689, 59033 Lille Cedex','basis':"PDF saisine d'office TA p.1",'confidence':1.0},
    'SIRAP_2025':{'region':'Auvergne-Rhône-Alpes','city':'Valence','postcode':'26000','address':'DDFIP de la Drôme / SIE Nord Drôme','basis':'Analyse justifiée du corpus : Drôme / Valence','confidence':1.0},
    'SOFILU_2025':{'region':'Pays de la Loire','city':'Nantes','postcode':'44000','address':'SIE Nantes Est','basis':'Analyse justifiée du corpus','confidence':1.0},
    'ANG_2025':{'region':'Pays de la Loire','city':'Nantes','postcode':'44000','address':'SIE Nantes Sud','basis':'Analyse justifiée du corpus','confidence':1.0},
    'ONAYA_2024':{'region':'Nouvelle-Aquitaine','city':'Bordeaux','postcode':'33000','address':'DIRCOFI - brigade de vérification, Bordeaux','basis':'Analyse justifiée du corpus','confidence':1.0},
    'DIXDATA_2026':{'region':'Provence-Alpes-Côte d’Azur','city':'Marseille','postcode':'13000','address':'DIRCOFI Sud-Est Outre-mer, Marseille','basis':'Analyse justifiée du corpus','confidence':1.0},
    'COMPUTER_2026':{'region':'Provence-Alpes-Côte d’Azur','city':'Marseille','postcode':'13000','address':'DIRCOFI Sud-Est Outre-mer, Marseille','basis':'Analyse justifiée du corpus','confidence':1.0},
}

def norm(s:str)->str:
    s=str(s or '').replace('’',"'")
    s=unicodedata.normalize('NFKD',s)
    s=''.join(ch for ch in s if not unicodedata.combining(ch)).upper()
    s=s.replace("'",' ')
    s=re.sub(r'[^A-Z0-9]+',' ',s)
    return re.sub(r'\s+',' ',s).strip()

def _official(text:str):
    for alias in sorted(OFFICIAL_SERVICES,key=len,reverse=True):
        if alias in text:return dict(OFFICIAL_SERVICES[alias])
    return None

def _locality(text:str):
    # Longest anchors first so MARSEILLE ST BARNABE resolves through MARSEILLE while
    # CLERMONT DE L OISE is not confused with CLERMONT FERRAND.
    for alias in sorted(LOCALITIES,key=len,reverse=True):
        if alias in text:
            city,postcode,department,region=LOCALITIES[alias]
            return {'alias':alias,'city':city,'postcode':postcode,'department':department,'region':region}
    return None

def _tribunal_region(text:str):
    for alias,region in sorted(TRIBUNALS.items(),key=lambda x:len(x[0]),reverse=True):
        if alias in text:return region
    return ''

def resolve_admin_geo(administration='',tribunal='',service='',sie='',region_hint='',case_id=''):
    """Conservative, auditable geography resolver.

    Evidence priority:
    1. exact supplied document mapping;
    2. local SIE/city/department found in Excel/document labels;
    3. tribunal locality;
    4. single-region specialized direction;
    5. explicit manual/legacy region hint only when no multi-regional conflict exists.

    Multi-regional and national services remain excluded from regional learning unless a local
    anchor exists. Street addresses are never invented: an exact address is shown only when
    it comes from a supplied PDF or a documented official service entry.
    """
    if case_id and case_id in CASE_GEO:
        x=dict(CASE_GEO[case_id]);reg=x['region']
        return {'learning_region':reg,'region':reg,'location_region':reg,'city':x.get('city',''),'department':'','address':x.get('address',''),'postcode':x.get('postcode',''),
                'basis':x.get('basis','document'),'confidence':x.get('confidence',1.0),'scope':'local','territorial_regions':[reg],'source':'document/corpus validé','source_url':'','canonical_service':service or administration or sie,'geo_status':'documented'}

    raw=' | '.join(str(x or '') for x in [sie,administration,service]); t=norm(raw); tt=norm(tribunal); hint=norm(region_hint)
    if any(x in t for x in NATIONAL_SERVICES):
        return {'learning_region':'','region':'','location_region':'Île-de-France','city':'','department':'','address':'','postcode':'','basis':'national_service','confidence':1.0,'scope':'national','territorial_regions':REGIONS[:13], 'source':'service national','source_url':'','canonical_service':administration or service or sie,'geo_status':'national'}

    off=_official(t)
    treg=_tribunal_region(tt)
    # Strip the generic direction name before looking for a local anchor; this prevents
    # the headquarters city of a multi-regional direction from leaking into learning.
    local_text=t
    if off:
        for alias in sorted(OFFICIAL_SERVICES,key=len,reverse=True):
            if alias in local_text:local_text=local_text.replace(alias,' ')
    loc=_locality(local_text)
    if not loc and not (off and off.get('scope')=='multi-regional'):
        loc=_locality(t)

    admin_region=loc['region'] if loc else ''
    admin_basis='locality_from_excel_or_document_label' if loc else ''
    if not admin_region:
        for alias,reg in sorted(REGIONAL_DIRECTION_HINTS.items(),key=lambda x:len(x[0]),reverse=True):
            if alias in t:
                admin_region=reg;admin_basis='single_region_direction_label';break
    if not admin_region and off and off.get('learning_region'):
        admin_region=off['learning_region'];admin_basis='single_region_specialized_direction'

    # Conflicting tracker anchors are a quality issue, not something to arbitrate silently.
    # Example: a DDFIP in Occitanie paired with a TA in another region. Such rows are excluded
    # until a PDF or consultant correction resolves the conflict.
    if admin_region and treg and admin_region!=treg:
        return {'learning_region':'','region':'','location_region':off.get('location_region','') if off else admin_region,
                'city':loc['city'] if loc else (off.get('city','') if off else ''),'department':loc['department'] if loc else (off.get('department','') if off else ''),
                'address':off.get('address','') if off and off.get('scope')!='multi-regional' else '','postcode':loc['postcode'] if loc else (off.get('postcode','') if off else ''),
                'basis':'conflicting_admin_and_tribunal','confidence':0.0,'scope':off.get('scope','unknown') if off else 'unknown',
                'territorial_regions':sorted({admin_region,treg}),'source':f'conflit tracker : administration={admin_region} / tribunal={treg}','source_url':off.get('source_url','') if off else '',
                'canonical_service':off.get('canonical',administration or service or sie) if off else (administration or service or sie),'geo_status':'conflict'}

    if admin_region:
        address='';city='';postcode='';department=''
        if loc:
            city,postcode,department=loc['city'],loc['postcode'],loc['department']
        elif off:
            city,postcode,department=off.get('city',''),off.get('postcode',''),off.get('department','')
        if off and off.get('scope')!='multi-regional':address=off.get('address','') or ''
        return {'learning_region':admin_region,'region':admin_region,'location_region':off.get('location_region',admin_region) if off else admin_region,'city':city,'department':department,'address':address,'postcode':postcode,
                'basis':admin_basis,'confidence':.97 if loc else .93,'scope':off.get('scope','regional') if off else 'local','territorial_regions':off.get('territorial_regions',[admin_region]) if off else [admin_region],
                'source':'libellé SIE/service/administration du corpus Excel' if loc else 'libellé DDFIP/DRFIP ou direction spécialisée du suivi Excel','source_url':off.get('source_url','') if off else '',
                'canonical_service':off.get('canonical',administration or service or sie) if off else (administration or service or sie),'geo_status':'resolved'}

    if treg:
        # A tribunal may localize a multi-regional service only when it belongs to its stated
        # territorial remit; otherwise the row remains a conflict.
        if off and off.get('scope')=='multi-regional' and treg not in off.get('territorial_regions',[]):
            return {'learning_region':'','region':'','location_region':off.get('location_region',''),'city':off.get('city',''),'department':off.get('department',''),'address':off.get('address',''),'postcode':off.get('postcode',''),
                    'basis':'conflicting_multiregional_service_and_tribunal','confidence':0.0,'scope':'multi-regional','territorial_regions':off.get('territorial_regions',[]),
                    'source':'conflit entre ressort de la direction et tribunal du suivi','source_url':off.get('source_url',''),'canonical_service':off.get('canonical',administration or service or sie),'geo_status':'conflict'}
        return {'learning_region':treg,'region':treg,'location_region':off.get('location_region','') if off else treg,'city':off.get('city','') if off else '','department':off.get('department','') if off else '',
                'address':off.get('address','') if off else '','postcode':off.get('postcode','') if off else '','basis':'tribunal_from_excel','confidence':.85,'scope':off.get('scope','local') if off else 'local',
                'territorial_regions':off.get('territorial_regions',[treg]) if off else [treg],'source':'libellé TA du suivi Excel','source_url':off.get('source_url','') if off else '',
                'canonical_service':off.get('canonical',administration or service or sie) if off else (administration or service or sie),'geo_status':'resolved'}

    # Explicit region hint remains a last resort only if it itself contains a known locality/region.
    hloc=_locality(hint)
    if hloc and not (off and off.get('scope')=='multi-regional'):
        reg=hloc['region']
        return {'learning_region':reg,'region':reg,'location_region':reg,'city':hloc['city'],'department':hloc['department'],'address':'','postcode':hloc['postcode'],
                'basis':'explicit_region_hint','confidence':.75,'scope':'local','territorial_regions':[reg],'source':'métadonnée du corpus','source_url':'','canonical_service':administration or service or sie,'geo_status':'resolved'}

    if off:
        return {'learning_region':'','region':'','location_region':off.get('location_region',''),'city':off.get('city',''),'department':off.get('department',''),'address':off.get('address',''),'postcode':off.get('postcode',''),
                'basis':'multi_regional_service_without_local_anchor','confidence':1.0,'scope':off.get('scope','multi-regional'),'territorial_regions':off.get('territorial_regions',[]),'source':off.get('source','official'),
                'source_url':off.get('source_url',''),'canonical_service':off.get('canonical',administration or service or sie),'geo_status':'multi_regional'}

    return {'learning_region':'','region':'','location_region':'','city':'','department':'','address':'','postcode':'','basis':'unresolved','confidence':0.0,'scope':'unknown','territorial_regions':[],
            'source':'none','source_url':'','canonical_service':administration or service or sie,'geo_status':'unresolved'}
