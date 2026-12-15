(() => {
  const section=document.createElement('section');section.className='section adaptive-scenarios';
  section.innerHTML=`<div class="container"><p class="kicker">COMPRENDRE LA DÉCISION</p><div class="section-heading"><h2>Un carrefour.<br><span>Plusieurs situations, des décisions adaptées.</span></h2><p class="subtle">Animation conceptuelle à temps accéléré. Les véhicules, les files et les décisions sont illustratifs.</p></div><div class="scenario-tabs" role="group" aria-label="Scénario de circulation"></div><div class="scenario-layout"><svg class="scenario-road" viewBox="0 0 1000 600" role="img" aria-label="Carrefour vu du dessus avec mouvements et véhicules animés"><rect width="1000" height="600" fill="#171717"/><g fill="#292929" stroke="#ffffff" stroke-opacity=".12"><path d="M0 0H420V170Q420 220 370 220H0Z"/><path d="M580 0H1000V220H630Q580 220 580 170Z"/><path d="M0 380H370Q420 380 420 430V600H0Z"/><path d="M630 380H1000V600H580V430Q580 380 630 380Z"/></g><g stroke="#fff" stroke-opacity=".25" stroke-width="2" stroke-dasharray="15 16"><path d="M0 300H400M600 300H1000M500 0V200M500 400V600"/></g><g stroke="#fff" stroke-opacity=".3" stroke-width="5"><path d="M390 230V290M610 310V370M430 390H490M510 210H570"/></g><g class="scenario-trajectories" fill="none" stroke-width="3"><path id="demo-east-west" d="M0 270H1000"/><path id="demo-west-east" d="M1000 330H0"/><path id="demo-north-south" d="M530 600V0"/><path id="demo-south-north" d="M470 0V600"/></g><g class="scenario-cars"></g><g class="scenario-queue"></g><g class="scenario-signals"><circle cx="390" cy="205" r="10"/><circle cx="610" cy="395" r="10"/><circle cx="405" cy="395" r="10"/><circle cx="595" cy="205" r="10"/></g><text x="500" y="35" text-anchor="middle" fill="#fff" font-size="15">NORD</text><text x="500" y="580" text-anchor="middle" fill="#fff" font-size="15">SUD</text></svg><div class="scenario-explanation" aria-live="polite"><p class="kicker scenario-label"></p><h3 class="scenario-title"></h3><p class="scenario-description"></p><p class="scenario-rule"></p><button type="button" class="btn btn-outline scenario-pause">Mettre en pause</button></div></div></div>`;
  document.getElementById('coordination').before(section);
  const protocolSection=document.getElementById('traffic-protocol');
  if(protocolSection){
    const content=protocolSection.querySelector('.container');
    const integrated=document.createElement('div');integrated.className='integrated-protocol';
    while(content.firstChild)integrated.append(content.firstChild);
    section.querySelector('.container').append(integrated);protocolSection.remove();
  }
  const phasePanel=document.createElement('div');phasePanel.className='phase-panel';phasePanel.innerHTML='<p class="kicker">CHOIX DES MOUVEMENTS / QUATRE PHASES</p><h3>Choisir les mouvements servis</h3><p><strong>ETWT</strong> : est–ouest tout droit · <strong>NTST</strong> : nord–sud tout droit · <strong>ELWL</strong> : est–ouest tourne-à-gauche · <strong>NLSL</strong> : nord–sud tourne-à-gauche. Les virages à droite ne constituent pas une phase séparée dans ce modèle ; leur fonctionnement dépend du plan de feux local vérifié.</p><div class="phase-options" role="group" aria-label="Choisir une phase"></div><p class="phase-current" aria-live="polite"></p>';
  const cases=[
    {name:'File dominante',title:'Servir la demande la plus forte',desc:'La file est plus importante à l’ouest. Après le vert minimum, le décideur peut proposer la phase est–ouest si son avantage justifie le changement.',rule:'Vert minimum : 15 s. Réexamen toutes les 5 s. Une préférence faible ne suffit pas à déclencher un basculement.',axis:'ew',count:8},
    {name:'Attente élevée',title:'Priorité à une demande retardée',desc:'Une file nord–sud est présente avec une attente moyenne d’au moins 60 secondes. Après le minimum de vert actuel, le protocole peut imposer son service.',rule:'La priorité repose sur l’attente moyenne et une file présente ; elle ne garantit pas un service individuel avant 60 secondes.',axis:'ns',count:6},
    {name:'Groupe en approche',title:'Préparer les arrivées du voisin',desc:'Le carrefour amont annonce un groupe de véhicules venant de l’ouest. L’intersection considère sa fenêtre d’arrivée pour préparer ou prolonger une phase compatible.',rule:'Option de coordination à valider : les arrivées annoncées ne suppriment ni les priorités concurrentes ni le plafond de 60 s.',axis:'ew',count:3},
    {name:'Aval saturé',title:'Éviter de déplacer le blocage',desc:'Une mesure aval indique une sortie est saturée. Dans cette variante, le mouvement vers cette sortie est retenu ; une direction compatible dont la sortie est disponible peut être servie.',rule:'Cette option exige une cartographie et des mesures aval fiables. Elle ne faisait pas partie des expériences compactes du protocole de référence.',axis:'ns',count:9}
  ];
  const svg=section.querySelector('svg'),cars=section.querySelector('.scenario-cars'),queue=section.querySelector('.scenario-queue');
  const ns='http://www.w3.org/2000/svg';let paused=matchMedia('(prefers-reduced-motion: reduce)').matches;
  const phaseDefinitions=[
    {id:'ETWT',label:'Est–ouest · tout droit',detail:'Mouvements tout droit vers l’est et vers l’ouest.',paths:['M-30 326H1030','M1030 266H-30']},
    {id:'NTST',label:'Nord–sud · tout droit',detail:'Mouvements tout droit vers le nord et vers le sud.',paths:['M526 630V-30','M466 -30V630']},
    {id:'ELWL',label:'Est–ouest · tourne-à-gauche',detail:'Véhicules vers l’est tournant vers le nord ; véhicules vers l’ouest tournant vers le sud.',paths:['M-30 326H390C450 326 526 250 526 190V-30','M1030 266H610C550 266 466 350 466 410V630']},
    {id:'NLSL',label:'Nord–sud · tourne-à-gauche',detail:'Véhicules vers le nord tournant vers l’ouest ; véhicules vers le sud tournant vers l’est.',paths:['M526 630V420C526 355 435 266 370 266H-30','M466 -30V180C466 245 557 326 622 326H1030']}
  ];
  function selectPhase(phase){
    phasePanel.querySelectorAll('.phase-options button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.phase===phase.id)));
    phasePanel.querySelector('.phase-current').textContent=phase.id+' — '+phase.detail;
    section.querySelector('.scenario-label').textContent='PHASE '+phase.id;
    section.querySelector('.scenario-title').textContent=phase.label;
    section.querySelector('.scenario-description').textContent=phase.detail;
    section.querySelector('.scenario-rule').textContent='Sélection pédagogique : les mouvements affichés illustrent une phase. En contrôle adaptatif, le protocole valide les conflits, les durées et les transitions avant son application.';
    section.querySelectorAll('.scenario-tabs button').forEach(b=>{b.classList.remove('active');b.setAttribute('aria-pressed','false')});
    queue.replaceChildren();cars.replaceChildren();
    const trajectories=section.querySelector('.scenario-trajectories');trajectories.replaceChildren();
    phase.paths.forEach((path,i)=>{const p=document.createElementNS(ns,'path');p.setAttribute('d',path);p.style.stroke='var(--accent)';trajectories.append(p);
      for(let j=0;j<7;j++){const car=document.createElementNS(ns,'rect');car.setAttribute('width','16');car.setAttribute('height','9');car.setAttribute('x','-8');car.setAttribute('y','-4.5');car.setAttribute('rx','3');car.setAttribute('fill','#fff');const motion=document.createElementNS(ns,'animateMotion');motion.setAttribute('path',path);motion.setAttribute('rotate','auto');motion.setAttribute('dur','10s');motion.setAttribute('begin',String(-j*1.4-i*.5)+'s');motion.setAttribute('repeatCount','indefinite');car.append(motion);cars.append(car)}
    });
    section.querySelectorAll('.scenario-signals circle').forEach((c,i)=>{const active=phase.id==='ETWT'||phase.id==='ELWL'?i<2:i>=2;c.style.fill=active?'var(--accent)':'#fff';c.style.opacity=active?'1':'.25'});
    if(paused)svg.pauseAnimations();else svg.unpauseAnimations();
  }
  phaseDefinitions.forEach(phase=>{const button=document.createElement('button');button.type='button';button.dataset.phase=phase.id;button.setAttribute('aria-pressed','false');button.innerHTML=`<strong>${phase.id}</strong><span>${phase.label}</span>`;button.addEventListener('click',()=>selectPhase(phase));phasePanel.querySelector('.phase-options').append(button)});
  const ruleAnimations=[
    ['Vert minimum','0 s → 10 s → 15 s','Maintien obligatoire jusqu’à 15 secondes de vert.','hold'],
    ['Contrôle périodique','15 s → 20 s → 25 s','Une observation toutes les cinq secondes ; observer ne signifie pas changer de phase.','ticks'],
    ['Prolongation','25 s → 30 s → 35 s','Le vert continue et son compteur ne repart jamais à zéro.','extend'],
    ['Vert maximum','50 s → 55 s → 60 s','La prolongation devient interdite au plafond de vert continu.','cap'],
    ['Transition jaune','Vert actuel → jaune 5 s → nouveau vert','La transition précède le service de la nouvelle phase.','yellow'],
    ['Priorité contre la famine','File présente + attente moyenne ≥ 60 s','Après le vert minimum, le mouvement concurrent retardé peut devenir prioritaire.','priority'],
    ['Masque des phases','4 propositions → filtre → phases admissibles','Les options interdites reçoivent zéro probabilité avant renormalisation.','mask'],
    ['Hystérésis','0,42 / 0,48 : maintien · 0,42 / 0,60 : changement possible','La marge de probabilité de 0,10 s’applique aux changements non obligatoires.','hysteresis'],
    ['Inférence sur événement','Demande compétitive → maintien · événement → appel','Option : appeler le modèle lorsque la demande le justifie. Les règles obligatoires restent prioritaires.','event']
  ];
  const ruleDemo=document.createElement('div');ruleDemo.className='protocol-animations';ruleDemo.innerHTML='<p class="kicker">ANIMER LE TRAFFIC PROTOCOL</p><h3>Explorer chaque règle</h3><div class="rule-tabs" role="group" aria-label="Règle à illustrer"></div><div class="rule-animation" data-rule="hold"><div class="rule-stage"><div class="rule-lane"><span class="rule-vehicle"></span><span class="rule-stop"></span></div><div class="rule-lights"><i></i><i></i><i></i></div><div class="rule-progress"><span></span></div><div class="rule-options"><span>ETWT</span><span>NTST</span><span>ELWL</span><span>NLSL</span></div><span class="rule-event">ÉVÉNEMENT → INFÉRENCE</span></div><h4 class="rule-sequence"></h4><p class="rule-caption"></p><small>Illustration en boucle à temps accéléré : aucune commande réelle de feux.</small><button class="btn btn-outline rule-pause" type="button">Mettre en pause</button></div>';
  const intersectionConsole=document.querySelector('.intersection-console');
  const protocol = section.querySelector('.integrated-protocol');
  if (protocol && protocolSection.hasAttribute('data-phase-controls-first')) {
    protocol.prepend(phasePanel);
    if (!protocolSection.hasAttribute('data-hide-rule-animation')) protocol.append(ruleDemo);
  }
  else if(intersectionConsole)intersectionConsole.after(phasePanel,ruleDemo);
  else{section.querySelector('.scenario-layout').after(phasePanel);phasePanel.after(ruleDemo)}
  ruleAnimations.forEach(([name,sequence,caption,mode],i)=>{const button=document.createElement('button');button.type='button';button.textContent=name;button.setAttribute('aria-pressed',String(i===0));button.addEventListener('click',()=>{ruleDemo.querySelectorAll('.rule-tabs button').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));const stage=ruleDemo.querySelector('.rule-animation');stage.dataset.rule=mode;ruleDemo.querySelector('.rule-sequence').textContent=sequence;ruleDemo.querySelector('.rule-caption').textContent=caption});ruleDemo.querySelector('.rule-tabs').append(button)});
  ruleDemo.querySelector('.rule-sequence').textContent=ruleAnimations[0][1];ruleDemo.querySelector('.rule-caption').textContent=ruleAnimations[0][2];
  ruleDemo.querySelector('.rule-pause').addEventListener('click',event=>{const stopped=ruleDemo.classList.toggle('is-paused');event.target.textContent=stopped?'Reprendre l’animation':'Mettre en pause'});
  function show(index){const item=cases[index];section.querySelector('.scenario-label').textContent=`SCÉNARIO 0${index+1}`;section.querySelector('.scenario-title').textContent=item.title;section.querySelector('.scenario-description').textContent=item.desc;section.querySelector('.scenario-rule').textContent=item.rule;section.querySelectorAll('.scenario-tabs button').forEach((b,i)=>{b.classList.toggle('active',i===index);b.setAttribute('aria-pressed',String(i===index))});cars.replaceChildren();queue.replaceChildren();section.querySelectorAll('.scenario-trajectories path').forEach((p,i)=>{p.style.stroke=(item.axis==='ew'?i<2:i>=2)?'var(--accent)':'transparent'});
    for(let i=0;i<14;i++){const axis=item.axis==='ew';const r=document.createElementNS(ns,'rect');r.setAttribute('width',axis?'15':'9');r.setAttribute('height',axis?'9':'15');r.setAttribute('rx','3');r.setAttribute('fill','#fff');const m=document.createElementNS(ns,'animateMotion');m.setAttribute('path',axis?(i%2?'M1000 326H-30':'M-30 266H1000'):(i%2?'M466 -30V630':'M526 630V-30'));m.setAttribute('dur',index===2?'7s':'10s');m.setAttribute('begin',`${-i*.9}s`);m.setAttribute('repeatCount','indefinite');r.append(m);cars.append(r)}
    for(let i=0;i<item.count;i++){const r=document.createElementNS(ns,'rect');r.setAttribute('x',String(index===3?650+(i%7)*27:450));r.setAttribute('y',String(index===3?260+Math.floor(i/7)*20:150-i*19));r.setAttribute('width','12');r.setAttribute('height','9');r.setAttribute('rx','2');r.setAttribute('fill','var(--accent)');queue.append(r)}
    section.querySelectorAll('.scenario-signals circle').forEach((c,i)=>{c.style.fill=(item.axis==='ew'?i<2:i>=2)?'var(--accent)':'#fff';c.style.opacity=(item.axis==='ew'?i<2:i>=2)?'1':'.25'});if(paused)svg.pauseAnimations();else svg.unpauseAnimations();}
  cases.forEach((item,i)=>{const b=document.createElement('button');b.type='button';b.textContent=item.name;b.addEventListener('click',()=>{
    section.querySelector('.scenario-trajectories').innerHTML='<path d="M0 270H1000"/><path d="M1000 330H0"/><path d="M530 600V0"/><path d="M470 0V600"/>';
    phasePanel.querySelectorAll('.phase-options button').forEach(button=>button.setAttribute('aria-pressed','false'));
    phasePanel.querySelector('.phase-current').textContent='';show(i);
  });section.querySelector('.scenario-tabs').append(b)});
  const pause=section.querySelector('.scenario-pause');function updatePause(){pause.textContent=paused?'Reprendre l’animation':'Mettre en pause'}pause.addEventListener('click',()=>{paused=!paused;if(paused)svg.pauseAnimations();else svg.unpauseAnimations();updatePause()});show(0);updatePause();
})();
