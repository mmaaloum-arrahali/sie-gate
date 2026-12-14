from __future__ import annotations

"""Cross-cutting reliability tests for V8.3 intelligence.

This module intentionally contains no predictive model.  It verifies the rules that
prevent portfolio money, operational outcomes and legal motives from being mixed.
"""

from .finance import kpi_detail, _motif_axis
from .posture import posture_intelligence, _status_direction
from .motif_taxonomy import project_motif


def self_test():
    tests=[]
    secured=kpi_detail('secured'); refunded=kpi_detail('refunded')
    active=kpi_detail('active'); adverse=kpi_detail('adverse')

    tests.append({
        'name':'Accepté/remboursé sans motif artificiel',
        'ok':not secured.get('risk_analysis_applicable') and not refunded.get('risk_analysis_applicable') and not secured.get('by_motif') and not refunded.get('by_motif'),
        'detail':f"{secured.get('total',0):.0f} € sécurisés · {refunded.get('total',0):.0f} € remboursés"
    })
    tests.append({
        'name':'Exposition active sans risque forcé',
        'ok':not active.get('risk_analysis_applicable') and not active.get('by_motif') and not active.get('qualification',{}).get('unqualified_amount'),
        'detail':f"{active.get('total',0):.0f} € suivis ; le motif n’est requis qu’après objection adverse documentée"
    })
    qa=adverse.get('qualification',{}); classified=sum(float(x.get('amount') or 0) for x in adverse.get('by_axis',[]))
    tests.append({
        'name':'Redressements : statistique limitée à la part qualifiée',
        'ok':abs(classified-float(qa.get('qualified_amount') or 0))<.01 and classified<=float(adverse.get('total') or 0),
        'detail':f"{classified:.0f} € qualifiés / {adverse.get('total',0):.0f} € redressés · couverture {qa.get('coverage_pct',0)} %"
    })
    tests.append({
        'name':'Redressements sans motif envoyés en revue humaine',
        'ok':qa.get('applicable') is True and isinstance(qa.get('backlog'),list),
        'detail':f"{qa.get('unqualified_lines',0)} ligne(s) à qualifier · {qa.get('unqualified_amount',0):.0f} €"
    })
    tests.append({
        'name':'Prorogation acceptée reste neutre',
        'ok':_status_direction('Prorogation acceptée')==0,
        'detail':'un acte procédural favorable ne devient pas une acceptation IP BOX'
    })
    tests.append({
        'name':'Clôture acceptée reste favorable',
        'ok':_status_direction('Clos - Accepté')==1,
        'detail':'issue opérationnelle explicitement favorable'
    })
    tests.append({
        'name':'Taxonomie motif → axe déterministe',
        'ok':_motif_axis("Originalité / droit d'auteur")=='Technique / éligibilité'
             and _motif_axis('Calculs / cohérence chiffrée')=='Financier / valorisation'
             and _motif_axis('Justificatifs / traçabilité')=='À qualifier'
             and project_motif('Justificatifs / traçabilité','Formel / procédure')['axes']==['Procédural / documentaire'],
        'detail':'un libellé générique reste à qualifier ; un objet procédural explicite est classé'
    })
    p=posture_intelligence()
    dated=all(bool(x.get('date')) for x in p.get('region_shifts',[]))
    tests.append({
        'name':'Ruptures de posture datées et échantillonnées',
        'ok':p.get('points',0)>0 and dated,
        'detail':f"{p.get('points',0)} signaux · {len(p.get('shifts',[]))} rupture(s) SIE · {len(p.get('region_shifts',[]))} régionale(s)"
    })
    tests.append({
        'name':'Effet d’enjeu conserve son niveau de preuve',
        'ok':'amount_thresholds' in p and all('confidence' in x for x in p.get('amount_effects',[])+p.get('region_amount_effects',[])),
        'detail':f"seuils {p.get('amount_thresholds')} · {len(p.get('amount_effects',[]))} SIE / {len(p.get('region_amount_effects',[]))} région(s) avec signal"
    })
    return {'ok':all(t['ok'] for t in tests),'passed':sum(1 for t in tests if t['ok']),'total':len(tests),'tests':tests}
