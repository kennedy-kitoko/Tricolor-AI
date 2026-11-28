(() => {
  const developerSection=document.getElementById('developpeur');
  if(developerSection)document.querySelector('main').append(developerSection);
  const adaptivePillar=document.querySelectorAll('.pillar')[1];
  const communicationPillar=document.querySelectorAll('.pillar')[2];
  if(adaptivePillar){
    adaptivePillar.querySelector('p').textContent='À partir des files de véhicules arrêtés et de leur attente moyenne, le décideur propose les mouvements à servir. Le Traffic Protocol vérifie ensuite quand conserver le vert et quand autoriser un changement.';
    const details=document.createElement('div');details.className='pillar-details';details.innerHTML='<h4>Comment le système s’adapte</h4><ol><li><strong>Mesurer.</strong> Actualiser la file et l’attente de chaque mouvement à partir du suivi des véhicules.</li><li><strong>Comparer.</strong> Évaluer la demande des directions concurrentes et les arrivées prévues lorsqu’elles sont disponibles.</li><li><strong>Décider sous contraintes.</strong> Dans la configuration expérimentale, conserver au moins 15 secondes de vert. Puis réexaminer la situation toutes les 5 secondes : prolonger la même phase sans remettre son compteur à zéro, ou préparer une nouvelle phase, avec un plafond de 60 secondes de vert continu.</li><li><strong>Limiter les basculements.</strong> Appliquer une marge de changement pour les décisions non obligatoires. Une demande concurrente retardée peut recevoir une priorité selon le protocole.</li><li><strong>Exécuter la transition.</strong> Respecter le jaune prévu et les dégagements configurés avant d’ouvrir les mouvements compatibles suivants.</li></ol><p class="pillar-objective"><strong>Objectif :</strong> mieux répartir le temps de passage selon la demande, réduire les attentes et éviter les changements inutiles. Ces effets doivent être mesurés en simulation puis lors des essais.</p>';adaptivePillar.querySelector('.mini-visual').before(details);
  }
  if(communicationPillar){
    communicationPillar.querySelector('p').textContent='Les intersections voisines partagent des départs horodatés et des prévisions d’arrivée. Chaque contrôleur peut ainsi préparer le passage d’un groupe de véhicules en tenant compte de ses propres files et, si elle est mesurée, de la capacité disponible en aval.';
    const details=document.createElement('div');details.className='pillar-details';details.innerHTML='<h4>Comment les carrefours se coordonnent</h4><ol><li><strong>Annoncer les départs.</strong> Une ligne de sortie compte les véhicules ayant quitté le carrefour A et transmet au voisin B leur direction, leur nombre et leur fenêtre de départ.</li><li><strong>Anticiper l’arrivée.</strong> La liaison routière et un temps de parcours estimé donnent une fenêtre d’arrivée à B. Sa ligne d’approche confirme ensuite le flux : prévisions et observations ne sont pas comptées deux fois.</li><li><strong>Préparer le service.</strong> B tient compte de ce groupe dans ses prochaines décisions. Il peut conserver une phase compatible ou la préparer, tout en respectant les autres files, les priorités et les contraintes temporelles.</li><li><strong>Considérer l’aval.</strong> Si des mesures fiables montrent que la route suivante est saturée, limiter les départs vers cette liaison selon une règle validée. Une simple ligne de comptage ne suffit pas à prouver que l’aval est libre.</li><li><strong>Rester autonome.</strong> En cas de communication absente ou périmée, appliquer une stratégie locale de repli définie et testée.</li></ol><p class="pillar-objective"><strong>Objectif :</strong> réduire les arrêts successifs et la propagation des files entre carrefours, plutôt que vider une intersection au détriment de la suivante. Cette coordination est une extension à développer et à évaluer ; elle ne garantit pas une « vague verte » permanente.</p>';communicationPillar.querySelector('.mini-visual').before(details);
  }
  const picker=document.createElement('div');picker.className='theme-picker';
  const themeLabel=document.createElement('label');themeLabel.htmlFor='siteTheme';themeLabel.textContent='Thème';
  const themeSelect=document.createElement('select');themeSelect.id='siteTheme';themeSelect.setAttribute('aria-label','Couleur du site');themeSelect.innerHTML='<option value="red">Rouge / noir / blanc</option><option value="green">Vert / noir / blanc</option>';
  let savedTheme='red';try{savedTheme=localStorage.getItem('traffic-ai-theme')||'red'}catch{}
  themeSelect.value=savedTheme==='green'?'green':'red';document.documentElement.dataset.theme=themeSelect.value;
  themeSelect.addEventListener('change',()=>{document.documentElement.dataset.theme=themeSelect.value;try{localStorage.setItem('traffic-ai-theme',themeSelect.value)}catch{}});
  picker.append(themeLabel,themeSelect);document.querySelector('.nav').append(picker);
  function createProjectVideo(label,videoId='S48Ae4gvRLs'){
    const youtubeUrl=`https://youtu.be/${videoId}`;
    const anchor=document.createElement('a');anchor.href=youtubeUrl;anchor.target='_blank';anchor.rel='noopener noreferrer';anchor.className='project-video-cover';anchor.setAttribute('aria-label',label);
    const img=document.createElement('img');let thumbnailFallback=0;img.src=`https://i.ytimg.com/vi/${videoId}/maxresdefault.jpg`;img.alt=`Miniature de la vidéo ${label}`;img.onerror=()=>{if(thumbnailFallback===0){thumbnailFallback=1;img.src=`https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`}else{img.onerror=null;img.src='assets/demo-detection-poster.jpg'}};img.referrerPolicy='no-referrer';
    const play=document.createElement('span');play.className='thumbnail-play';play.textContent='▶';play.setAttribute('aria-hidden','true');
    const caption=document.createElement('span');caption.className='project-video-caption';caption.textContent=label+' · Regarder sur YouTube ↗';anchor.append(img,play,caption);return anchor;
  }
  const demonstrations=document.getElementById('demonstrations');
  const showcase=document.createElement('section');showcase.className='container project-showcase';showcase.setAttribute('aria-label','Présentation vidéo de Traffic AI');showcase.append(createProjectVideo('Découvrir Traffic AI en vidéo','9B49ziIgIeE'));demonstrations.before(showcase);
  const prototype=document.querySelector('[data-demo="detection"]');
  prototype.querySelector('.demo-media').replaceWith(createProjectVideo('VIDÉO ANNOTÉE / PROTOTYPE'));
  prototype.querySelector('.upload-label')?.remove();
  const installation=document.createElement('section');installation.className='container project-installation';installation.innerHTML='<div class="section-heading"><p class="kicker">DE LA CAMÉRA À LA DÉCISION</p><h2>Une intelligence locale.<br><span>Une infrastructure connectée.</span></h2><p class="subtle">Interface Traffic AI : configuration des modèles, visualisation des détections, gestion des zones et localisation des caméras.</p></div><img src="assets/traffic-ai-configuration-ui.png" alt="Interface du logiciel Traffic AI montrant l’analyse vidéo, les annotations, les zones et la carte de localisation de la caméra" loading="lazy">';demonstrations.after(installation);
  const cityNetwork=document.getElementById('coordVisual');
  if(cityNetwork){
    const nodes=Array.from({length:10},(_,i)=>({x:70+(i%5)*155,y:i<5?100:260,label:String.fromCharCode(65+i)}));
    const links=[];
    for(let i=0;i<10;i++){if(i%5<4)links.push([i,i+1]);if(i<5)links.push([i,i+5]);}
    const paths=links.map(([a,b])=>`M${nodes[a].x} ${nodes[a].y} L${nodes[b].x} ${nodes[b].y}`).join(' ');
    cityNetwork.querySelector('svg').innerHTML=`<path class="artery" d="${paths}"/><path class="data-stream" d="${paths}"/>`;
    cityNetwork.querySelectorAll('.intersection,.city-car').forEach(el=>el.remove());
    nodes.forEach((node,i)=>{
      const marker=document.createElement('span');marker.className='intersection';marker.style.left=`${node.x/760*100}%`;marker.style.top=`${node.y/360*100}%`;marker.innerHTML=`<i style="animation-delay:${i*.18}s"></i><b>${node.label}</b>`;marker.title=`Carrefour ${node.label}`;cityNetwork.append(marker);
    });
    const stream=cityNetwork.querySelector('svg');
    links.forEach(([a,b],i)=>{
      const circle=document.createElementNS('http://www.w3.org/2000/svg','circle');circle.setAttribute('r','4');circle.setAttribute('fill','#ffffff');circle.classList.add('network-packet');
      const motion=document.createElementNS('http://www.w3.org/2000/svg','animateMotion');motion.setAttribute('dur',`${3+i%3}s`);motion.setAttribute('repeatCount','indefinite');motion.setAttribute('begin',`${i*.23}s`);motion.setAttribute('path',`M${nodes[a].x} ${nodes[a].y} L${nodes[b].x} ${nodes[b].y}`);circle.append(motion);stream.append(circle);
    });
    cityNetwork.querySelector('.coord-caption').innerHTML='10 CARREFOURS CONNECTÉS <span>// VISUALISATION CONCEPTUELLE</span>';
  }
  const networkCard=document.querySelector('[data-demo="reseau"]');
  const networkSource=document.getElementById('coordVisual');
  if(networkCard && networkSource){
    const preview=networkSource.cloneNode(true);
    preview.id='coordDemoVisual';
    preview.querySelectorAll('[id]').forEach(el=>el.removeAttribute('id'));
    preview.setAttribute('aria-label','Animation conceptuelle des échanges entre les carrefours A, B et C');
    networkCard.querySelector('.demo-media').replaceWith(preview);
    networkCard.querySelector('.upload-label')?.remove();
    const jump=document.createElement('a');jump.className='text-link';jump.href='#coordination';jump.textContent='Explorer les modes →';networkCard.querySelector('.demo-info').append(jump);
    document.querySelectorAll('[data-coord]').forEach(button=>button.addEventListener('click',()=>{
      preview.dataset.mode=networkSource.dataset.mode;
      preview.querySelector('.coord-live').innerHTML=networkSource.querySelector('.coord-live').innerHTML;
      preview.querySelectorAll('[id]').forEach(el=>el.removeAttribute('id'));
    }));
  }
  const dataset='https://platform.ultralytics.com/kennedy-kitoko/datasets/robot-roulage-ai';
  const model='https://huggingface.co/kennedy-kitoko/Traffic-AI';
  const collection='https://www.dropbox.com/scl/fo/3jzs6yoxb89zm7kwg2mc9/AGi-3CQn8N_cFizLUTwWWkw/Screenshot%202026-11-14%20122906%20Kennedy%20Kitoko.png?rlkey=eb80wpzqbpo61r37irf12s1gw&dl=0';
  const resources=document.createElement('div');resources.className='traffic-resources';
  for(const [text,url] of [['Dataset ROBOT-ROULAGE-AI ↗',dataset],['Modèle décisionnel Traffic AI ↗',model],['Collection et ressources Dropbox ↗',collection]]){const a=document.createElement('a');a.textContent=text;a.href=url;a.target='_blank';a.rel='noopener noreferrer';resources.append(a)}
  document.querySelector('.enrich-card').after(resources);
  const vision=document.querySelector('.pillar');
  const gallery=document.createElement('div');gallery.className='observer-videos';
  for(const [index,id] of ['tPrYhx2VzUU','Xa3Bjg3r0f0','UkDPWF2FybI'].entries()){
    const item=document.createElement('div');item.className='observer-video';
    const frame=document.createElement('a');frame.className='youtube-thumbnail';frame.href=`https://youtu.be/${id}`;frame.target='_blank';frame.rel='noopener noreferrer';frame.setAttribute('aria-label',`Lire la démonstration ${index+1} sur YouTube`);
    const thumbnail=document.createElement('img');thumbnail.src=`https://i.ytimg.com/vi/${id}/hqdefault.jpg`;thumbnail.alt=`Aperçu de la démonstration Traffic AI ${index+1}`;thumbnail.loading='lazy';
    const play=document.createElement('span');play.className='thumbnail-play';play.textContent='▶';play.setAttribute('aria-hidden','true');frame.append(thumbnail,play);
    const link=document.createElement('a');link.href=`https://youtu.be/${id}`;link.target='_blank';link.rel='noopener noreferrer';link.textContent=`Démonstration ${index+1} · Voir sur YouTube ↗`;
    item.append(frame,link);gallery.append(item);
  }
  vision.querySelector('.mini-visual').replaceWith(gallery);
  const prototypeFlag=document.querySelector('[data-demo="detection"] .demo-flag');if(prototypeFlag)prototypeFlag.textContent='VIDÉO ANNOTÉE / PROTOTYPE';
  document.querySelector('#problem-title').innerHTML='Des carrefours isolés.<br><span>Des embouteillages qui se propagent.</span>';
  document.querySelectorAll('.photo-story .story-text p')[1].textContent='Un équipement limité à un programme répétitif peut reproduire le fonctionnement d’un feu classique, même sous la forme d’un robot. Sans observation exploitable de la route et sans échange entre intersections, il ne peut pas adapter ses décisions à l’état du réseau. Ces capacités doivent être vérifiées pour chaque robot installé : nous ne présumons pas que tous les équipements existants sont identiques.';
  document.querySelector('.model-summary h3').textContent='Deux intelligences complémentaires.';
  document.querySelector('.model-summary p').textContent='ROBOT-ROULAGE-AI est notre base de données et notre travail de perception : détecter, suivre et mesurer les usagers. Traffic AI est le décideur : il classe les phases à partir des mesures structurées. Le protocole contrôle les durées et les transitions. La coordination entre carrefours constitue une extension à valider.';
  const protocol=document.createElement('div');protocol.className='traffic-protocol';protocol.innerHTML='<strong>Traffic AI — Contrôle adaptatif par intelligence artificielle et coordination des feux à l’échelle de la ville pour optimiser la circulation urbaine.</strong><p>Observer toutes les 5 secondes. Respecter un vert minimum de 15 secondes et un plafond continu de 60 secondes dans la configuration expérimentale. Prolonger la phase sans remettre le compteur à zéro, ou engager une transition jaune de 5 secondes. Les décisions de l’IA restent encadrées par le Traffic Protocol.</p><p>Lorsqu’un carrefour libère un groupe de véhicules, son voisin reçoit une annonce d’arrivées. Les lignes d’approche confirment les flux ; la capacité aval doit être vérifiée pour éviter de déplacer la congestion. Cette coordination est un objectif de développement, pas une performance déjà démontrée.</p>';document.querySelector('.architecture').after(protocol);
  document.querySelector('#videoDialog p').textContent='La première vidéo présente un traitement annoté du prototype. La seconde est une animation conceptuelle. Elles ne constituent pas une mesure de réduction des embouteillages.';
})();

