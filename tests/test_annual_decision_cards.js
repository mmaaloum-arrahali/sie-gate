const assert=require('node:assert/strict');
const fs=require('node:fs');
const source=fs.readFileSync(__dirname+'/../frontend/js/app.js','utf8');

assert.match(source,/annualDecisionGrid/,'Annual decisions use cards rather than a wide administrative table');
assert.match(source,/data-editor-action="edit-year" data-fid=/,'Each annual card exposes its own edit action');
assert.match(source,/Modifier l’enjeu/,'The edit action is explicit to the consultant');
console.log('OK annual decisions use direct editable cards');
