"""Reading coverage and source passages, independent from fiscal validation."""
from __future__ import annotations
import re
from datetime import date


def summarize_pages(pages):
    result=[]
    for page in pages:
        text=str(page.get('text') or '').strip()
        mode=page.get('mode') or page.get('extraction_mode') or 'unknown'
        confidence=page.get('ocr_confidence')
        if confidence is not None:
            try:confidence=max(0,min(1,float(confidence)))
            except (ValueError,TypeError):confidence=None
        ocr='ocr' in mode
        weak=not text or ocr and (len(text)<40 or confidence is None or confidence<.72)
        result.append({'page':int(page.get('page') or 0),'mode':mode,'engine':page.get('ocr_engine') or ('native' if mode=='native' else ''),
                       'characters':len(text),'confidence':confidence,'needs_review':bool(weak)})
    return {'page_count':len(result),'pages_with_text':sum(p['characters']>0 for p in result),
            'review_pages':[p['page'] for p in result if p['needs_review']],'pages':result}


def field_sources(pages,values):
    sources={}
    for key,value in values.items():
        value=str(value or '').strip()
        if not value:continue
        if key=='doc_date':
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):continue
            try:date.fromisoformat(value)
            except ValueError:continue
            year,month,day=value.split('-')
            months=['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre']
            pattern=rf'(?<!\d)0?{int(day)}(?:[./-]0?{int(month)}[./-]|\s+{months[int(month)-1]}\s+){year}(?!\d)'
        elif key=='fiscal_years':
            years=re.findall(r'\b20\d{2}\b',value)
            if not years:continue
            pattern=r'\b(?:exercice\w*|IS|année\w* fiscale\w*)[^\n]{0,90}?(?:'+'|'.join(map(re.escape,years))+r')(?!\d)'
        else:pattern=r'\s+'.join(re.escape(part) for part in value.split())
        for page in pages:
            text=str(page.get('text') or '')
            for match in re.finditer(pattern,text,re.I):
                start=max(text.rfind('\n',0,match.start())+1,match.start()-80)
                end=text.find('\n',match.end())
                end=min(len(text) if end<0 else end,match.end()+120)
                source={'page':int(page.get('page') or 0),'passage':text[start:end].strip(),
                        'mode':page.get('mode') or 'unknown','read_confidence':page.get('ocr_confidence')}
                sources.setdefault(key,[]).append(source)
                if len(sources[key])>=6:break
            if len(sources.get(key,[]))>=6:break
    return sources
