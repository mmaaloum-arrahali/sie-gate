"""Build offline map assets from IGN-derived contours and the public commune API."""
import json,re,sys,urllib.request,unicodedata
from collections import defaultdict
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
def city_key(value):
 return re.sub(r'[^a-z0-9]+',' ',norm(value)).strip()
def norm(s):return ''.join(c for c in unicodedata.normalize('NFKD',s.lower()) if not unicodedata.combining(c)).replace('’',"'").strip()
def fetch(url):return json.load(urllib.request.urlopen(url,timeout=25))
def project(p):return [round(25+(p[0]+5.5)*37.4,2),round(25+(51.5-p[1])*56,2)]
def main():
 data=fetch('https://raw.githubusercontent.com/gregoiredavid/france-geojson/master/regions-version-simplifiee.geojson')
 regions={};codes={}
 for f in data['features']:
  name=f['properties']['nom'].replace("Côte d'Azur",'Côte d’Azur');code=f['properties']['code'];codes[norm(name)]=code
  geometry=f['geometry'];polys=geometry['coordinates'] if geometry['type']=='MultiPolygon' else [geometry['coordinates']]
  rings=[[project(p) for p in poly[0]] for poly in polys];points=[p for ring in rings for p in ring]
  xs=[p[0] for p in points];ys=[p[1] for p in points];box=[min(xs),min(ys),max(xs)-min(xs),max(ys)-min(ys)]
  regions[name]={'p':' '.join('M'+' L'.join(f'{x} {y}' for x,y in ring)+' Z' for ring in rings),'x':round((min(xs)+max(xs))/2,2),'y':round((min(ys)+max(ys))/2,2),'l':name,'box':box}
 from ipbox.bi_engine import regional_bi
 cities={(f['city'],f['region']) for f in regional_bi()['families'] if f.get('city') and f.get('region')}
 reference=defaultdict(list)
 for c in fetch('https://geo.api.gouv.fr/communes?fields=nom,centre,codeRegion'):
  if c.get('centre'):reference[(city_key(c['nom']),c.get('codeRegion'))].append(c['centre']['coordinates'])
 asset=ROOT/'frontend/js/france_geography.js'
 points=json.loads(asset.read_text(encoding='utf-8').split('window.SIEFranceGeo=',1)[1].strip().rstrip(';'))['cities'] if asset.exists() else {}
 for city,region in sorted(cities):
  matches=reference[(city_key(city),codes.get(norm(region)))]
  district=re.fullmatch(r'Paris (\d{1,2})(?:er|e)',city)
  if district and region=='Île-de-France' and 1<=int(district[1])<=20:
   record=fetch('https://geo.api.gouv.fr/communes/751%02d?fields=nom,centre'%int(district[1]))
   matches=[record['centre']['coordinates']] if record.get('centre') else []
  if len(matches)==1:points[city.lower()]=project(matches[0])
 payload={'regions':regions,'cities':points}
 (ROOT/'frontend/js/france_geography.js').write_text('/* IGN Admin Express via france-geojson, Licence ouverte; city centres: geo.api.gouv.fr. Offline asset. */\nwindow.SIEFranceGeo='+json.dumps(payload,ensure_ascii=False,separators=(',',':'))+';\n',encoding='utf-8')
 print(json.dumps({'regions':len(regions),'located_cities':len(points),'queried_city_pairs':len(cities)}))
if __name__=='__main__':main()
