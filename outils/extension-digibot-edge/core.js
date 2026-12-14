// ============================================================================
// DIGIBOT PAR L'EXTENSION — logique PURE, partagée par le service worker de
// l'extension et les tests (13 octobre 2026, refondue le 14 : plus de relais local).
// ============================================================================
//
// La version web d'IP Boussole ne peut pas appeler Digibot (Open WebUI en SSO, clés d'API
// désactivées, aucun en-tête CORS). L'extension, installée dans le navigateur, fait ces
// appels avec la session du navigateur (les cookies sont joints par le navigateur
// lui-même : l'extension ne les lit jamais) et rend le résultat à la page par un
// content script (content.js). Elle ouvre aussi elle-même la fenêtre de connexion SSO.
//
// On REPRODUIT les appels de l'exécutable (electron/digibot.cjs, digibotCore.cjs) :
// mêmes routes, mêmes corps, même lecture de la réponse, même nouvel essai unique sur
// une erreur passagère, même second essai sans réglages facultatifs quand le modèle
// les refuse. Seule différence : l'exécutable joint un jeton qu'il a lu ; ici, AUCUN
// jeton — la session passe par les cookies, et un échec de l'appel direct se rejoue
// depuis un onglet de Digibot (même origine).
//
// Rien ici ne touche au réseau ni à `chrome.*` : les accès sont injectés (`deps`).

export const DIGIBOT_BASE = 'https://digibot.leyton.com';

// LISTE BLANCHE des appels vers Digibot. L'extension ne relaie jamais un chemin, une
// méthode ni un en-tête venus de la page : seulement ces quatre-là (la configuration
// publique `/api/config`, lue sans cookie pour la connexion, est à part : LOGIN_CONFIG).
export const ROUTES = Object.freeze({
  chat: Object.freeze({ method: 'POST', path: '/api/chat/completions' }),
  search: Object.freeze({ method: 'POST', path: '/api/v1/retrieval/process/web/search' }),
  session: Object.freeze({ method: 'GET', path: '/api/v1/auths/' }),
  models: Object.freeze({ method: 'GET', path: '/api/models' }),
  // Dictée (16 octobre 2026) : multipart, champ `file`, réponse { text } — voir validateTranscribe.
  transcribe: Object.freeze({ method: 'POST', path: '/api/v1/audio/transcriptions', multipart: true }),
});

// Délais d'un essai (ms). Un travail vit 120 s au plus : chaque essai est en plus
// borné par ce qui reste au travail (`deadline`).
export const TIMEOUTS = Object.freeze({ chat: 100000, search: 45000, session: 15000, models: 30000, transcribe: 100000 });

// Connexion SSO : délai maximal (la page attend au plus ce temps), cadence de la
// surveillance de la session, taille de la fenêtre.
export const LOGIN = Object.freeze({ maxMs: 120000, pollMs: 1500, width: 520, height: 720 });

// Fournisseur SSO : même choix que l'exécutable (electron/digibotCore.cjs) — Microsoft
// d'abord s'il est proposé (SSO Leyton), sinon le premier venu. `config` = réponse
// publique `/api/config` d'Open WebUI.
export function pickOauthProvider(config) {
  const providers = config && config.oauth && config.oauth.providers;
  const keys = providers && typeof providers === 'object' ? Object.keys(providers) : [];
  if (!keys.length) return null;
  return keys.includes('microsoft') ? 'microsoft' : keys[0];
}

// Adresse de la fenêtre de connexion : le parcours SSO du fournisseur, sinon /auth
// (hors ligne, configuration illisible).
export function loginUrlFor(config, base = DIGIBOT_BASE) {
  const p = pickOauthProvider(config);
  return p ? `${base}/oauth/${encodeURIComponent(p)}/login` : `${base}/auth`;
}

export const LIMITS = Object.freeze({
  modelLength: 200,
  messages: 100,
  contentLength: 200000, // caractères par message
  totalContent: 900000, // caractères pour toute la conversation (corps < 1 Mo)
  maxTokens: 32000, // même plafond que l'exécutable
  queries: 10, // même plafond que l'exécutable
  queryLength: 500,
  audioBytes: 10 * 1024 * 1024, // ~ quelques minutes de webm/opus
  // IMAGES collées par le consultant (IP Boussole, lot C, 26 octobre 2026) : la page les a déjà réduites à ~1,5 Mo
  // (1 600 px, JPEG ~0,85) ; mêmes plafonds que l'exécutable, avec un peu de marge pour ne jamais refuser ce
  // qu'elle vient de produire. Leur poids ne compte PAS dans totalContent (qui borne le texte).
  imageBytes: 2 * 1024 * 1024,
  images: 4, // par demande
});

const ROLES = new Set(['system', 'user', 'assistant']);

// Erreur du contrat : { code, message, status? }. Les messages ne reprennent JAMAIS le
// contenu de la requête (libellés, invites) : seulement ce qui s'est passé.
export const failure = (code, message, extra = {}) => ({ code, message, ...extra });

// ---------------------------------------------------------------------------
// Validation et construction des corps (types et tailles vérifiés).
// ---------------------------------------------------------------------------

// Image jointe (data URL) : types png / jpeg / webp / gif, signature de l'en-tête conforme, poids plafonné.
// Les messages d'erreur ne reprennent JAMAIS le contenu de l'image.
const IMAGE_DATA_URL = /^data:(image\/(?:png|jpeg|webp|gif));base64,([A-Za-z0-9+/]+={0,2})$/;
function b64Head(b64) {
  const part = b64.slice(0, 24);
  const bin = atob(part.slice(0, part.length - (part.length % 4)));
  return Array.from(bin, (c) => c.charCodeAt(0));
}
function imageMagicOk(mime, h) {
  const str = (a, b) => String.fromCharCode(...h.slice(a, b));
  if (mime === 'image/png') return h[0] === 0x89 && h[1] === 0x50 && h[2] === 0x4e && h[3] === 0x47;
  if (mime === 'image/jpeg') return h[0] === 0xff && h[1] === 0xd8 && h[2] === 0xff;
  if (mime === 'image/gif') return str(0, 4) === 'GIF8';
  if (mime === 'image/webp') return h.length >= 12 && str(0, 4) === 'RIFF' && str(8, 12) === 'WEBP';
  return false;
}
export function validateImageDataUrl(url) {
  const bad = (m) => ({ ok: false, message: m });
  const m = typeof url === 'string' ? IMAGE_DATA_URL.exec(url) : null;
  if (!m) return bad('Image jointe illisible (PNG, JPEG, WebP ou GIF attendu).');
  const b64 = m[2];
  const pad = b64.endsWith('==') ? 2 : b64.endsWith('=') ? 1 : 0;
  const bytes = Math.floor((b64.length * 3) / 4) - pad;
  if (bytes > LIMITS.imageBytes) return bad(`Image jointe trop lourde (${LIMITS.imageBytes / 1024 / 1024} Mo au plus).`);
  let head;
  try { head = b64Head(b64); } catch { return bad('Image jointe illisible (PNG, JPEG, WebP ou GIF attendu).'); }
  if (!imageMagicOk(m[1], head)) return bad('Image jointe illisible (PNG, JPEG, WebP ou GIF attendu).');
  return { ok: true, mime: m[1], bytes };
}

// Chat : { model, messages:[{role,content}], temperature?, maxTokens? } — content : chaîne, ou liste de
// parties [{ type: 'text', text }, { type: 'image_url', image_url: { url: 'data:image/…;base64,…' } }]
// → { ok: true, value } | { ok: false, error }
export function validateChat(payload) {
  const bad = (m) => ({ ok: false, error: failure('bad_request', m) });
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return bad('Corps attendu : un objet JSON.');
  const { model, messages, temperature, maxTokens } = payload;
  if (typeof model !== 'string' || !model || model.length > LIMITS.modelLength || !/^[\w.\-/:@]+$/.test(model)) {
    return bad('Modèle Digibot manquant ou invalide.');
  }
  if (!Array.isArray(messages) || !messages.length) return bad('Aucun message à envoyer à Digibot.');
  if (messages.length > LIMITS.messages) return bad(`Trop de messages (au plus ${LIMITS.messages}).`);
  let total = 0;
  let images = 0;
  const clean = [];
  for (const m of messages) {
    if (!m || typeof m !== 'object' || !ROLES.has(m.role)) {
      return bad('Message invalide : rôle (system, user, assistant) et contenu texte attendus.');
    }
    // Contenu en PARTIES (texte + images) : validé et recopié, aucun champ imprévu ne passe.
    if (Array.isArray(m.content)) {
      const parts = [];
      for (const p of m.content) {
        if (p && p.type === 'text' && typeof p.text === 'string') {
          if (p.text.length > LIMITS.contentLength) return bad('Message trop long.');
          total += p.text.length;
          parts.push({ type: 'text', text: p.text });
        } else if (p && p.type === 'image_url' && p.image_url && typeof p.image_url === 'object') {
          if (m.role !== 'user') return bad('Les images ne peuvent venir que de l’utilisateur.');
          images += 1;
          if (images > LIMITS.images) return bad(`${LIMITS.images} images au plus par demande.`);
          const v = validateImageDataUrl(p.image_url.url);
          if (!v.ok) return bad(v.message);
          parts.push({ type: 'image_url', image_url: { url: p.image_url.url } });
        } else {
          return bad('Contenu de message non pris en charge.');
        }
      }
      if (!parts.length) return bad('Message invalide : rôle (system, user, assistant) et contenu texte attendus.');
      clean.push({ role: m.role, content: parts });
      continue;
    }
    if (typeof m.content !== 'string') {
      return bad('Message invalide : rôle (system, user, assistant) et contenu texte attendus.');
    }
    if (m.content.length > LIMITS.contentLength) return bad('Message trop long.');
    total += m.content.length;
    clean.push({ role: m.role, content: m.content });
  }
  if (total > LIMITS.totalContent) return bad('Conversation trop longue.');
  const value = { model, messages: clean };
  if (temperature != null) {
    if (typeof temperature !== 'number' || !Number.isFinite(temperature) || temperature < 0 || temperature > 2) {
      return bad('Température invalide (nombre entre 0 et 2).');
    }
    value.temperature = temperature;
  }
  if (maxTokens != null) {
    if (!Number.isInteger(maxTokens) || maxTokens <= 0) return bad('maxTokens invalide (entier positif).');
    value.maxTokens = maxTokens;
  }
  return { ok: true, value };
}

// Corps de /api/chat/completions — le même que l'exécutable.
export function buildChatBody(v) {
  const body = { model: v.model, messages: v.messages.map((m) => ({ role: m.role, content: m.content })), stream: false };
  if (typeof v.temperature === 'number' && Number.isFinite(v.temperature)) body.temperature = v.temperature;
  if (Number.isInteger(v.maxTokens) && v.maxTokens > 0) body.max_tokens = Math.min(v.maxTokens, LIMITS.maxTokens);
  return body;
}

// Recherche : { queries: [string] } → requêtes nettoyées (vides écartées, 10 au plus,
// comme l'exécutable). Une liste vide est valide : rien à chercher, résultat vide.
export function validateSearch(payload) {
  const bad = (m) => ({ ok: false, error: failure('bad_request', m) });
  if (!payload || typeof payload !== 'object' || !Array.isArray(payload.queries)) return bad('Corps attendu : { queries: [texte] }.');
  if (payload.queries.length > 100) return bad('Trop de requêtes.');
  const queries = [];
  for (const q of payload.queries) {
    if (typeof q !== 'string') return bad('Chaque requête doit être un texte.');
    const t = q.trim();
    if (t.length > LIMITS.queryLength) return bad('Requête trop longue.');
    if (t) queries.push(t);
  }
  return { ok: true, value: { queries: queries.slice(0, LIMITS.queries) } };
}

export const buildSearchBody = (v) => ({ queries: v.queries.slice() });

// ---------------------------------------------------------------------------
// Lecture des réponses (même extraction que digibotCore.cjs).
// ---------------------------------------------------------------------------

export function extractChatText(json) {
  const msg = json && json.choices && json.choices[0] && json.choices[0].message;
  if (!msg) return null;
  const c = msg.content;
  if (typeof c === 'string') return c;
  if (Array.isArray(c)) return c.map((p) => (typeof p === 'string' ? p : (p && p.text) || '')).join('');
  return null;
}

export function normalizeSearchItems(json) {
  const items = json && Array.isArray(json.items) ? json.items : [];
  return items
    .filter((it) => it && typeof it.link === 'string' && it.link)
    .map((it) => ({ link: it.link, title: String(it.title || ''), snippet: String(it.snippet || '') }));
}

// Liste des modèles de /api/models → [{ id, name }] (même règle que l'exécutable,
// electron/digibotCore.cjs : masqués et doublons écartés, triée par nom).
export function normalizeModels(json) {
  const list = Array.isArray(json) ? json : (json && Array.isArray(json.data) ? json.data : (json && Array.isArray(json.models) ? json.models : []));
  const seen = new Set();
  const out = [];
  for (const m of list) {
    if (!m || typeof m.id !== 'string' || !m.id.trim() || m.id.length > LIMITS.modelLength || /\s/.test(m.id) || seen.has(m.id)) continue;
    if (m.info && m.info.meta && m.info.meta.hidden === true) continue;
    seen.add(m.id);
    out.push({ id: m.id, name: (typeof m.name === 'string' && m.name.trim() ? m.name.trim() : m.id).slice(0, 120) });
  }
  return out.sort((a, b) => a.name.localeCompare(b.name, 'fr', { sensitivity: 'base' }));
}

export function errorMessageFromBody(status, bodyText) {
  let detail;
  try {
    const j = JSON.parse(bodyText);
    detail = (j && (j.detail || (j.error && (j.error.message || j.error)) || j.message)) || '';
    if (typeof detail !== 'string') detail = JSON.stringify(detail);
  } catch {
    detail = String(bodyText || '');
  }
  // Une page HTML n'est pas un message : on ne la recopie pas.
  if (/^\s*</.test(detail)) detail = '';
  detail = detail.replace(/\s+/g, ' ').trim().slice(0, 300);
  return `Digibot a répondu ${status}${detail ? ` : ${detail}` : ''}`;
}

// Dictée : { base64, mime } → { file: { base64, mime, filename } }. L'audio passe en base64
// (chrome.runtime.sendMessage sérialise en JSON : un ArrayBuffer n'y survit pas) et le
// multipart est reconstruit dans le service worker / l'onglet. Type ramené à sa forme de
// base (« audio/webm;codecs=opus » → « audio/webm ») et nom de fichier avec extension :
// Open WebUI compare l'un à une liste et lit l'autre.
export const DICTATION_OFF_MESSAGE = 'La dictée n’est pas activée sur Digibot : écrivez votre question.';
const AUDIO_EXT = { 'audio/webm': 'webm', 'video/webm': 'webm', 'audio/ogg': 'ogg', 'audio/wav': 'wav', 'audio/x-wav': 'wav', 'audio/wave': 'wav', 'audio/mpeg': 'mp3', 'audio/mp4': 'm4a', 'audio/x-flac': 'flac', 'audio/flac': 'flac' };
export function validateTranscribe(payload) {
  const bad = (m) => ({ ok: false, error: failure('bad_request', m) });
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return bad('Corps attendu : { base64, mime }.');
  const { base64 } = payload;
  if (typeof base64 !== 'string' || !base64) return bad('Enregistrement vide : rien à transcrire.');
  if (base64.length > Math.ceil(LIMITS.audioBytes * 4 / 3) + 8) return bad('Enregistrement trop long (10 Mo au plus) : raccourcissez-le.');
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(base64)) return bad('Enregistrement illisible.');
  const mime = String(payload.mime || 'audio/webm').split(';')[0].trim().toLowerCase();
  if (!/^(audio|video)\/[a-z0-9.+-]+$/.test(mime)) return bad('Format audio non reconnu.');
  const value = { file: { base64, mime, filename: `dictee.${AUDIO_EXT[mime] || 'webm'}` } };
  const language = normalizeLanguage(payload.language);
  if (language) value.language = language;
  return { ok: true, value };
}

// Langue de la dictée : code ISO 639-1 (« fr »), sinon vide. Sans langue imposée, Whisper (Open
// WebUI) la devine sur les premières secondes et se trompe souvent sur un enregistrement court.
// Champ de formulaire `language` ; un serveur qui ne le connaît pas l'ignore.
export function normalizeLanguage(l) {
  const s = String(l == null ? '' : l).trim().toLowerCase();
  return /^[a-z]{2,3}$/.test(s) ? s : '';
}

// Texte de la réponse `{ text }` (null si absent).
export function extractTranscript(json) {
  return json && typeof json.text === 'string' ? json.text.trim() : null;
}

// Route absente (404 / 405 / 501) = transcription indisponible chez Digibot.
export const isDictationOffStatus = (status) => status === 404 || status === 405 || status === 501;

// Session : GET /api/v1/auths/ rend l'utilisateur connecté (Open WebUI).
export function parseSessionUser(json) {
  if (!json || typeof json !== 'object') return { connected: false, user: null };
  const name = [json.name, json.email].find((v) => typeof v === 'string' && v.trim());
  if (!json.id && !name) return { connected: false, user: null };
  return { connected: true, user: name ? name.trim().slice(0, 120) : null };
}

export const isTransientStatus = (status) => status === 429 || (status >= 500 && status <= 599);

export function retryDelayMs(retryAfter, fallbackMs = 1500) {
  const s = retryAfter == null || String(retryAfter).trim() === '' ? NaN : Number(retryAfter);
  if (Number.isFinite(s) && s >= 0) return Math.min(s * 1000, 10000);
  return fallbackMs;
}

// ---------------------------------------------------------------------------
// Classement d'une réponse brute.
// ---------------------------------------------------------------------------
//
// Réponse brute (fetch direct ou depuis l'onglet) :
//   { status, type?, contentType?, url?, retryAfter?, text }   ou
//   { failed: true, timeout: bool }                              (exception réseau)
// → { ok: true, json } | { ok: false, error: { code, message, status?, transient?, retryAfter? } }
//
// « Pas de session » se reconnaît à : 401 ; 403 (cookie absent ou refusé — à rejouer
// depuis l'onglet) ; redirection (jamais suivie : elle mènerait vers la page de
// connexion Microsoft) ; page HTML là où une route d'API rend du JSON ; réponse
// venue d'une autre origine que Digibot.
export function classifyRaw(raw, timeoutMs, base = DIGIBOT_BASE) {
  if (!raw || raw.failed) {
    const timeout = !!(raw && raw.timeout);
    return {
      ok: false,
      error: failure('network', timeout
        ? `Digibot n’a pas répondu dans le délai (${Math.round((timeoutMs || 0) / 1000)} s).`
        : 'Digibot est injoignable (réseau, VPN ou proxy).', { transient: !timeout, timeout }),
    };
  }
  const noSession = (why) => ({ ok: false, error: failure('not_connected', `Pas de session Digibot dans ce navigateur (${why}) : connecte-toi à Digibot.`, { session: true }) });
  if (raw.type === 'opaqueredirect' || (raw.status >= 300 && raw.status < 400)) return noSession('redirection vers la connexion');
  if (raw.url) {
    let origin;
    try { origin = new URL(raw.url).origin; } catch { origin = null; }
    if (origin && origin !== new URL(base).origin) return noSession('page de connexion');
  }
  if (raw.status === 401) return noSession('401');
  const text = typeof raw.text === 'string' ? raw.text : '';
  if (raw.status === 403) {
    return { ok: false, error: failure('http', errorMessageFromBody(403, text), { status: 403, session: true }) };
  }
  if (!(raw.status >= 200 && raw.status < 300)) {
    return {
      ok: false,
      error: failure('http', errorMessageFromBody(raw.status, text), {
        status: raw.status,
        transient: isTransientStatus(raw.status),
        retryAfter: raw.retryAfter ?? null,
      }),
    };
  }
  const ct = String(raw.contentType || '').toLowerCase();
  if (ct.includes('text/html') || /^\s*<(!doctype|html)/i.test(text)) return noSession('page de connexion renvoyée');
  try {
    return { ok: true, json: JSON.parse(text) };
  } catch {
    return { ok: false, error: failure('http', 'Réponse de Digibot illisible (JSON attendu).', { status: raw.status }) };
  }
}

// Repli sur l'onglet : seulement quand l'appel direct a pu échouer faute de cookies
// (pas de session vue, 403) ou de réseau du service worker — jamais sur un délai
// dépassé (on rejouerait 100 s de plus) ni sur une vraie erreur de Digibot.
export function shouldFallbackToTab(error) {
  if (!error) return false;
  if (error.code === 'not_connected' || error.code === 'expired') return true;
  if (error.code === 'http' && error.status === 403) return true;
  if (error.code === 'network' && !error.timeout) return true;
  return false;
}

// Le modèle refuse un réglage (« UnsupportedParamsError: … temperature=0 ») : un
// second essai sans réglages facultatifs, comme l'exécutable.
export function shouldRetryWithoutOptional(body, error) {
  const optional = 'temperature' in body || 'max_tokens' in body;
  return optional && !!error && error.code === 'http' && /unsupported|temperature|max_tokens/i.test(String(error.message));
}

// Erreur publiée : sans les marqueurs internes.
export function publicError(e) {
  const out = { code: e && e.code ? e.code : 'http', message: (e && e.message) || 'Erreur Digibot.' };
  if (e && Number.isInteger(e.status)) out.status = e.status;
  return out;
}

// ---------------------------------------------------------------------------
// Exécution d'un travail (direct, puis repli onglet, nouvel essai passager).
// ---------------------------------------------------------------------------
//
// deps :
//   direct(req)   → réponse brute   (fetch du service worker, credentials: 'include')
//   tab(req, mode) → réponse brute  (fetch DEPUIS un onglet Digibot) — facultatif ;
//                   mode 'create' : ouvrir un onglet inactif s'il n'y en a pas,
//                   'reuse' : seulement un onglet Digibot déjà ouvert (sinon null)
//   sleep(ms)     → Promise
//   now()         → ms
//   wasConnected  → bool : la dernière session vue était ouverte (401 ⇒ « expired »)
//   openLogin()   → ouvre l'onglet de connexion au premier plan (travail 'login')
//   base          → origine attendue des réponses (défaut : Digibot ; un faux Digibot en test)
// req : { method, path, body?, timeoutMs }

const remaining = (deps, deadline, wanted) => {
  if (!deadline) return wanted;
  return Math.max(0, Math.min(wanted, deadline - deps.now()));
};

export async function callDigibot(route, body, deps, { deadline, timeoutMs, tabMode = 'create' } = {}) {
  const once = async () => {
    const t = remaining(deps, deadline, timeoutMs);
    if (t < 1000) return { ok: false, error: failure('timeout', 'Délai du travail dépassé.') };
    // Route à fichier : le corps n'est pas du JSON, `form` porte le fichier (base64) et
    // c'est le transport (service worker ou onglet) qui bâtit le multipart.
    const req = route.multipart
      ? { method: route.method, path: route.path, form: body, timeoutMs: t }
      : { method: route.method, path: route.path, body: body === undefined ? undefined : JSON.stringify(body), timeoutMs: t };
    let r = classifyRaw(await deps.direct(req), t, deps.base);
    if (!r.ok && tabMode !== 'none' && deps.tab && shouldFallbackToTab(r.error)) {
      const t2 = remaining(deps, deadline, timeoutMs);
      const raw = t2 >= 1000 ? await deps.tab({ ...req, timeoutMs: t2 }, tabMode) : null;
      if (raw) r = classifyRaw(raw, t2, deps.base); // null : pas d'onglet à réutiliser, on garde l'erreur directe
    }
    return r;
  };
  let r = await once();
  if (!r.ok && r.error.transient) {
    await deps.sleep(retryDelayMs(r.error.retryAfter));
    r = await once();
  }
  if (!r.ok && r.error.session) {
    // Toujours pas de session après le repli : jamais connecté → not_connected ;
    // session vue ouverte auparavant → expired (même sens que l'exécutable).
    const code = r.error.code === 'http' ? 'http' : (deps.wasConnected ? 'expired' : 'not_connected');
    if (code === 'expired') r.error = { ...r.error, code, message: 'La connexion à Digibot a expiré : reconnecte-toi à Digibot dans ce navigateur.' };
    else r.error = { ...r.error, code };
  }
  return r;
}

export async function checkSession(deps, opts = {}) {
  const r = await callDigibot(ROUTES.session, undefined, { ...deps, wasConnected: false }, { timeoutMs: TIMEOUTS.session, ...opts });
  if (r.ok) return parseSessionUser(r.json);
  if (r.error.code === 'not_connected' || r.error.code === 'expired') return { connected: false, user: null };
  return { connected: false, user: null, error: publicError(r.error) };
}

// ---------------------------------------------------------------------------
// Connexion SSO dans une fenêtre dédiée (14 octobre 2026).
// ---------------------------------------------------------------------------
//
// Le clic « Se connecter à Digibot » de la page ouvre une petite fenêtre sur le parcours
// SSO de Digibot ; l'extension surveille la SESSION (jamais l'adresse de la fenêtre :
// pas de permission « tabs ») et referme la fenêtre dès qu'elle est active. Ainsi
// l'utilisateur se connecte une fois et n'a rien d'autre à faire.
//
// deps (en plus de ceux de callDigibot) :
//   openLoginWindow()        → Promise<handle | null>  (ouvre la fenêtre)
//   isLoginWindowClosed(h)   → Promise<bool>           (l'utilisateur l'a fermée)
//   closeLoginWindow(h)      → Promise<void>
export async function runLogin(deps, { maxMs = LOGIN.maxMs, pollMs = LOGIN.pollMs } = {}) {
  const connected = (s) => ({ ok: true, data: { connected: true, user: s.user } });
  // Déjà connecté : aucune fenêtre à ouvrir.
  const first = await checkSession(deps, { tabMode: 'reuse' });
  if (first.connected) return connected(first);
  const handle = await deps.openLoginWindow();
  if (!handle) return { ok: false, error: failure('network', 'Impossible d’ouvrir la fenêtre de connexion Digibot.') };
  const start = deps.now();
  try {
    for (;;) {
      await deps.sleep(pollMs);
      const s = await checkSession(deps, { tabMode: 'reuse' });
      if (s.connected) return connected(s);
      if (await deps.isLoginWindowClosed(handle)) {
        // La fenêtre a pu se refermer (SSO terminé) juste après avoir posé la session.
        const last = await checkSession(deps, { tabMode: 'reuse' });
        if (last.connected) return connected(last);
        return { ok: false, error: failure('not_connected', 'Connexion annulée.') };
      }
      if (deps.now() - start >= maxMs) {
        return { ok: false, error: failure('not_connected', 'La connexion à Digibot n’a pas abouti dans les deux minutes : recommencez.') };
      }
    }
  } finally {
    try { await deps.closeLoginWindow(handle); } catch { /* fenêtre déjà fermée */ }
  }
}

// Travail venu de la page : { type: 'chat' | 'search' | 'models' | 'status', payload, ttlMs? } → { ok, data } | { ok: false, error }
export async function runJob(job, deps) {
  const deadline = deps.now() + Math.max(1000, Math.min(Number(job && job.ttlMs) || 115000, 115000));
  const type = job && job.type;
  if (type === 'chat') {
    const v = validateChat(job.payload);
    if (!v.ok) return { ok: false, error: v.error };
    const body = buildChatBody(v.value);
    let r = await callDigibot(ROUTES.chat, body, deps, { deadline, timeoutMs: TIMEOUTS.chat });
    if (!r.ok && shouldRetryWithoutOptional(body, r.error)) {
      delete body.temperature;
      delete body.max_tokens;
      r = await callDigibot(ROUTES.chat, body, deps, { deadline, timeoutMs: TIMEOUTS.chat });
    }
    if (!r.ok) return { ok: false, error: publicError(r.error) };
    const text = extractChatText(r.json);
    if (text == null) return { ok: false, error: failure('http', 'Réponse de Digibot sans contenu.') };
    return { ok: true, data: { content: text } };
  }
  if (type === 'search') {
    const v = validateSearch(job.payload);
    if (!v.ok) return { ok: false, error: v.error };
    if (!v.value.queries.length) return { ok: true, data: { results: [] } };
    const r = await callDigibot(ROUTES.search, buildSearchBody(v.value), deps, { deadline, timeoutMs: TIMEOUTS.search });
    if (!r.ok) return { ok: false, error: publicError(r.error) };
    return { ok: true, data: { results: normalizeSearchItems(r.json) } };
  }
  if (type === 'models') {
    const r = await callDigibot(ROUTES.models, undefined, deps, { deadline, timeoutMs: TIMEOUTS.models });
    if (!r.ok) return { ok: false, error: publicError(r.error) };
    return { ok: true, data: { models: normalizeModels(r.json) } };
  }
  if (type === 'transcribe') {
    const v = validateTranscribe(job.payload);
    if (!v.ok) return { ok: false, error: v.error };
    const r = await callDigibot(ROUTES.transcribe, v.value, deps, { deadline, timeoutMs: TIMEOUTS.transcribe });
    if (!r.ok) {
      if (r.error.code === 'http' && isDictationOffStatus(r.error.status)) return { ok: false, error: failure('http', DICTATION_OFF_MESSAGE, { status: r.error.status }) };
      return { ok: false, error: publicError(r.error) };
    }
    const text = extractTranscript(r.json);
    if (text == null) return { ok: false, error: failure('http', 'Réponse de Digibot sans texte.') };
    return { ok: true, data: { text } };
  }
  if (type === 'status') {
    // 'reuse' : une interrogation régulière de la page ne doit JAMAIS ouvrir d'onglet.
    const s = await checkSession(deps, { deadline, tabMode: 'reuse' });
    if (s.error) return { ok: false, error: s.error };
    return { ok: true, data: { connected: s.connected, user: s.user } };
  }
  return { ok: false, error: failure('bad_request', 'Type de travail inconnu.') };
}
