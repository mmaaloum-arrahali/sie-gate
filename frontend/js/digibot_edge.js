(function (win) {
 'use strict';
 const origin = win.location.origin;
 if (!['http://localhost:8765', 'http://127.0.0.1:8765'].includes(origin)) return;
 const assistant = win.SIEGateAssistant;
 if (!assistant?.registerConnector) return;
 const prefix = 'ipboussole-digibot:';
 const pending = new Map();
 let installed = false;

 function request(op, payload, signal) {
  return new Promise((resolve, reject) => {
   if (signal?.aborted) return reject(new Error('Demande annulée.'));
   const id = crypto.randomUUID();
   const finish = (data, error) => {
    clearTimeout(timer);
    pending.delete(id);
    signal?.removeEventListener('abort', cancel);
    if (error) reject(new Error(error)); else resolve(data);
   };
   const cancel = () => finish(null, 'Demande annulée.');
   const timer = setTimeout(() => finish(null, 'DigiBot tarde à répondre. Réessayez depuis le dossier.'), 155000);
   pending.set(id, finish);
   signal?.addEventListener('abort', cancel, {once:true});
   win.postMessage({type:prefix+'request', id, op, payload}, origin);
  });
 }
 win.addEventListener('message', event => {
  if (event.source !== win || event.origin !== origin) return;
  const msg = event.data;
  if (msg?.type === prefix+'response') {
   pending.get(msg.id)?.(msg.data, msg.ok ? null : msg.error?.message || 'DigiBot est indisponible.');
  }
  if (msg?.type !== prefix+'ready' || msg.version !== 1 || installed) return;
  installed = true;
  const adapter = {
   id:'digibot-edge',
   async send(payload, {signal}) {
    const {models} = await request('models', {}, signal);
    const model = models?.find(item => item.id)?.id;
    if (!model) throw new Error('Aucun modèle accessible avec cette session DigiBot.');
    const messages = [{role:'user', content:payload.images?.length?[{type:'text',text:payload.brief},...payload.images.map(url=>({type:'image_url',image_url:{url}}))]:payload.brief}, ...payload.messages
     .filter(message => message.origin !== 'local')
     .map(({role, content}) => ({role, content}))];
    const reply = await request('chat', {model, messages}, signal);
    if (!reply?.content?.trim()) throw new Error('DigiBot a renvoyé une réponse vide.');
    return {text:reply.content};
   },
   async login() {
    const session = await request('login', {});
    if (!session?.connected) throw new Error('Connexion Leyton à renouveler.');
   }
  };
  assistant.registerConnector(adapter);
  win.SIEGateDocumentDigiBot = {login: adapter.login, analyze: (prompt,images=[]) => adapter.send({brief:prompt, images, messages:[]}, {})};
 });
 win.postMessage({type:prefix+'ping'}, origin);
})(window);
