'use strict';
const el=id=>document.getElementById(id);
const login=el('login'), workspace=el('workspace'), detail=el('detail');
let token=sessionStorage.getItem('consultant_session')||'', generation=0;
function message(text){el('status').textContent=text}
function signedOut(){
 generation++;token='';sessionStorage.removeItem('consultant_session');workspace.hidden=true;
 el('list').replaceChildren();detail.replaceChildren();el('management').reset();login.hidden=false;loadProfiles();
}
async function api(path,body){
 const response=await fetch(path,{method:body?'POST':'GET',headers:{'X-IPBox-Session':token,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,cache:'no-store'});
 const data=await response.json();
 if(!response.ok){if(response.status===401)signedOut();throw Error(data.detail||'Action refusée.')}
 return data;
}
function ui(fn){return async event=>{event?.preventDefault();message('');try{await fn()}catch(error){message(error.message)}}}
function append(parent,tag,text){const node=document.createElement(tag);node.textContent=text;parent.append(node);return node}
async function list(comparable){
 const request=++generation;detail.replaceChildren();el('list').replaceChildren();
 const items=await api('/api/consultant/'+(comparable?'comparables':'suivi'));if(request!==generation)return;
 workspace.hidden=false;login.hidden=true;el('heading').textContent=comparable?'Comparables · lecture seule':'Mon suivi';
 const ul=append(el('list'),'ul','');
 for(const item of items){const button=append(append(ul,'li',''),'button',item.company_display);button.onclick=ui(()=>openDossier(item,comparable))}
 if(!items.length)message(comparable?'Aucun autre dossier.':'Aucun dossier affecté à votre profil.');
}
async function openDossier(item,comparable){
 const request=++generation,path='/api/families/'+encodeURIComponent(item.id)+'/editor';
 const data=await api(path);if(request!==generation)return;
 detail.replaceChildren();append(detail,'h3',item.company_display);
 for(const year of data.years||[])append(detail,'p',[year.fiscal_year,year.is_gain_claimed==null?'':'Gain réclamé : '+year.is_gain_claimed+' €'].filter(Boolean).join(' · '));
 if(data.family?.user_comments)append(detail,'p',data.family.user_comments);
 if(data.events?.length){
  const timeline=append(detail,'details','');append(timeline,'summary','Parcours · '+data.events.length+' étapes');
  for(const event of data.events)append(timeline,'p',[event.event_date,event.event_type,event.summary].filter(Boolean).join(' · '));
 }
 for(const note of data.notes||[]){
  append(detail,'p',[note.author,note.text].filter(Boolean).join(' · '));
  if(!comparable){
   const editor=append(detail,'details','');append(editor,'summary','Modifier le commentaire');
   const form=append(editor,'form',''),field=append(append(form,'label','Commentaire'),'textarea','');
   field.value=note.text;field.required=true;append(form,'button','Enregistrer');
   form.onsubmit=ui(async()=>{await api(path+'/notes/'+note.id,{text:field.value,fiscal_year:note.fiscal_year});if(request===generation)await openDossier(item,false)});
  }
 }
 if(!comparable){
  for(const [label,kind,key] of [['Ajouter un commentaire','notes','text'],['Ajouter un exercice','years','year']]){
   const form=append(detail,'form',''),field=append(append(form,'label',label),kind==='notes'?'textarea':'input','');
   field.required=true;if(kind==='years')field.pattern='20[0-9]{2}';
   const save=append(form,'button','Enregistrer');form.onsubmit=ui(async()=>{save.disabled=true;try{await api(path+'/'+kind,{[key]:field.value});if(request===generation)await openDossier(item,false)}finally{save.disabled=false}});
  }
 }
 detail.scrollIntoView({block:'start'});
}
async function loadProfiles(){
 const profiles=el('profiles');profiles.replaceChildren();
 try{
  const users=await api('/api/auth/consultant/profiles');
  for(const user of users){
   const button=append(profiles,'button',user.display_name);button.className='btn secondary';
   button.onclick=ui(async()=>{
    profiles.inert=true;
    try{
     const data=await api('/api/auth/consultant/select',{user:user.id});
     if(data.password_required){location.assign('/index.html');return}
     sessionStorage.removeItem('ipbox_manager_token');token=data.token;
     sessionStorage.setItem('consultant_session',token);await list(false);
    }finally{profiles.inert=false}
   });
  }
  if(!users.length)message('Aucun profil consultant disponible.');
 }catch(error){message(error.message)}
}
el('management').onsubmit=ui(async()=>{
 const form=el('management'),user=form.elements.user.value;
 const data=await api('/api/auth/manager',{user,pin:form.elements.password.value});
 sessionStorage.setItem('ipbox_manager_token',data.token);localStorage.setItem('ipbox_user',user);localStorage.setItem('ipbox_role',user);location.assign('/index.html');
});
el('mine').onclick=ui(()=>list(false));el('others').onclick=ui(()=>list(true));
el('exit').onclick=ui(async()=>{try{await api('/api/auth/logout',{})}finally{signedOut()}});
if(token)ui(()=>list(false))();else loadProfiles();
