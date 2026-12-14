"""Calendar candidates from explicit deadline clauses on indexed document pages."""
import hashlib
import re
from datetime import date
from functools import lru_cache

MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
DATE = r"(?P<day>\d{1,2})(?:[/.-](?P<month>\d{1,2})[/.-]|\s+(?P<word>"+"|".join(MONTHS)+r")\s+)(?P<year>20\d{2})"
ABSOLUTE = re.compile(r"(?:au plus tard(?:\s+le)?|avant le|à retourner le|à transmettre le|réponse attendue le|jusqu.au|échéance(?: fixée)?(?: au| le)?|date limite(?: de réponse)?(?: fixée)?(?: au| le)?|délai expirant le)\s*[:：]?\s*"+DATE+r"\b",re.I)
RELATIVE = re.compile(r"(?:(?:dans (?:un |le )?|d.un |un )?délai de|sous|dans les|vous disposez de)\s+(?:\d{1,3}|un|une|deux|trois|huit|quinze|trente|soixante)\s+(?:jours?|semaines?|mois|heures?)\b",re.I)


@lru_cache(maxsize=1500)
def deadline_clauses(text):
    text=re.sub(r"\s+"," ",text or "").strip()
    hits=[]
    for rule in (ABSOLUTE,RELATIVE):
        for match in rule.finditer(text):
            due=""
            if rule is ABSOLUTE:
                month=int(match["month"]) if match["month"] else MONTHS.index(match["word"].lower())+1
                try:due=date(int(match["year"]),month,int(match["day"])).isoformat()
                except ValueError:continue
            start=max(text.rfind(". ",0,match.start())+2 if ". " in text[:match.start()] else 0,match.start()-140)
            end=text.find(". ",match.end(),match.end()+150)
            quote=text[start:end+1 if end>=0 else match.end()+120].strip()
            hits.append((due,match.group(),quote))
    return tuple(dict.fromkeys(hits))


def document_tasks(records):
    tasks={}
    for r in records:
        for due,mention,quote in deadline_clauses(r['text']):
            key='doc:'+str(r['document_id'])+':'+str(r['page_no'])+':'+hashlib.sha256(quote.encode()).hexdigest()[:16]+':'+hashlib.sha256(mention.encode()).hexdigest()[:8]
            tasks[key]=dict(key=key,task=mention,date=due,kind='Échéance documentaire à vérifier' if due else 'Délai relatif · point de départ à préciser',
                            document_id=r['document_id'],page=r['page_no'],quote=quote,family_id=r['family_id'])
    return tasks.values()
