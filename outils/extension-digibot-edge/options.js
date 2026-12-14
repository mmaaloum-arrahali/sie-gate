/* global chrome */
// Page d'options : état de la session Digibot, « Tester » et « Se connecter ». Rien à
// saisir — plus de relais ni de jeton (14 octobre 2026).

const $ = (id) => document.getElementById(id);

function show({ connected, user, error }) {
  const el = $('etat');
  el.replaceChildren();
  const l1 = document.createElement('div');
  l1.className = connected ? 'ok' : 'ko';
  l1.textContent = connected ? `Digibot : connecté${user ? ` (${user})` : ''}.` : 'Digibot : pas de session dans ce navigateur — « Se connecter à Digibot ».';
  el.append(l1);
  if (error) {
    const l2 = document.createElement('div');
    l2.className = 'neutre'; l2.textContent = error;
    el.append(l2);
  }
}

async function ask(type, waitingText) {
  $('etat').textContent = waitingText;
  $('tester').disabled = true; $('connexion').disabled = true;
  try { show(await chrome.runtime.sendMessage({ type })); } catch { show({ connected: false, error: 'L’extension ne répond pas : rechargez-la.' }); }
  $('tester').disabled = false; $('connexion').disabled = false;
}

$('tester').addEventListener('click', () => ask('tester', 'Test en cours…'));
$('connexion').addEventListener('click', () => ask('connexion', 'Fenêtre de connexion ouverte : connectez-vous (elle se refermera seule)…'));

chrome.runtime.sendMessage({ type: 'etat' }).then(show).catch(() => {});

// Journal des dernières erreurs (21 octobre 2026) : une ligne par erreur, la plus récente en haut.
const ligne = (e) => `${new Date(e.at).toLocaleString('fr-FR')} · ${e.op} · ${e.code}${e.status ? ` ${e.status}` : ''} · ${Math.round(e.ms / 100) / 10} s — ${e.message}${e.note ? ` (${e.note})` : ''}`;
async function journal() {
  let list = [];
  try { list = await chrome.runtime.sendMessage({ type: 'journal' }); } catch { /* extension endormie */ }
  $('journal').textContent = list && list.length ? list.map(ligne).join('\n') : 'Aucune erreur enregistrée.';
}
$('journal-maj').addEventListener('click', journal);
$('journal-copier').addEventListener('click', () => navigator.clipboard.writeText($('journal').textContent).catch(() => {}));
$('journal-vider').addEventListener('click', async () => { await chrome.runtime.sendMessage({ type: 'journal-vider' }).catch(() => {}); journal(); });
journal();
