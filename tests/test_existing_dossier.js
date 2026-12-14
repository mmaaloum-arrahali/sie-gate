const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const file = __dirname + '/../frontend/js/existing_dossier.js';
const view = fs.existsSync(file) ? require(file) : {};
const query = { company: 'Alpha Conseil', siren: '123456789', exclude_family_id: '' };
const exact = {family_id: 'A', company: 'Alpha <script>', siren: '123456789', region: 'Grand Est', sie: 'SIE Nancy', years: ['2021', '2023'], match_kind: 'exact_siren', confidence_label: 'SIREN identique'};
const suggestion = {...exact, family_id: 'B', company: 'Alpha Conseils', siren: '', match_kind: 'name_suggestion', confidence_label: 'Nom proche — identité à vérifier'};
const checked = {state: 'checked', query, company: query.company, siren: query.siren, exact_count: 1, suggestion_count: 1, matches: [exact, suggestion]};

test('normalization keeps the complete query identity for stale-response checks', () => {
  assert.equal(typeof view.normalizeQuery, 'function');
  assert.deepEqual(view.normalizeQuery({company: ' Alpha   Conseil ', siren: '123.456 789', exclude_family_id: ' A '}), {company: 'Alpha Conseil', siren: '123456789', exclude_family_id: 'A'});
});

test('response acceptance rejects stale company, SIREN and current-family scope', () => {
  assert.equal(typeof view.accepts, 'function');
  assert.equal(view.accepts(checked, query), true);
  assert.equal(view.accepts(checked, {...query, company: 'Beta'}), false);
  assert.equal(view.accepts(checked, {...query, siren: '999999999'}), false);
  assert.equal(view.accepts(checked, {...query, exclude_family_id: 'A'}), false);
  assert.equal(view.accepts({...checked, query: undefined}, query), false);
  assert.equal(view.accepts({...checked, state: 'searching'}, query), false);
  assert.equal(view.accepts({...checked, query: {...query, company: ''}}, query), false);
});

test('exact matches and cautious suggestions have separate headings and explicit open actions', () => {
  assert.equal(typeof view.render, 'function');
  const html = view.render(checked);
  assert.match(html, /Dossier existant trouvé/);
  assert.match(html, /Suggestions à vérifier/);
  assert.match(html, /Alpha &lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
  assert.match(html, /data-action="open-family-tab" data-id="A" data-tab="case"/);
  assert.match(html, />Ouvrir le dossier<\/button>/);
  assert.match(html, /SIE Nancy/);
  assert.match(html, /2021.*2023/);
  assert.doesNotMatch(html, /data-mission-existing-id/);
  assert.doesNotMatch(html, /\b100\s*%/);
});

test('using an existing dossier is a separate optional action with escaped exact IDs', () => {
  const html = view.render({...checked, matches: [{...exact, family_id: 'A"<'}]}, {allowSelect: true});
  assert.match(html, /data-id="A&quot;&lt;"/);
  assert.match(html, /data-mission-existing-id="A&quot;&lt;"/);
  assert.match(html, />Utiliser ce dossier<\/button>/);
  assert.equal((html.match(/<button/g) || []).length, 2);
});

test('checked absence and unavailable lookup are visibly different', () => {
  const empty = view.render({...checked, matches: [], exact_count: 0, suggestion_count: 0});
  assert.match(empty, /Aucun dossier correspondant/);
  const failure = view.render({state: 'error'});
  assert.match(failure, /Vérification indisponible/);
  assert.doesNotMatch(failure, /Aucun dossier/);
  assert.match(view.render({state: 'searching'}), /Vérification en cours/);
  assert.match(view.render({state: 'needs_input'}), /nom.*SIREN/i);
});

test('untrusted rows cannot fabricate an exact identity or unsafe action', () => {
  const html = view.render({...checked, matches: [{...exact, match_kind: '<unsafe>'}, {...exact, family_id: ''}]});
  assert.doesNotMatch(html, /Dossier existant trouvé/);
  assert.doesNotMatch(html, /data-id=""/);
  assert.match(html, /Suggestions à vérifier/);
  assert.match(html, /identité à vérifier/i);
});
