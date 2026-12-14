"""Indexage OCR non destructif des scans existants.

Run: python outils/INDEXER_PDF_SCAN.py --all
Requires PyMuPDF, Tesseract with French, optionally installed on Windows.
All page text remains explicitly 'ocr_review': NOT human validation.
"""
from __future__ import annotations
import argparse, concurrent.futures, os, subprocess, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ipbox.storage import db, rows
from ipbox.ocr_runtime import find_tesseract, preferred_tesseract_lang

def one_page(args):
    target, page_no, cmd, lang = args
    import fitz
    with fitz.open(target) as pdf:
        pg=pdf.load_page(page_no)
        native=pg.get_text('text').strip()
        if len(native) >= 100: return (page_no+1,native,'native')
        data=pg.get_pixmap(matrix=fitz.Matrix(1.08,1.08),alpha=False).tobytes('png')
    proc=subprocess.run([cmd,'stdin','stdout','-l',lang,'--psm','6'],input=data,capture_output=True,timeout=12)
    txt=proc.stdout.decode('utf-8','replace').strip()
    return (page_no+1,txt,'ocr_review' if len(txt)>=80 else 'ocr_insufficient')

def run(max_workers=3, doc_ids=None):
    import fitz
    cmd=find_tesseract()
    if not cmd:
        return {'ok':False,'detail':'Tesseract non installé. Documents conservés sans qualification automatique.'}
    lang='fra' if 'fra' in preferred_tesseract_lang(cmd) else (preferred_tesseract_lang(cmd) or 'eng')
    selected=[]
    for d in rows("SELECT id,stored_path,filename,extraction_mode,analysis_status FROM documents WHERE extraction_mode IN ('scan_non_indexe','ocr_review','ocr_insufficient') ORDER BY id"):
        if doc_ids and d['id'] not in doc_ids:continue
        path=(ROOT / str(d['stored_path'])).resolve()
        if not path.is_file():continue
        try:
            with fitz.open(path) as pdf: n=len(pdf)
        except Exception:continue
        selected.append((d,path,n))
    total_pages=sum(n for _,_,n in selected)
    done=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1,min(3,max_workers))) as pool:
        for d,path,n in selected:
            futures=[pool.submit(one_page,(path,i,cmd,lang)) for i in range(n)]
            result=[]
            for future in concurrent.futures.as_completed(futures):
                try:result.append(future.result())
                except Exception as e:result.append((0,'','ocr_insufficient'))
            good=sum(1 for page,txt,mode in result if mode in ('native','ocr_review'))
            with db() as con:
                for page,txt,mode in result:
                    if page>0:
                        con.execute("INSERT INTO document_pages(document_id,page_no,text,extraction_mode) VALUES(?,?,?,?) ON CONFLICT(document_id,page_no) DO UPDATE SET text=excluded.text, extraction_mode=excluded.extraction_mode",(d['id'],page,txt,mode))
                con.execute("UPDATE documents SET extraction_mode=?,analysis_status=?,page_count=?,native_text_chars=? WHERE id=?",('ocr_review' if good else 'ocr_insufficient','review' if good else 'needs_ocr',n,sum(len(t) for _,t,_ in result),d['id']))
            print(f"{d['id']}: {good}/{n} pages lisibles — {d['filename'][:45]}",flush=True)
            done.append({'id':d['id'],'pages':n,'indexed_pages':good})
    return {'ok':True,'files':len(done),'pages':total_pages,'documents':done}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--all',action='store_true');p.add_argument('--workers',type=int,default=3)
    a=p.parse_args();print(run(max_workers=a.workers))
