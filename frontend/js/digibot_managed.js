/* Document review uses the same Edge session as the dossier assistant. */
const digibotPageProgress=new WeakMap();
document.addEventListener('click', async event => {
  const button = event.target.closest('[data-managed-digibot]');
  if (!button) return;
  const panel = button.closest('#localAiPanel');
  const status = panel.querySelector('#digibotManagedStatus');
  const connector = window.SIEGateDocumentDigiBot;
  if (!connector) {
    status.textContent = 'Extension DigiBot indisponible. Activez-la dans Edge puis actualisez IP Boussole.';
    return;
  }
  if (panel.dataset.digibotBusy) return;
  panel.dataset.digibotBusy = '1';
  button.disabled = true;
  try {
    if (button.dataset.managedDigibot === 'open') {
      status.textContent = 'Connexion Leyton en cours…';
      await connector.login();
      status.textContent = 'Session Leyton connectée.';
      return;
    }
    if(panel.querySelector('[data-digibot-pages]')?.checked){
      const progress=digibotPageProgress.get(panel)||{completed:[],first:1};
      digibotPageProgress.set(panel,progress);
      const completed=progress.completed;
      let first=progress.first;
      while(panel.isConnected){
        const batch=await window.documentReview.batch(panel,first);
        if(!panel.isConnected)return;
        status.textContent=`Envoi des pages ${first} à ${batch.last} sur ${batch.total}…`;
        const reply=await connector.analyze(batch.prompt,batch.images);
        if(!panel.isConnected)return;
        const result=await window.documentReview.verify(panel,reply.text,first,completed);
        if(!result)return;
        completed.push(result);
        if(batch.last>=batch.total){digibotPageProgress.delete(panel);status.textContent=`${batch.total} pages analysées en ${completed.length} lot(s).`;return}
        first=batch.last+1;progress.first=first;
      }
      return;
    }
    const prompt = window.documentReview.prompt(panel)?.trim();
    if (!prompt) throw new Error('Aucun passage disponible. Vérifiez la lecture OCR puis actualisez les consignes.');
    status.textContent = 'Analyse des passages en cours…';
    const reply = await connector.analyze(prompt);
    if (!panel.isConnected) return;
    status.textContent = 'Réponse reçue. Vérification des citations dans la pièce…';
    await window.documentReview.verify(panel, reply.text);
    status.textContent = '';
  } catch (error) {
    const next=digibotPageProgress.get(panel)?.first;
    status.textContent = error.message+(next>1?` · Relancez pour reprendre à la page ${next}.`:'');
  } finally {
    button.disabled = false;
    delete panel.dataset.digibotBusy;
  }
});
