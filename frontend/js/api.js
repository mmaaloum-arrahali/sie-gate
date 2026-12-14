(()=>{
 const cache=new Map(),inflight=new Map();
 const now=()=>Date.now();
 const sleep=ms=>new Promise(r=>setTimeout(r,ms));
 function cacheable(url,opt){return String(opt.method||'GET').toUpperCase()==='GET'&&!url.includes('/api/health')&&!url.includes('/api/jobs')&&!url.includes('/status')}
 function invalidate(prefix=''){
  for(const key of new Set([...cache.keys(),...inflight.keys()]))if(!prefix||key.includes(prefix)){cache.delete(key);inflight.delete(key)}
 }
 function isRetryable(err){return !err?.status||Number(err.status)>=500||err?.name==='AbortError'||/délai|réseau|fetch|network/i.test(String(err?.message||''))}
 async function oneAttempt(url,opt,attempt){
  const controller=new AbortController();
  const baseTimeout=Number(opt.timeout||45000),timeout=baseTimeout+attempt*10000;
  const timer=setTimeout(()=>controller.abort(),timeout);
  const headers=new Headers(opt.headers||{});
  if(String(url).startsWith('/api/')){
   let user='consultant',role='consultant',token='';
   try{user=localStorage.getItem('ipbox_user')||'consultant';role=localStorage.getItem('ipbox_role')||'consultant';token=sessionStorage.getItem('ipbox_manager_token')||sessionStorage.getItem('consultant_session')||''}catch{}
   headers.set('X-IPBox-User',user);headers.set('X-IPBox-Role',role);if(token)headers.set('X-IPBox-Session',token);
  }
  const cfg={...opt,headers,signal:opt.signal||controller.signal};delete cfg.timeout;delete cfg.retries;
  try{
   const r=await fetch(url,cfg);let j={};
   try{j=await r.json()}catch(parseError){const x=new Error('La réponse du serveur n’a pas pu être lue. Réessayez dans un instant.');x.status=r.status;x.url=url;throw x}
   if(r.status===401&&!url.startsWith('/api/auth/')&&headers.get('X-IPBox-Session')&&sessionStorage.getItem('consultant_session')===headers.get('X-IPBox-Session')){
    sessionStorage.removeItem('consultant_session');invalidate();window.location.reload();
   }
   if(!r.ok){const e=new Error(j.detail||j.error||`HTTP ${r.status}`);e.status=r.status;e.url=url;throw e}
   return j;
  }catch(e){
   if(e?.name==='AbortError'){
    const x=new Error('Le chargement prend trop de temps. Réessayez dans un instant.');x.name='TimeoutError';x.url=url;throw x;
   }
   if(!e.url)e.url=url;
   throw e;
  }finally{clearTimeout(timer)}
 }
 async function raw(url,opt={}){
  const method=String(opt.method||'GET').toUpperCase();
  const maxRetries=Number(opt.retries??(method==='GET'?1:0));
  let last;
  for(let attempt=0;attempt<=maxRetries;attempt++){
   try{return await oneAttempt(url,opt,attempt)}catch(e){last=e;if(attempt>=maxRetries||!isRetryable(e))break;await sleep(350*(attempt+1))}
  }
  if(method==='GET'&&String(url).startsWith('/api/')&&!url.includes('/api/health')&&!url.includes('/api/jobs'))window.dispatchEvent(new CustomEvent('ipbox:api-error',{detail:{path:String(url).split('?')[0],message:String(last?.message||'Réseau indisponible'),status:last?.status||0}}));
  throw last;
 }
 window.API={
  async call(url,opt={}){
   const can=cacheable(url,opt),ttl=Number(opt.cacheTtl??15000);
   if(can){
    const hit=cache.get(url);if(hit&&now()-hit.t<ttl)return hit.v;
    if(inflight.has(url))return inflight.get(url);
   }
   // The promise identity is this request's generation token. Invalidation retires
   // it immediately, so a late response cannot refill the cache or remove a newer GET.
   const p=raw(url,opt).then(v=>{if(can&&inflight.get(url)===p)cache.set(url,{t:now(),v});if(String(url).startsWith('/api/')){window.dispatchEvent(new CustomEvent('ipbox:api-recovered',{detail:{path:String(url).split('?')[0]}}));if(String(opt.method||'GET').toUpperCase()!=='GET'){invalidate();window.dispatchEvent(new CustomEvent('ipbox:data-change',{detail:{path:url,method:String(opt.method).toUpperCase()}}))}}return v}).finally(()=>{if(can&&inflight.get(url)===p)inflight.delete(url)});
   if(can)inflight.set(url,p);return p;
  },
  json(method,url,data){this.invalidate();return this.call(url,{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data||{}),cacheTtl:0,retries:0})},
  invalidate,
  profile(){return {id:localStorage.getItem('ipbox_user')||'consultant',role:localStorage.getItem('ipbox_role')||'consultant',name:localStorage.getItem('ipbox_name')||'Consultant'}},
  setProfile(p){localStorage.setItem('ipbox_user',p.id||'consultant');localStorage.setItem('ipbox_role',p.role||'consultant');localStorage.setItem('ipbox_name',p.display_name||p.name||p.id||'Consultant');this.invalidate();return this.profile()},
  stats(){return {cached:cache.size,inflight:inflight.size}}
 };
})();
