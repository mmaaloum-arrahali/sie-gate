from __future__ import annotations
import csv,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ipbox.integrity_rules import run
payload=run(2000)
target=ROOT/'AUDIT_ALERTES_20261014.csv'
fields=['code','severity','family_id','company','fiscal_year','detail','source','suggestion']
with target.open('w',newline='',encoding='utf-8-sig') as f:
 writer=csv.DictWriter(f,fieldnames=fields,delimiter=';');writer.writeheader();writer.writerows(payload['items'])
print(f'{payload["total_items"]} signalements exportés : {target}')
