(function (root) {
  'use strict';
  const exactKinds = new Set(['exact_siren', 'exact_name', 'exact_alias']);
  const E = value => String(value == null ? '' : value).replace(/[&<>"']/g, c => ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));
  const text = value => typeof value === 'string' ? value.replace(/\s+/g, ' ').trim() : '';

  function normalizeQuery(query = {}) {
    return {company: text(query.company), siren: text(query.siren).replace(/\D/g, ''), exclude_family_id: text(query.exclude_family_id)};
  }

  function accepts(data, query) {
    if (!data || !['checked', 'needs_input'].includes(data.state) || !data.query || typeof data.query !== 'object' || Array.isArray(data.query)) return false;
    if (!['company', 'siren', 'exclude_family_id'].every(key => typeof data.query[key] === 'string')) return false;
    const wanted = normalizeQuery(query), actual = normalizeQuery(data.query);
    return ['company', 'siren', 'exclude_family_id'].every(key => actual[key] === wanted[key]);
  }

  function card(item, options) {
    const exact = exactKinds.has(item.match_kind);
    const label = exact || item.match_kind === 'name_suggestion' ? item.confidence_label : 'Identité à vérifier';
    const metadata = [item.siren ? 'SIREN ' + item.siren : 'SIREN non renseigné', item.region, item.sie].filter(Boolean);
    const years = Array.isArray(item.years) ? item.years.filter(y => /^20\d{2}$/.test(String(y))) : [];
    return `<article class="existingDossierCard" data-match-kind="${exact ? E(item.match_kind) : 'name_suggestion'}"><div class="existingDossierIdentity"><strong>${E(item.company || 'Dossier existant')}</strong><span class="existingDossierConfidence">${E(label || 'Identité à vérifier')}</span><p>${metadata.map(E).join(' · ')}</p>${years.length ? `<small>Exercices suivis : ${years.map(E).join(', ')}</small>` : '<small>Exercices non renseignés</small>'}</div><div class="existingDossierActions"><button type="button" class="btn secondary small" data-action="open-family-tab" data-id="${E(item.family_id)}" data-tab="case">Ouvrir le dossier</button>${options.allowSelect ? `<button type="button" class="btn small" data-mission-existing-id="${E(item.family_id)}">Utiliser ce dossier</button>` : ''}</div></article>`;
  }

  function render(data = {}, options = {}) {
    const message = (state, title, body) => `<section class="existingDossierCheck" data-existing-state="${state}" role="status" aria-live="polite"><strong>${title}</strong><p>${body}</p></section>`;
    if (data.state === 'searching') return message('searching', 'Vérification en cours…', 'Recherche parmi les dossiers existants.');
    if (data.state === 'error') return message('error', 'Vérification indisponible', 'Réessayez la vérification avant de créer un dossier.');
    if (data.state !== 'checked') return message('needs_input', 'Vérifier les dossiers existants', 'Saisissez un nom de société significatif ou un SIREN complet.');
    const rows = (Array.isArray(data.matches) ? data.matches : []).filter(item => item && typeof item.family_id === 'string' && item.family_id.trim());
    const exact = rows.filter(item => exactKinds.has(item.match_kind));
    const suggestions = rows.filter(item => !exactKinds.has(item.match_kind));
    if (!rows.length) return message('checked', 'Aucun dossier correspondant', 'Vérification effectuée avec les informations saisies.');
    return `<section class="existingDossierCheck" data-existing-state="checked" aria-label="Vérification des dossiers existants">${exact.length ? `<div class="existingDossierGroup existingDossierExact"><h4>${exact.length > 1 ? 'Dossiers existants trouvés' : 'Dossier existant trouvé'}</h4><p>Vérifiez l’entité fiscale puis ouvrez le dossier pour consulter son historique.</p>${exact.map(item => card(item, options)).join('')}</div>` : ''}${suggestions.length ? `<div class="existingDossierGroup existingDossierSuggestions"><h4>Suggestions à vérifier</h4><p>Ces ressemblances ou liens de dossier ne prouvent pas qu’il s’agit de la même entité.</p>${suggestions.map(item => card(item, options)).join('')}</div>` : ''}</section>`;
  }

  const api = {normalizeQuery, accepts, render};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  root.SIEExistingDossier = api;
})(typeof window !== 'undefined' ? window : globalThis);
