"""Export XLSX multi-onglets (uniquement bibliothèque standard).

Aucune dépendance openpyxl côté Windows ; données lisibles dans Excel.
Lignes détaillées, niveaux de preuve et anomalies conservés séparément.
"""
from __future__ import annotations
from io import BytesIO
from zipfile import ZipFile, ZIP_DEFLATED
from xml.sax.saxutils import escape
from .sie_gate_core import overview, learning_matrix,steps_for


def _esc(s):
    return escape(str(s or ''), {'"':'&quot;','\'':'&apos;'})


def build_xlsx(**scope):
    include_sources=scope.pop('include_sources',True)
    base=overview(**scope,limit=3000)
    cells=learning_matrix(region=scope.get('region',''))['cells']
    if not include_sources:
        from .provenance import public_payload
        base=public_payload(base);cells=public_payload(cells)
    lines=base['records']
    main=[['Entreprise','Référence dossier','Exercice','Dispositif','Région','SIE','Décision','Sous-parcours','Voies identifiées',
           'Historique TA','Motif retenu','Preuve du motif','Source du motif','Sources de suivi','Anomalies','Arbitrage humain']]
    conflicts=[['Entreprise','Référence dossier','Exercice','Dispositif','Décision','Point à fiabiliser','Fichiers concernés','Valeurs des fichiers']]
    for a in lines:
        m=a.get('dominant_issue') or {}
        main.append([a['company'],a['family_id'],a['fiscal_year'],a['device'],a['region'],a['sie'],a['decision'],a['subtype'],
           ' / '.join(a['procedures']), 'Oui' if a['litigation_history'] else 'Non',m.get('text') or '',m.get('source_kind') or '',
           m.get('source') or '',a['source_count'],' | '.join(a['discrepancies']),'Oui' if a['manual'] else 'Non'])
        for reason in a['discrepancies']:
            conflicts.append([a['company'],a['family_id'],a['fiscal_year'],a['device'],a['decision'],reason,
             ' | '.join(x['file'] for x in a['source_rows']),' | '.join(x['file']+': '+str(x['state']) for x in a['source_rows'])])
    documented=[['Région','Axe','Entreprise','Référence dossier','Exercice','Dispositif','Motif principal confirmé','Source','Type de preuve']]
    tracking=[['Région','Axe','Entreprise','Référence dossier','Exercice','Dispositif','Motif dominant issu du suivi','Fichier source','Avertissement']]
    for c in cells:
        for m in c['documented']:
            documented.append([c['region'],c['axis'],m['company'],m['family_id'],m['year'],m['device'],m['motive'],m['source'],m['basis']])
        for m in c['tracking_only']:
            tracking.append([c['region'],c['axis'],m['company'],m['family_id'],m['year'],m['device'],m['motive'],m['source'],
             'Motif non validé par analyse documentaire'])
    rounds=[['Dossier','Exercice','Dispositif','Procédure','Round','Date','Libellé','Orientation','État','Question','Réponse','Document ID','Suivi ID','Note']]
    for x in steps_for():
        rounds.append([x.get(k) for k in ('family_id','fiscal_year','device','procedure_type','round_number','date','label','axis','state','question','response','document_id','source_record_id','note')])
    method=[['Rubrique','Règle appliquée'],['Unité statistique','Dossier × exercice × dispositif'],
      ['Parcours','La décision de chaque exercice est distincte de l’historique TA et des autres exercices'],
      ['Motifs documentés','Observations confirmées sur pièces validées'],
      ['Motifs suivi','PROBLEMATIQUE DOSSIER ; indice distinct de la pièce documentaire'],
      ['Multi-motifs','Un motif dominant par dossier, exercice et dispositif ; autres mentions consultables au dossier'],
      ['PR','Proposition de rectification à confirmer ; ne suffit pas à définir un redressement définitif'],
      ['DIC/CF','Les rounds restent des jalons de procédure et non des issues fiscales'],
      ['Contradictions','Affichées séparément ; l’utilisateur peut arbitrer avec pièce référencée'],
      ['Statistiques','Les totaux d’exercices ne représentent pas des entreprises distinctes']]
    sheets=[('Décisions annuelles',main),('Écarts à fiabiliser',conflicts),('Motifs documentés',documented),
            ('Suivi non documenté',tracking),('Rounds validés manuellement',rounds),('Méthodologie',method)]
    def col(n):
        s='';n+=1
        while n:s=chr(65+(n-1)%26)+s;n=(n-1)//26
        return s
    def sheet_xml(rows):
        size=max(1,len(rows[0]))
        widths=''.join(f'<col min="{j+1}" max="{j+1}" width="{min(68,max(13, 26 if j<5 else 35))}" customWidth="1"/>' for j in range(size))
        chunks=[]
        for i,rr in enumerate(rows,1):
            cells=[]
            for j,val in enumerate(rr):
                if val is None:continue
                ref=f'{col(j)}{i}';sty=1 if i==1 else (2 if i%2==0 else 3)
                if isinstance(val,(int,float)) and not isinstance(val,bool):
                    cells.append(f'<c r="{ref}" s="{sty}"><v>{val}</v></c>')
                else:
                    v=_esc(val).replace('\r','').replace('\n','&#10;')
                    cells.append(f'<c r="{ref}" t="inlineStr" s="{sty}"><is><t xml:space="preserve">{v}</t></is></c>')
            chunks.append(f'<row r="{i}" ht="{28 if i==1 else 23}" customHeight="1">'+''.join(cells)+'</row>')
        return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
         <worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
          <sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
          <sheetFormatPr defaultRowHeight="20"/><cols>{widths}</cols><sheetData>{''.join(chunks)}</sheetData>
          <autoFilter ref="A1:{col(size-1)}{len(rows)}"/></worksheet>'''
    styles='''<?xml version="1.0" encoding="utf-8" standalone="yes"?>
      <styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><fonts count="3">
        <font><sz val="10"/><color rgb="FF243B53"/><name val="Aptos"/></font>
        <font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Aptos"/></font>
        <font><sz val="10"/><color rgb="FF243B53"/><name val="Aptos"/></font>
      </fonts><fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FF17335F"/><bgColor indexed="64"/></patternFill></fill>
        <fill><patternFill patternType="solid"><fgColor rgb="FFF0F5FC"/><bgColor indexed="64"/></patternFill></fill>
      </fills><borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
        <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
        <cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
          <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
          <xf numFmtId="0" fontId="0" fillId="3" borderId="0" xfId="0" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
          <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
        </cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'''
    content='''<?xml version="1.0" encoding="utf-8" standalone="yes"?>
      <Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
        <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
        <Default Extension="xml" ContentType="application/xml"/>
        <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
        <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
        %s</Types>'''%''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1,len(sheets)+1))
    workbook='''<?xml version="1.0" encoding="utf-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>%s</sheets></workbook>'''%''.join(f'<sheet name="{_esc(name[:31])}" sheetId="{i}" r:id="rId{i}"/>' for i,(name,_) in enumerate(sheets,1))
    rels='<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'+''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1,len(sheets)+1))+f'<Relationship Id="rId{len(sheets)+1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>'
    root_rels='''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'''
    bio=BytesIO()
    with ZipFile(bio,'w',ZIP_DEFLATED) as z:
        for name,content_value in [('[Content_Types].xml',content),('_rels/.rels',root_rels),('xl/workbook.xml',workbook),('xl/_rels/workbook.xml.rels',rels),('xl/styles.xml',styles)]:z.writestr(name,content_value)
        for i,(_,rr) in enumerate(sheets,1):z.writestr(f'xl/worksheets/sheet{i}.xml',sheet_xml(rr))
    return bio.getvalue()
