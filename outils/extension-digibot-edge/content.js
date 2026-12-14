/* global chrome */
// ============================================================================
// CONTENT SCRIPT de l'extension IP Boussole — Digibot (14 octobre 2026).
// ============================================================================
//
// Injecté UNIQUEMENT sur http://localhost:8765/* et http://127.0.0.1:8765/* (manifest).
// Il fait passer les messages de la page (window.postMessage) au service worker de
// l'extension (chrome.runtime) et rapporte les réponses. Il ne contient AUCUNE logique
// Digibot : il n'a ni cookie, ni jeton, et ne sait relayer que six opérations.
//
// Messages (tous portent un `type` préfixé « ipboussole-digibot: ») :
//   page → ici   { type: 'ipboussole-digibot:ping' }
//                { type: 'ipboussole-digibot:request', id, op, payload }  op ∈ status | login | chat | search | models | transcribe
//   ici → page   { type: 'ipboussole-digibot:ready', version }            (au chargement, et en réponse à un ping)
//                { type: 'ipboussole-digibot:response', id, ok: true, data }
//                { type: 'ipboussole-digibot:response', id, ok: false, error: { code, message, status? } }
//
// Contrôles : `event.source === window`, `event.origin` = origine de la page, type attendu,
// identifiant de requête court, opération de la liste blanche. Tout le reste est ignoré
// en silence (une autre extension ou un script de la page ne gagne rien à nous parler).
//
// Classique et non module (un content script ne peut pas importer) : le fichier s'installe
// de lui-même quand il tourne dans une page avec `chrome.runtime` ; les tests appellent
// `install(fauxWindow, fauxChrome)` après l'avoir lu.
(function () {
  'use strict';
  var PREFIX = 'ipboussole-digibot';
  var VERSION = 1;
  var OPS = { status: true, login: true, chat: true, search: true, models: true, transcribe: true };

  function install(win, api) {
    var origin = win.location.origin;
    if (!['http://localhost:8765', 'http://127.0.0.1:8765'].includes(origin)) return;
    function post(msg) { win.postMessage(msg, origin); }
    function respond(id, res) {
      if (res && res.ok) post({ type: PREFIX + ':response', id: id, ok: true, data: res.data });
      else post({ type: PREFIX + ':response', id: id, ok: false, error: sanitizeError(res && res.error) });
    }
    function fail(id, code, message) { respond(id, { ok: false, error: { code: code, message: message } }); }

    win.addEventListener('message', function (event) {
      if (event.source !== win || event.origin !== origin) return;
      var d = event.data;
      if (!d || typeof d !== 'object' || typeof d.type !== 'string') return;
      if (d.type === PREFIX + ':ping') { post({ type: PREFIX + ':ready', version: VERSION }); return; }
      if (d.type !== PREFIX + ':request') return;
      var id = d.id;
      if (typeof id !== 'string' || !id || id.length > 64) return;
      if (typeof d.op !== 'string' || !Object.prototype.hasOwnProperty.call(OPS, d.op)) {
        fail(id, 'bad_request', 'Opération inconnue.');
        return;
      }
      try {
        api.runtime.sendMessage({ type: PREFIX, op: d.op, payload: d.payload }, function (res) {
          // lastError lu EXPRÈS : sinon le navigateur journalise une erreur « non vérifiée ».
          var err = api.runtime.lastError;
          if (err || !res || typeof res !== 'object') {
            fail(id, 'no_bridge', 'L’extension IP Boussole — Digibot ne répond pas : rechargez la page, ou rechargez l’extension.');
            return;
          }
          respond(id, res);
        });
      } catch {
        // Extension rechargée ou mise à jour : ce content script est orphelin.
        fail(id, 'no_bridge', 'L’extension IP Boussole — Digibot a été rechargée : rechargez cette page.');
      }
    });

    post({ type: PREFIX + ':ready', version: VERSION });
  }

  // Seuls code, message et statut sortent vers la page — jamais un champ imprévu.
  function sanitizeError(e) {
    var out = { code: 'http', message: 'Erreur Digibot.' };
    if (e && typeof e.code === 'string') out.code = e.code.slice(0, 40);
    if (e && typeof e.message === 'string') out.message = e.message.slice(0, 400);
    if (e && typeof e.status === 'number') out.status = e.status;
    return out;
  }

  if (typeof window !== 'undefined' && typeof chrome !== 'undefined' && chrome.runtime && chrome.runtime.id) {
    install(window, chrome);
  } else if (typeof globalThis !== 'undefined') {
    globalThis.__iphubDigibotContent = { install: install };
  }
})();
