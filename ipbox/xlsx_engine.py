from __future__ import annotations
import io,re,zipfile,xml.etree.ElementTree as ET
from datetime import datetime,timedelta
from .scope_policy import classify_device, is_ipbox_record, record_scope

NS={'a':'http://schemas.openxmlformats.org/spreadsheetml/2006/main','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}

def explicitly_without_dic(comment):
    """A negative mention alone cannot establish a DIC."""
    import re
    text = str(comment or '')
    remaining, count = re.subn(r"\b(?:sans|pas de|absence de|aucune)\s+(?:une?\s+)?DIC\b", "", text, flags=re.I)
    return bool(count and not re.search(r"\bDIC\b", remaining, re.I))


def _xl_date(v):
    try:
        f=float(v)
        if 30000<f<70000:return (datetime(1899,12,30)+timedelta(days=f)).strftime('%Y-%m-%d')
    except Exception:pass
    s=str(v or '').strip()
    # Keep already-readable dates untouched.
    return s

def _norm_company(s):
    s=(s or '').upper().strip();s=re.sub(r'\b(SAS|SARL|SA|SASU|SOCIETE|SOCIÉTÉ|GROUPE|GROUP)\b',' ',s);s=re.sub(r'[^A-Z0-9]+',' ',s);return re.sub(r'\s+',' ',s).strip()

def workbook_rows(data:bytes,max_cols=40,max_rows=20000):
    z=zipfile.ZipFile(io.BytesIO(data));shared=[]
    if 'xl/sharedStrings.xml' in z.namelist():
        root=ET.fromstring(z.read('xl/sharedStrings.xml'))
        for si in root.findall('a:si',NS):shared.append(''.join((t.text or '') for t in si.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t')))
    wb=ET.fromstring(z.read('xl/workbook.xml'));rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'));relmap={r.attrib['Id']:r.attrib['Target'] for r in rels}
    out={}
    for sh in wb.find('a:sheets',NS):
        name=sh.attrib['name'];rid=sh.attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id'];target=relmap[rid]
        f=target.lstrip('/') if target.startswith('/') else ('xl/'+target if not target.startswith('xl/') else target)
        root=ET.fromstring(z.read(f));rr=[]
        for ro in root.findall('.//a:sheetData/a:row',NS)[:max_rows]:
            vals={}
            for c in ro.findall('a:c',NS):
                ref=c.attrib.get('r','');m=re.match(r'([A-Z]+)',ref)
                if not m:continue
                col=0
                for ch in m.group(1):col=col*26+ord(ch)-64
                if col>max_cols:continue
                typ=c.attrib.get('t');v=c.find('a:v',NS);isel=c.find('a:is',NS);val=''
                if typ=='s' and v is not None:
                    idx=int(v.text);val=shared[idx] if idx<len(shared) else ''
                elif typ=='inlineStr' and isel is not None:val=''.join((x.text or '') for x in isel.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t'))
                elif v is not None:val=v.text or ''
                vals[col]=val
            rr.append([vals.get(i,'') for i in range(1,max_cols+1)])
        out[name]=rr
    return out

def _dict_rows(rr):
    if not rr:return []
    hdr=[str(x or '').strip() for x in rr[0]];out=[]
    for idx,row in enumerate(rr[1:],start=2):
        if not any(str(x or '').strip() for x in row):continue
        out.append((idx,{hdr[i]:row[i] for i in range(min(len(hdr),len(row))) if hdr[i]}))
    return out

def _base_record(source,sname,idx,company,**kw):
    r={'source':source,'source_sheet':sname,'source_row':idx,'company':company,'company_norm':_norm_company(company),'siren':'','fiscal_years':'','status':'','administration':'','tribunal':'','problematic':'','comments':'','lastdate':'','deadline':'','amount':'','amount_nature':'','source_quality':'tracker_operational','evidence_weight':.35,'procedure_type':'','stage_code':'','issue_outcome':'','claim_date':'','dic_date':'','refund_date':'','raw_extra':{}}
    r.update(kw)
    r['device']=record_scope(r)['raw_device']
    return r

def _stage_from_status(status):
    s=str(status or '').lower()
    if 'rembours' in s or 'accept' in s:return 'clos_accepte','favorable'
    if 'saisie ta' in s or '(ta)' in s or 'contentieux' in s:return 'ta_contentieux','contentieux'
    if 'contrôle fiscal' in s or 'controle fiscal' in s:
        if 'pr)' in s or 'rectif' in s:return 'proposition_rectification','en_cours'
        if 'rh)' in s or 'hiérarch' in s:return 'recours_hierarchique','en_cours'
        return 'controle_en_cours','en_cours'
    if 'dic' in s:return 'dic_en_cours','en_cours'
    if 'rejet' in s:return 'rejet','defavorable'
    if 'relance' in s:return 'instruction','en_cours'
    return 'suivi','non_qualifie'

def extract_source_records(data:bytes,filename='source.xlsx'):
    sheets=workbook_rows(data);records=[];recognized=[]
    tcd_map={}
    for sname,rr in sheets.items():
        for idx,r in _dict_rows(rr):
            if 'Opportunité consultant' in r and 'SIE' in r and 'Commentaire(s) de suivi' in r:
                key=str(r.get('Opportunité consultant') or '').strip()
                if key:tcd_map[key]={'sie':str(r.get('SIE') or '').strip(),'comment':str(r.get('Commentaire(s) de suivi') or '').strip(),'dic_date':_xl_date(r.get('Date DIC'))}
    for sname,rr in sheets.items():
        dr=_dict_rows(rr)
        if not dr:continue
        headers=set(dr[0][1])
        # Purpose-built financial/contentious follow-up. Keep before generic Leyton recognition.
        if {'Société','Montant remb. demandé','Statut avancement','SIE','Année'}.issubset(headers):
            recognized.append({'sheet':sname,'kind':'CONTENTIEUX_IPBOX'})
            for idx,r in dr:
                company=str(r.get('Société') or '').strip()
                if not company:continue
                status=str(r.get('Statut avancement') or '');stage,outcome=_stage_from_status(status)
                records.append(_base_record('CONTENTIEUX_IPBOX',sname,idx,company,siren=str(r.get('Société:SIREN') or '').replace('.000000','').strip(),fiscal_years=str(r.get('Année') or ''),status=status,administration=str(r.get('SIE') or ''),comments=str(r.get('Motif dossier non suivi') or ''),lastdate=_xl_date(r.get('Date remboursement') or r.get('Date DIC') or r.get('Date de dépôt')),amount=str(r.get('Montant remb. demandé') or ''),amount_nature="Gain d'IS / remboursement demandé",procedure_type='reclamation_contentieuse',stage_code=stage,issue_outcome=outcome,claim_date=_xl_date(r.get('Date de dépôt')),dic_date=_xl_date(r.get('Date DIC')),refund_date=_xl_date(r.get('Date remboursement')),source_quality='tracker_financial_curated',evidence_weight=.6,raw_extra={k:str(v or '') for k,v in r.items()}))
        elif {'Compte','Statut communiqué','Année','Enjeu','SIE','Dernières actions'}.issubset(headers):
            recognized.append({'sheet':sname,'kind':'CF_DIC_TA'})
            for idx,r in dr:
                company=str(r.get('Compte') or '').strip()
                if not company:continue
                status=str(r.get('Statut communiqué') or '');stage,outcome=_stage_from_status(status)
                proc='controle_fiscal' if 'CONTRÔLE' in status.upper() or 'REDRESSEMENT' in status.upper() else ('contentieux' if 'TA' in status.upper() or 'REJET' in status.upper() else '')
                records.append(_base_record('CF_DIC_TA',sname,idx,company,fiscal_years=str(r.get('Année') or ''),status=status,administration=str(r.get('SIE') or ''),problematic=str(r.get('Thème') or ''),comments=str(r.get('Dernières actions') or ''),lastdate=str(r.get('Dernières actions') or ''),amount=str(r.get('Enjeu') or ''),amount_nature="Gain d'IS / enjeu",procedure_type=proc,stage_code=stage,issue_outcome=outcome,source_quality='tracker_financial_curated',evidence_weight=.6,raw_extra={k:str(v or '') for k,v in r.items()}))
        elif {'NOM CLIENT','ANNEE IP BOX','TYPE DE CONTRÔLE','REJET','MOTIF REJET'}.issubset(headers):
            # Listing 2 is richer than Listing: ignore the poorer duplicate when both exist.
            if sname.strip().lower()=='listing' and any(x.strip().lower()=='listing 2' for x in sheets):continue
            recognized.append({'sheet':sname,'kind':'RECENSEMENT_CF_DIC'})
            for idx,r in dr:
                company=str(r.get('NOM CLIENT') or '').strip()
                if not company:continue
                cft=str(r.get('ETAPE CONTRÔLE FISCAL') or '');dicit=str(r.get("ETAPE DEMANDE D'INFORMATIONS") or '');typ=str(r.get('TYPE DE CONTRÔLE') or '')
                stage_txt=cft or dicit;stage,outcome=_stage_from_status(stage_txt+' '+str(r.get('REJET') or ''))
                if 'Clos - Accepté' in stage_txt:stage,outcome='clos_accepte','favorable'
                proc='controle_fiscal' if 'Contrôle fiscal' in typ else ('dic' if "Demande d'informations" in typ else '')
                admin=' '.join(x for x in [str(r.get('Entité') or '').strip(),str(r.get('Brigade') or '').strip()] if x)
                rec=_base_record('RECENSEMENT_CF_DIC',sname,idx,company,fiscal_years=str(r.get('ANNEE IP BOX') or ''),status=stage_txt or typ,administration=admin,problematic=str(r.get('MOTIF REJET') or ''),comments='\n'.join(x for x in [str(r.get('COMMENTAIRES') or ''),str(r.get('Synthèse de la demande') or ''),str(r.get('Commentaire') or '')] if x),amount='',amount_nature='',procedure_type=proc,stage_code=stage,issue_outcome=outcome,source_quality='tracker_curated',evidence_weight=.55,raw_extra={'inspecteur':str(r.get('Inspecteur') or ''),'entite':str(r.get('Entité') or ''),'brigade':str(r.get('Brigade') or ''),'lien':str(r.get('Lien vers les éléments') or ''),'consultant':str(r.get('Consultant') or '')})
                if rec.get('procedure_type') == 'dic' and explicitly_without_dic(rec.get('comments')):
                    rec['procedure_type'] = ''
                records.append(rec)
        elif {'NOM DOSSIER','SOCIETE','BU/THEME'}.issubset(headers):
            recognized.append({'sheet':sname,'kind':'ONELAW_TRACKER'})
            for idx,r in dr:
                if not classify_device(r.get('BU/THEME'))['in_scope']:continue
                company=str(r.get('SOCIETE') or '').strip()
                if not company:continue
                status=str(r.get('STATUT DU DOSSIER') or '');stage,outcome=_stage_from_status(status)
                records.append(_base_record('ONELAW_TRACKER',sname,idx,company,fiscal_years=str(r.get('EXERCICES\nCONCERNES') or ''),status=status,administration=str(r.get('ADMINISTRATION CONCERNEE') or ''),tribunal=str(r.get('TA SAISI') or ''),problematic=str(r.get('PROBLEMATIQUE DOSSIER') or ''),comments=str(r.get('COMMENTAIRES \nDOSSIER') or ''),lastdate=str(r.get('LASTDATE') or ''),deadline=_xl_date(r.get('DEADLINE')),procedure_type='contentieux' if 'CTX' in status else ('dic' if 'DIC' in status else ''),stage_code=stage,issue_outcome=outcome,source_quality='tracker_curated',evidence_weight=.55,raw_extra={k:str(v or '') for k,v in r.items()}))
        elif {'Opportunité consultant','Dispositif','Société'}.issubset(headers):
            recognized.append({'sheet':sname,'kind':'LEYTON_TRACKER'})
            for idx,r in dr:
                if not classify_device(r.get('Dispositif'))['in_scope']:continue
                company=str(r.get('Société') or '').strip();opp=str(r.get('Opportunité consultant') or '').strip();extra=tcd_map.get(opp,{})
                if not company:continue
                status=str(r.get('Statut avancement') or '');stage,outcome=_stage_from_status(status)
                records.append(_base_record('LEYTON_TRACKER',sname,idx,company,siren=str(r.get('Société:SIREN') or '').replace('.000000','').strip(),fiscal_years=str(r.get('Année CIR') or ''),status=status,administration=extra.get('sie',''),comments=extra.get('comment',''),lastdate=extra.get('dic_date',''),amount=str(r.get('Montant remb. demandé') or r.get('Montant IP BOX') or ''),amount_nature="Gain d'IS / remboursement demandé" if str(r.get('Montant remb. demandé') or '').strip() else 'Montant IP BOX (assiette)',consultant=str(r.get('Consultant') or ''),suivi_par=str(r.get('Suivi par') or ''),opportunity=opp,procedure_type='contentieux' if 'Saisie TA' in status else ('controle_fiscal' if 'Contrôle fiscal' in status else ('dic' if 'DIC' in status else 'reclamation_contentieuse')),stage_code=stage,issue_outcome=outcome,claim_date=_xl_date(r.get('Date de dépôt')),dic_date=extra.get('dic_date',''),refund_date=_xl_date(r.get('Date remboursement')),source_quality='tracker_operational',evidence_weight=.35,raw_extra={k:str(v or '') for k,v in r.items()}))
        elif {'Compte','SIREN','Exercice','Date de dépôt'}.issubset(headers):
            recognized.append({'sheet':sname,'kind':'RPC_TRACKER'})
            for idx,r in dr:
                company=str(r.get('Compte') or '').strip()
                if not company:continue
                records.append(_base_record('RPC_TRACKER',sname,idx,company,siren=str(r.get('SIREN') or '').strip(),fiscal_years=str(r.get('Exercice') or ''),status='RPC déposée',comments=str(r.get('NOTE IMPORTANTE') or ''),lastdate=_xl_date(r.get('Date de dépôt')),amount=str(r.get('Montant de dégrèvement demandé') or ''),amount_nature='Gain IS / dégrèvement demandé',procedure_type='reclamation_contentieuse',stage_code='rpc_deposee',issue_outcome='en_cours',claim_date=_xl_date(r.get('Date de dépôt')),source_quality='tracker_operational',evidence_weight=.35,raw_extra={k:str(v or '') for k,v in r.items()}))
    return {'filename':filename,'recognized':recognized,'records':[r for r in records if is_ipbox_record(r)],'sheets':[{'name':k,'rows':len(v)} for k,v in sheets.items()]}
