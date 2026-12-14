/* global chrome */
// ============================================================================
// Service worker de l'extension IP Boussole — Digibot (14 octobre 2026).
// ============================================================================
//
// Reçoit les demandes de la page IP Boussole par le content script (content.js), les exécute
// contre Digibot avec la session de CE navigateur et rend le résultat. Plus de relais ni
// de jeton : la page parle à l'extension, l'extension parle à Digibot.
//
//   status  → la session Digibot est-elle active ?        (jamais d'onglet ouvert)
//   login   → fenêtre SSO dédiée, surveillée, refermée dès que la session est active
//   chat / search / models / transcribe → les seuls appels utiles de Digibot (transcribe :
//   dictée, l'audio part en multipart vers Digibot, jamais chez un tiers)
//
// Ce que l'extension NE FAIT PAS : lire un cookie ou un jeton (aucune permission
// `cookies`), relayer un chemin ou un en-tête fournis par la page (liste blanche dans
// core.js), accepter une demande d'une autre page que IP Boussole en local, journaliser le
// contenu des requêtes ou des réponses. Le jeton de session de Digibot ne quitte jamais
// le navigateur : la page ne reçoit que { connected, user } ou le texte de la réponse.

import {
  DIGIBOT_BASE, LOGIN, runJob, runLogin, checkSession, loginUrlFor, failure, publicError,
} from './core.js';

const PREFIX = 'ipboussole-digibot';
const PAGE_ORIGINS = new Set(['http://localhost:8765', 'http://127.0.0.1:8765']);
const TAB_LOAD_TIMEOUT_MS = 30000;

const state = {
  connected: false, // dernière session Digibot vue
  user: null,
};

// ---------------------------------------------------------------------------
// Appels vers Digibot.
// ---------------------------------------------------------------------------

// Appel direct depuis le service worker : le navigateur joint lui-même les cookies de
// Digibot (credentials: 'include'). Redirection jamais suivie (`manual`).
// Fichier d'une route multipart : base64 → Blob → FormData (champ `file`). Le navigateur
// pose lui-même le Content-Type et la frontière. Jamais journalisé.
function formFrom(form) {
  const f = form && form.file;
  const bin = atob(f.base64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
  const fd = new FormData();
  if (f && form.language) fd.append('language', String(form.language)); // avant le fichier
  fd.append('file', new Blob([bytes], { type: f.mime }), f.filename);
  return fd;
}

async function direct(req) {
  try {
    const res = await fetch(DIGIBOT_BASE + req.path, {
      method: req.method,
      credentials: 'include',
      redirect: 'manual',
      cache: 'no-store',
      headers: req.body != null ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' },
      body: req.form ? formFrom(req.form) : (req.body ?? undefined),
      signal: AbortSignal.timeout(req.timeoutMs),
    });
    return {
      status: res.status,
      type: res.type,
      url: res.url,
      contentType: res.headers.get('content-type') || '',
      retryAfter: res.headers.get('retry-after'),
      text: res.type === 'opaqueredirect' ? '' : await res.text(),
    };
  } catch (e) {
    return { failed: true, timeout: !!e && (e.name === 'TimeoutError' || e.name === 'AbortError') };
  }
}

// Exécutée DANS l'onglet Digibot (monde de la page, même origine) : autonome, sans
// rien capturer. Chemin relatif : la requête ne peut viser que l'origine de l'onglet.
function pageFetch(path, method, bodyText, timeoutMs, form) {
  const ctl = new AbortController();
  const timer = setTimeout(() => ctl.abort(), timeoutMs);
  // Route à fichier : multipart rebâti ici (autonome, rien de capturé), sans Content-Type.
  let body = bodyText == null ? undefined : bodyText;
  if (form && form.file) {
    const bin = atob(form.file.base64);
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
    body = new FormData();
    if (form.language) body.append('language', String(form.language));
    body.append('file', new Blob([bytes], { type: form.file.mime }), form.file.filename);
  }
  return fetch(path, {
    method,
    credentials: 'include',
    redirect: 'manual',
    cache: 'no-store',
    headers: bodyText != null ? { 'Content-Type': 'application/json', Accept: 'application/json' } : { Accept: 'application/json' },
    body,
    signal: ctl.signal,
  }).then(async (r) => ({
    status: r.status,
    type: r.type,
    url: r.url,
    contentType: r.headers.get('content-type') || '',
    retryAfter: r.headers.get('retry-after'),
    text: r.type === 'opaqueredirect' ? '' : await r.text(),
  })).catch((e) => ({ failed: true, timeout: !!e && e.name === 'AbortError' }))
    .finally(() => clearTimeout(timer));
}

const onDigibot = (u) => { try { return new URL(u).origin === DIGIBOT_BASE; } catch { return false; } };

function waitTabComplete(tabId, timeoutMs) {
  return new Promise((resolve) => {
    let done = false;
    const finish = (v) => { if (done) return; done = true; clearTimeout(to); chrome.tabs.onUpdated.removeListener(onUpd); chrome.tabs.onRemoved.removeListener(onRem); resolve(v); };
    const onUpd = (id, info, tab) => { if (id === tabId && info.status === 'complete') finish(tab); };
    const onRem = (id) => { if (id === tabId) finish(null); };
    const to = setTimeout(() => finish(null), timeoutMs);
    chrome.tabs.onUpdated.addListener(onUpd);
    chrome.tabs.onRemoved.addListener(onRem);
    chrome.tabs.get(tabId).then((t) => { if (t && t.status === 'complete') finish(t); }).catch(() => finish(null));
  });
}

// Un seul onglet ouvert par l'extension, partagé par les travaux en cours ; refermé
// quand le dernier a fini. Un onglet Digibot déjà ouvert par le consultant (ou la
// fenêtre de connexion) est réutilisé et jamais refermé ici.
const ownTab = { id: null, users: 0, opening: null };

async function existingDigibotTab() {
  const tabs = await chrome.tabs.query({ url: `${DIGIBOT_BASE}/*` });
  return tabs.find((t) => t.status === 'complete' && onDigibot(t.url)) || null;
}

async function acquireTab(mode) {
  const existing = await existingDigibotTab();
  if (existing) return { id: existing.id, own: existing.id === ownTab.id };
  if (mode !== 'create') return null;
  if (!ownTab.opening) {
    ownTab.opening = (async () => {
      const tab = await chrome.tabs.create({ url: `${DIGIBOT_BASE}/`, active: false });
      const loaded = await waitTabComplete(tab.id, TAB_LOAD_TIMEOUT_MS);
      return loaded ? tab.id : (chrome.tabs.remove(tab.id).catch(() => {}), null);
    })().finally(() => { ownTab.opening = null; });
    ownTab.id = await ownTab.opening;
  } else {
    await ownTab.opening;
  }
  return ownTab.id ? { id: ownTab.id, own: true } : null;
}

async function tab(req, mode) {
  const t = await acquireTab(mode);
  // Onglet impossible à charger (Digibot lent, plusieurs demandes lourdes à la fois) : c'est un RATÉ
  // RÉSEAU, pas une absence de session — compté en « pas de session », il faisait tomber la pastille
  // en plein chiffrage alors que la session était bonne (utilisateur, 21 octobre 2026).
  if (!t) return mode === 'create' ? { failed: true, timeout: false } : null;
  if (t.own) ownTab.users += 1;
  try {
    const info = await chrome.tabs.get(t.id);
    // L'onglet a pu partir vers la page de connexion Microsoft : pas de session.
    if (!onDigibot(info.url)) return { status: 302, text: '' };
    const [res] = await chrome.scripting.executeScript({
      target: { tabId: t.id },
      world: 'MAIN',
      func: pageFetch,
      args: [req.path, req.method, req.body ?? null, req.timeoutMs, req.form ?? null],
    });
    return (res && res.result) || { failed: true, timeout: false };
  } catch {
    return { failed: true, timeout: false };
  } finally {
    if (t.own) {
      ownTab.users -= 1;
      if (ownTab.users <= 0 && ownTab.id === t.id) {
        ownTab.id = null; ownTab.users = 0;
        chrome.tabs.remove(t.id).catch(() => {});
      }
    }
  }
}

// ---------------------------------------------------------------------------
// Fenêtre de connexion SSO.
// ---------------------------------------------------------------------------

// Parcours SSO du fournisseur annoncé par la configuration PUBLIQUE de Digibot (lue sans
// cookie) ; repli sur la page de connexion si elle est illisible.
async function loginUrl() {
  try {
    const res = await fetch(`${DIGIBOT_BASE}/api/config`, { credentials: 'omit', cache: 'no-store', signal: AbortSignal.timeout(8000) });
    if (res.ok) return loginUrlFor(await res.json());
  } catch { /* hors ligne : page de connexion par défaut */ }
  return loginUrlFor(null);
}

async function openLoginWindow() {
  const url = await loginUrl();
  const w = await chrome.windows.create({ url, type: 'popup', width: LOGIN.width, height: LOGIN.height, focused: true });
  return w && w.id != null ? { id: w.id } : null;
}
const isLoginWindowClosed = async (h) => { try { await chrome.windows.get(h.id); return false; } catch { return true; } };
const closeLoginWindow = (h) => chrome.windows.remove(h.id).catch(() => {});

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const deps = () => ({
  direct, tab, sleep, now: () => Date.now(), wasConnected: state.connected,
  openLoginWindow, isLoginWindowClosed, closeLoginWindow,
});

// ---------------------------------------------------------------------------
// Travaux. Un service worker MV3 s'endort après ~30 s sans événement : tant qu'un
// travail est en cours (une réponse de Digibot peut prendre 100 s), un appel d'API
// d'extension toutes les 20 s le garde éveillé.
// ---------------------------------------------------------------------------
let active = 0;
let keepAlive = null;
const busy = async (fn) => {
  active += 1;
  if (!keepAlive) keepAlive = setInterval(() => { chrome.runtime.getPlatformInfo().catch(() => {}); }, 20000);
  try { return await fn(); } finally {
    active -= 1;
    if (!active) { clearInterval(keepAlive); keepAlive = null; }
  }
};

let loginFlight = null; // une seule fenêtre de connexion à la fois

function follow(type, out) {
  // La session suit le travail : réussi → connectée ; refusé faute de session → non.
  if (out.ok && (type === 'chat' || type === 'search' || type === 'transcribe')) state.connected = true;
  if (out.ok && (type === 'login' || type === 'status')) { state.connected = !!out.data.connected; state.user = out.data.user ?? null; }
  if (!out.ok && (out.error.code === 'not_connected' || out.error.code === 'expired') && type !== 'login') { state.connected = false; state.user = null; }
  return out;
}

// Journal des 20 dernières erreurs (21 octobre 2026) : pour savoir POURQUOI Digibot a « décroché »
// pendant un chiffrage. Code, statut, message public, durée — jamais le contenu d'une demande ou
// d'une réponse. Rangé dans chrome.storage.local (un service worker s'endort et oublie sa mémoire),
// affiché par la page d'options.
const JOURNAL_KEY = 'journal';
async function journal(op, error, ms, note) {
  try {
    const cur = (await chrome.storage.local.get(JOURNAL_KEY))[JOURNAL_KEY] || [];
    const e = publicError(error);
    const entry = { at: new Date().toISOString(), op, code: e.code, status: e.status ?? null, message: e.message, ms: Math.round(ms), note: note || '' };
    await chrome.storage.local.set({ [JOURNAL_KEY]: [entry, ...cur].slice(0, 20) });
  } catch { /* le journal ne doit jamais faire échouer un travail */ }
}

const SESSION_LOST = new Set(['not_connected', 'expired']);
const WORK = new Set(['chat', 'search', 'transcribe']);

async function handle(op, payload) {
  try {
    if (op === 'login') {
      if (!loginFlight) loginFlight = busy(() => runLogin(deps())).finally(() => { loginFlight = null; });
      return follow('login', await loginFlight);
    }
    const t0 = Date.now();
    let out = await busy(() => runJob({ type: op, payload }, deps()));
    if (!out.ok && WORK.has(op) && SESSION_LOST.has(out.error.code) && state.connected) {
      // « Pas de session » en plein travail alors qu'on était connecté : on REVÉRIFIE la session avant
      // de la déclarer perdue. Bonne → la demande est rejouée une fois, la pastille ne tombe pas.
      const s = await busy(() => checkSession(deps()));
      if (!s.error && s.connected) {
        await journal(op, out.error, Date.now() - t0, 'session revérifiée : active, demande rejouée');
        out = await busy(() => runJob({ type: op, payload }, deps()));
        if (!out.ok && SESSION_LOST.has(out.error.code)) {
          // Toujours refusée, session pourtant active : erreur de Digibot, pas une déconnexion.
          out = { ok: false, error: publicError(failure('http', 'Digibot a refusé la demande alors que ta session est active : réessaie dans un instant.')) };
        }
      } else {
        await journal(op, out.error, Date.now() - t0, s.error ? 'session non revérifiable' : 'session revérifiée : perdue');
      }
    }
    if (!out.ok) await journal(op, out.error, Date.now() - t0);
    return follow(op, out);
  } catch {
    return { ok: false, error: publicError(failure('http', 'Erreur interne de l’extension.')) };
  }
}

// ---------------------------------------------------------------------------
// Messages. Deux émetteurs possibles, rien d'autre :
//   - le content script d'une page IP Boussole en local (sender.tab + origine attendue) ;
//   - la page d'options de l'extension elle-même.
// ---------------------------------------------------------------------------
const OPS = new Set(['status', 'login', 'chat', 'search', 'models', 'transcribe']);

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  if (sender.id !== chrome.runtime.id || !msg || typeof msg.type !== 'string') return false;

  if (msg.type === PREFIX) {
    let origin;
    try { origin = new URL(sender.url || (sender.tab && sender.tab.url) || '').origin; } catch { origin = null; }
    if (!sender.tab || !PAGE_ORIGINS.has(origin) || !OPS.has(msg.op)) {
      sendResponse({ ok: false, error: failure('bad_request', 'Demande refusée.') });
      return false;
    }
    handle(msg.op, msg.payload).then(sendResponse);
    return true; // réponse asynchrone
  }

  // Page d'options (aucun onglet émetteur).
  if (sender.tab) return false;
  if (msg.type === 'etat') {
    sendResponse({ connected: state.connected, user: state.user });
    return false;
  }
  if (msg.type === 'journal') {
    chrome.storage.local.get(JOURNAL_KEY).then((r) => sendResponse(r[JOURNAL_KEY] || [])).catch(() => sendResponse([]));
    return true;
  }
  if (msg.type === 'journal-vider') {
    chrome.storage.local.remove(JOURNAL_KEY).then(() => sendResponse(true)).catch(() => sendResponse(false));
    return true;
  }
  if (msg.type === 'tester') {
    busy(async () => {
      const s = await checkSession(deps(), { tabMode: 'create' });
      if (!s.error) { state.connected = s.connected; state.user = s.user; }
      return { connected: s.connected, user: s.user, error: s.error ? s.error.message : null };
    }).then(sendResponse);
    return true;
  }
  if (msg.type === 'connexion') {
    handle('login').then((out) => sendResponse({ connected: !!(out.ok && out.data.connected), user: out.ok ? out.data.user : null, error: out.ok ? null : out.error.message }));
    return true;
  }
  return false;
});

chrome.action.onClicked.addListener(() => chrome.runtime.openOptionsPage());
