const {test}=require('node:test');
const assert=require('node:assert/strict');
const mission=require('../frontend/js/workspace_missions.js');
const options={families:[{id:'F-1',company_display:'Société Alpha'}],sies:['SIE Nancy'],regions:['Grand Est']};
const draft={mode:'existing',family_id:'',company:'',siren:'',procedure:'CF',fiscal_years:'',stage_code:'cf_start',event_date:'',summary:'',sie:'',region:'',city:'',files:[],saved:null};
const field=(html,name)=>html.match(new RegExp('<(?:input|select|textarea)\\b[^>]*\\bname="'+name+'"[^>]*>'))?.[0]||'';
const optionalSections=html=>[...html.matchAll(/<details\b[^>]*class="[^"]*missionOptionalFields[^"]*"[^>]*>[\s\S]*?<\/details>/g)].map(m=>m[0]);
const optionalContaining=(html,name)=>optionalSections(html).find(section=>field(section,name));

test('detailed RPC knowledge is an explicit progressive choice and remains available when expanded',()=>{
 const compact=mission.rpcHeaderHtml({family_id:'',year:'',expanded:false},options);
 assert.match(compact,/data-learning-expanded="false"/);
 assert.match(compact,/data-rpc-learning-details aria-expanded="false"/);
 const open=mission.rpcHeaderHtml({family_id:'F-1',year:'2023',expanded:true},options);
 assert.match(open,/data-learning-expanded="true"/);
 assert.match(open,/data-rpc-learning-details aria-expanded="true"/);
 assert.match(open,/Replier les connaissances/);
});

// A required inactive dossier field or a collapsed required field makes native validation unusable.
test('intake switches required dossier fields without hiding required inputs in optional details',()=>{
 assert.equal(typeof mission.intakeHtml,'function');
 const existing=mission.intakeHtml(draft,options),fresh=mission.intakeHtml({...draft,mode:'new'},options);
 assert.match(field(existing,'family_id'),/\brequired\b/);
 assert.doesNotMatch(field(existing,'company'),/\brequired\b/);
 assert.doesNotMatch(field(fresh,'family_id'),/\brequired\b/);
 assert.match(field(fresh,'company'),/\brequired\b/);
 assert.match(existing,/<div\b[^>]*data-intake-new\b[^>]*\bhidden\b/);
 assert.match(fresh,/<div\b[^>]*data-intake-existing\b[^>]*\bhidden\b/);
 for(const html of [existing,fresh])for(const section of optionalSections(html))assert.doesNotMatch(section,/\brequired\b/);
});

// Empty optional data should not lengthen the form; restored values must remain discoverable.
test('geography and received questions remain visible while the response draft is optional',()=>{
 const blank=mission.intakeHtml({...draft,mode:'new'},options);
 const comment=optionalContaining(blank,'summary');
 assert.equal(optionalContaining(blank,'city'),undefined,'mission criteria stay directly visible');
 assert.ok(field(blank,'city'),'the geography control remains available');
 assert.equal(comment,undefined,'received questions are directly visible');
 assert.ok(field(blank,'summary'),'the received questions remain editable');
 assert.match(blank,/<details class="missionFormSection missionResponsePlan"><summary>Réponse en préparation<\/summary>[\s\S]*?name="response_plan"/,'the response draft remains available in a folded disclosure');
 const restored=mission.intakeHtml({...draft,mode:'new',company:'Alpha',city:'Nancy',summary:'Courrier à relire'},options);
 assert.equal(optionalContaining(restored,'city'),undefined);
 assert.equal(optionalContaining(restored,'summary'),undefined);
 assert.match(field(restored,'city'),/value="Nancy"/);
 assert.match(restored,/>Courrier à relire<\/textarea>/);
});

test('new company activity stays optional and preserves an explicit official code and nomenclature',()=>{
 const html=mission.intakeHtml({...draft,mode:'new',naf_code:'62.01Z',naf_version:'NAFRev2'},options);
 assert.match(field(html,'naf_code'),/value="62\.01Z"/);
 assert.doesNotMatch(field(html,'naf_code'),/\brequired\b/);
 assert.match(html,/value="NAFRev2" selected/);
 assert.match(html,/value="NAF2025"/);
 assert.equal(optionalContaining(html,'naf_code'),undefined,'activity stays directly visible');
 const advanced=optionalContaining(html,'naf_version');
 assert.ok(advanced,'advanced nomenclature remains available');
 assert.doesNotMatch(advanced.split('>')[0],/\bopen\b/);
});

// Compact rendering must keep the server intake/upload contract and every procedure step.
test('intake retains three ordered sections, all fields, multiple years and direct upload access',()=>{
 const html=mission.intakeHtml({...draft,family_id:'F-1',procedure:'DIC',fiscal_years:'2023;2024',stage_code:'dic_response',files:[{name:'Réponse.pdf'}]},options);
 const sections=[...html.matchAll(/<section class="missionFormSection[^"]*">([\s\S]*?)<\/section>/g)].map(m=>m[1]);
 assert.equal(sections.length,3);
 assert.match(sections[0],/name="family_id"/);
 assert.match(sections[1],/name="procedure"/);
 assert.match(sections[2],/name="stage_code"/);
 for(const name of ['mode','family_id','company','siren','city','sie','region','procedure','fiscal_years','stage_code','event_date','summary','files'])assert.ok(field(html,name),name+' remains in the form');
 assert.match(field(html,'fiscal_years'),/value="2023;2024"/);
 assert.match(html,/value="dic_response" selected/);
 assert.match(field(html,'files'),/\bmultiple\b/);
 assert.match(field(html,'files'),/accept="\.pdf,\.xlsx,\.xlsm,\.tsv,\.txt"/);
 assert.equal(optionalContaining(html,'files'),undefined,'upload must stay directly available');
 assert.match(html,/Réponse\.pdf/);
 assert.match(html,/class="missionCompactSummary"[^>]*>Société Alpha · DIC · 2023;2024<\/p>/);
 for(const section of sections)assert.match(section,/<h2 class="missionStepTitle">/);
});

test('restored form data is escaped and intake retry states preserve their disabled controls',()=>{
 const html=mission.intakeHtml({...draft,mode:'new',company:'<script>alert(1)</script>',summary:'<img src=x>',saved:{procedure:'CF',fiscal_years:'2023',family_id:'F-1'},inFlight:true},options);
 assert.doesNotMatch(html,/<script>|<img src=x>/);
 assert.match(html,/&lt;script&gt;/);
 assert.match(field(html,'files'),/\bdisabled\b/);
 assert.match(html,/<fieldset[^>]*\bdisabled\b/);
 assert.match(html,/Réessayer l’envoi des pièces/);
 assert.match(html,/data-mission-next-round/);
});

// Secondary RPC actions must not obscure context, and their existing availability rules stay intact.
test('RPC context keeps dossier and multiple exercises accessible before comparison and explicit preparation save',()=>{
 assert.equal(typeof mission.rpcHeaderHtml,'function');
 const blank=mission.rpcHeaderHtml({family_id:'',year:'',saved:null},options);
 const context=blank.match(/<div class="rpcContext">([\s\S]*?)<\/div>\s*<\/details>/)?.[1]||blank;
 assert.match(context,/data-rpc-context="family_id"/);
 assert.match(context,/data-rpc-context="fiscal_years"/);
 assert.match(context,/data-rpc-context="comparison_year"/);
 assert.match(blank,/<button\b[^>]*data-rpc-open-documents[^>]*\bdisabled\b/);
 assert.ok(blank.indexOf('</form>')<blank.indexOf('data-mission-comparison-slot'),'comparables accompany the form in a separate panel');
 assert.match(blank,/<button\b[^>]*type="submit"[^>]*data-rpc-save/);
 assert.match(field(blank,'company'),/required/);
 const ready=mission.rpcHeaderHtml({family_id:'F-1',year:'2024',saved:null},options);
 assert.doesNotMatch(ready.match(/<button\b[^>]*data-rpc-save[^>]*>/)[0],/\bdisabled\b/);
 assert.doesNotMatch(ready.match(/<button\b[^>]*data-rpc-open-documents[^>]*>/)[0],/\bdisabled\b/);
 assert.match(ready,/class="missionCompactSummary"[^>]*>Société Alpha · RPC · 2024<\/p>/);
 const invalid=mission.rpcHeaderHtml({family_id:'F-1',year:'24',saved:null},options);
 assert.match(field(invalid,'fiscal_years'),/required/);
 const saved=mission.rpcHeaderHtml({family_id:'F-1',year:'2024',saved:{}},options);
 assert.match(saved,/Préparation enregistrée/);
});
