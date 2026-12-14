"""Opt-in DigiBot session controlled by IPBox (no passwords, no iframe, no LLM local).

Uses the user's normal Leyton authentication in a managed Microsoft Edge window.
The DigiBot web UI is external and its markup is not controlled by IPBox:
automation only reports success when an actual response can be read.
"""
from __future__ import annotations
import json,queue,re,threading,time
from pathlib import Path
from .storage import ROOT

class DigiBotSession:
    def __init__(self):
        self.jobs=queue.Queue();self.thread=None;self.status={'state':'not_started','detail':'Ouvrir la fenêtre DigiBot sécurisée pour se connecter.','connected':False,'automatic':False,'document_id':None};self.lock=threading.Lock()
    def _set(self,**changes):
        with self.lock:self.status.update(changes)
    def snapshot(self):
        with self.lock:return dict(self.status)
    def enqueue(self,kind,**data):
        if not self.thread or not self.thread.is_alive():
            if kind!='open':return {'error':'session_not_started','detail':'Connectez-vous d’abord à DigiBot dans la fenêtre sécurisée.'}
            self.thread=threading.Thread(target=self._loop,daemon=True,name='digibot-browser');self.thread.start()
        self.jobs.put((kind,data));return {'queued':True,'action':kind,**self.snapshot()}
    def _loop(self):
        context=None;page=None
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self._set(state='dependency_missing',detail='Playwright absent. Installer le module Python playwright (sans Ollama).');return
        try:
            with sync_playwright() as p:
                while True:
                    kind,data=self.jobs.get()
                    try:
                        if kind=='open':
                            if not context:
                                self._set(state='opening',detail='Ouverture de Microsoft Edge et de DigiBot…')
                                profile=ROOT/'data'/'digibot_browser_profile';profile.mkdir(parents=True,exist_ok=True)
                                try:context=p.chromium.launch_persistent_context(str(profile),channel='msedge',headless=False,accept_downloads=False,viewport={'width':1220,'height':850})
                                except Exception:
                                    context=p.chromium.launch_persistent_context(str(profile),channel='chrome',headless=False,accept_downloads=False,viewport={'width':1220,'height':850})
                                page=context.pages[0] if context.pages else context.new_page()
                                page.goto('https://digibot.leyton.com/',wait_until='domcontentloaded',timeout=45000)
                            else:page.bring_to_front()
                            self._set(state='authentication',connected=False,detail='Fenêtre ouverte. Connectez-vous sur DigiBot dans Edge ; authentification non vérifiable depuis IPBox.',automatic=False)
                        elif kind=='send':
                            if not page or page.is_closed():raise RuntimeError('La fenêtre DigiBot est fermée.')
                            self._set(state='sending',document_id=data.get('document_id'),result=None,detail='Transmission de la pièce et des instructions…',automatic=False)
                            # Only user-initiated upload, never silently sends documents.
                            prompt=str(data['prompt']);file_path=Path(data['file_path']).resolve()
                            if not file_path.exists() or file_path.suffix.lower()!='.pdf':raise RuntimeError('Document PDF local inaccessible.')
                            page.bring_to_front()
                            editors=[page.get_by_role('textbox'),page.locator('textarea'),page.locator('[contenteditable="true"]')]
                            filled=False
                            for locator in editors:
                                try:
                                    if locator.count():
                                        el=locator.last;el.fill(prompt,timeout=2500);filled=True;break
                                except Exception:continue
                            if not filled:raise RuntimeError('Zone de saisie DigiBot introuvable. Connectez-vous et ouvrez la conversation dans la fenêtre DigiBot.')
                            uploaded=False
                            for locator in [page.locator('input[type="file"]'),page.locator('input[accept*="pdf"]')]:
                                try:
                                    if locator.count():locator.first.set_input_files(str(file_path),timeout=5000);uploaded=True;break
                                except Exception:continue
                            if not uploaded:
                                # Some DigiBot versions mount the file selector only when clicked.
                                for label in ['Joindre','Attach','Ajouter un fichier','Upload','Ajouter une pièce']:
                                    try:
                                        btn=page.get_by_role('button',name=re.compile(label,re.I))
                                        if btn.count():
                                            with page.expect_file_chooser(timeout=3000) as chooser:btn.first.click(timeout=2000)
                                            chooser.value.set_files(str(file_path));uploaded=True;break
                                    except Exception:continue
                            if not uploaded:raise RuntimeError('DigiBot ne présente pas de sélection de fichier accessible. Aucun document n’a été envoyé automatiquement.')
                            sent=False
                            for label in ['Envoyer','Send','Lancer','Analyser','Submit']:
                                try:
                                    btn=page.get_by_role('button',name=re.compile(label,re.I))
                                    if btn.count():btn.last.click(timeout=3500);sent=True;break
                                except Exception:continue
                            if not sent:
                                try:editors[0].last.press('Enter',timeout=3000);sent=True
                                except Exception:pass
                            if not sent:raise RuntimeError('PDF sélectionné, mais le bouton d’envoi DigiBot n’a pas été identifié. Vérifiez l’envoi dans la fenêtre DigiBot.')
                            self._set(state='awaiting_result',detail='Demande envoyée. Attendez la réponse puis cliquez « Récupérer l’analyse » dans IPBox.',automatic=False)
                        elif kind=='collect':
                            if not page or page.is_closed():raise RuntimeError('Fenêtre DigiBot fermée.')
                            if self.snapshot().get('state') not in {'awaiting_result','collecting','result_ready'}:raise RuntimeError('Aucune analyse DigiBot transmise par IPBox pour ce document.')
                            if str(data.get('document_id'))!=str(self.snapshot().get('document_id')):raise RuntimeError('Le document demandé ne correspond pas à la dernière analyse lancée.')
                            self._set(state='collecting',detail='Recherche du résultat structuré dans la conversation…')
                            # Read visible response from actual browser; never invent a result.
                            texts=[]
                            for loc in [page.locator('pre'),page.locator('code'),page.locator('[class*="message"]'),page.locator('[data-testid*="message"]')]:
                                try:texts+=loc.all_text_contents()[-12:]
                                except Exception:pass
                            data_json=None
                            from .digibot_bridge import parse_answer
                            for t in reversed(texts):
                                try:
                                    parsed=parse_answer(t)
                                    if isinstance(parsed,dict) and isinstance(parsed.get('motifs'),list) and (str(parsed.get('decision') or '').strip(' .') or str(parsed.get('conclusion') or '').strip(' .')):data_json=parsed;break
                                except Exception:continue
                            if data_json is None:raise RuntimeError('Aucune réponse JSON structurée trouvée. Attendez la fin de DigiBot ou utilisez la réponse manuelle.')
                            self._set(state='result_ready',detail='Réponse réelle DigiBot récupérée, à contrôler dans IPBox.',result=data_json,automatic=True)
                    except Exception as exc:
                        self._set(state='action_failed',detail=str(exc)[:400],automatic=False)
        except Exception as exc:self._set(state='browser_failed',detail=str(exc)[:400],automatic=False)

SESSION=DigiBotSession()
