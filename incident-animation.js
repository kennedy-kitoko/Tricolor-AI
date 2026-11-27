(() => {
  const section = document.querySelector('.incident-demo');
  const toggle = document.getElementById('incidentToggle');
  if (!section || !toggle) return;

  const stages = [
    { id: 'approach', seconds: 4, heading: 'La caméra observe le trafic.', status: 'Véhicule en approche · suivi actif', label: 'VÉHICULE EN APPROCHE' },
    { id: 'wait', seconds: 6, heading: 'Arrêt observé. Vérification en cours.', status: 'Véhicule immobile · temporisation avant alerte', label: 'IMMOBILE · CONFIRMATION EN COURS' },
    { id: 'detect', seconds: 4, heading: 'Arrêt confirmé. Le centre est alerté.', status: 'Clip conservé · position de la voie identifiée', label: 'IMMOBILITÉ CONFIRMÉE' },
    { id: 'close', seconds: 4, heading: 'Le système signale la voie.', status: 'Demande de fermeture transmise (simulation)', label: 'ALERTE · VOIE 2' },
    { id: 'dispatch', seconds: 4, heading: 'Une équipe reçoit la localisation.', status: 'Voie 2 · position partagée à la patrouille', label: 'INTERVENTION DEMANDÉE' },
    { id: 'history', seconds: 2, heading: 'L’événement enrichit l’historique.', status: 'Incident enregistré pour analyse ultérieure', label: 'ÉVÉNEMENT ARCHIVÉ' },
  ];
  const status = section.querySelector('.incident-status');
  const delay = section.querySelector('.incident-delay');
  const heading = section.querySelector('.incident-heading');
  const vehicleLabel = section.querySelector('.vehicle-state-label');
  const caption = section.querySelector('.incident-caption-detect');
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  let index = 0;
  let stageElapsed = 0;
  let timer = null;

  function showStage(nextIndex) {
    index = nextIndex % stages.length;
    stageElapsed = 0;
    const stage = stages[index];
    section.dataset.stage = stage.id;
    status.textContent = stage.status;
    heading.textContent = stage.heading;
    vehicleLabel.textContent = stage.label;
    if (caption) caption.textContent = stage.id === 'approach'
      ? 'Caméra médiane · véhicule suivi en approche'
      : 'Véhicule immobilisé · temporisation avant alerte';
    if (stage.id === 'approach') delay.textContent = '6 s · seuil d’alerte';
    else if (stage.id === 'wait') delay.textContent = '6 s · vérification';
    else delay.textContent = '6 s · arrêt confirmé';
  }

  function tick() {
    stageElapsed += 1;
    if (stages[index].id === 'wait') {
      delay.textContent = `${Math.max(0, stages[index].seconds - stageElapsed)} s · vérification`;
    }
    if (stageElapsed >= stages[index].seconds) showStage(index + 1);
  }

  if (reducedMotion) {
    showStage(stages.length - 1);
    toggle.disabled = true;
    toggle.textContent = 'Animation réduite selon vos réglages';
    return;
  }

  showStage(0);
  timer = window.setInterval(tick, 1000);
  toggle.addEventListener('click', () => {
    const paused = section.classList.toggle('is-paused');
    toggle.setAttribute('aria-pressed', String(paused));
    toggle.textContent = paused ? 'Reprendre l’animation' : 'Mettre l’animation en pause';
    if (paused && timer !== null) {
      window.clearInterval(timer);
      timer = null;
    } else if (!paused && timer === null) {
      timer = window.setInterval(tick, 1000);
    }
  });
})();
