'use strict';

// In-page navigation and focus-safe mobile menu.
const menuToggle = document.getElementById('menuToggle');
const mainNav = document.getElementById('mainNav');
menuToggle?.addEventListener('click', () => {
  const expanded = menuToggle.getAttribute('aria-expanded') === 'true';
  menuToggle.setAttribute('aria-expanded', String(!expanded));
  mainNav.classList.toggle('open', !expanded);
  menuToggle.setAttribute('aria-label', expanded ? 'Ouvrir le menu' : 'Fermer le menu');
});
mainNav?.querySelectorAll('a').forEach(link => link.addEventListener('click', () => {
  mainNav.classList.remove('open');
  menuToggle.setAttribute('aria-expanded', 'false');
}));

// Gentle reveal animation; content remains accessible with JS disabled.
if ('IntersectionObserver' in window && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const elements = document.querySelectorAll('.section-heading,.pillar,.photo-story,.stats-grid,.model-bench,.model-summary,.enrich-card,.vision-grid,.architecture');
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (entry.isIntersecting) {
        entry.target.classList.add('visible');
        observer.unobserve(entry.target);
      }
    }
  }, { threshold: .07, rootMargin: '0px 0px 45px 0px' });
  elements.forEach(el => {el.classList.add('reveal');observer.observe(el)});
}

// Model switcher: metrics are previously reported validation values, not live results.
const models = {
  nano: {
    title: 'traffic-r1-clone-bon',
    description: 'YOLO26n · variante légère pour traitement embarqué',
    map50: '76,2 %', map: '56,4 %', precision: '70,4 %', recall: '77,6 %',
    note: 'Performances communiquées pour traffic-r1-clone-bon sur une version antérieure du dataset.'
  },
  small: {
    title: 'TRAFFIC AI Clone',
    description: 'YOLO26s · variante de comparaison axée sur la qualité globale',
    map50: '78,7 %', map: '58,8 %', precision: '71,7 %', recall: '72,6 %',
    note: 'Performances communiquées pour TRAFFIC AI Clone sur une version antérieure du dataset.'
  }
};
const metrics = {
  title: document.getElementById('activeModelTitle'),desc: document.getElementById('activeModelDesc'),
  map50: document.getElementById('metricMap50'),map: document.getElementById('metricMap'),
  precision: document.getElementById('metricPrecision'),recall: document.getElementById('metricRecall'),
  note: document.getElementById('modelNote')
};
function updateModel(name) {
  const model = models[name]; if (!model) return;
  metrics.title.textContent = model.title; metrics.desc.textContent = model.description;
  ['map50','map','precision','recall','note'].forEach(key => {metrics[key].textContent = model[key]});
  document.querySelectorAll('[data-model]').forEach(button => button.setAttribute('aria-selected', String(button.dataset.model === name)));
}
document.querySelectorAll('[data-model]').forEach(btn => btn.addEventListener('click', () => updateModel(btn.dataset.model)));

// Interactive schematic: no invented traffic metrics. This only visualizes links and modes.
const visual = document.getElementById('coordVisual');
const coordLive = document.getElementById('coordLive');
const coordExplanation = document.getElementById('coordExplanation');
const modes = {
  full: ['COORDINATION COMPLÈTE','Les intersections échangent leur état et anticipent les arrivées pour limiter la propagation des files.'],
  semi: ['COORDINATION PARTIELLE','Seule une partie des carrefours partage les informations ; les autres restent autonomes.'],
  solo: ['INTERSECTIONS ISOLÉES','Les carrefours fonctionnent indépendamment, sans anticiper les flux provenant du réseau voisin.']
};
document.querySelectorAll('[data-coord]').forEach(btn => btn.addEventListener('click', () => {
  const m = btn.dataset.coord;
  if (!modes[m]) return;
  visual.dataset.mode = m;coordLive.textContent = modes[m][0];coordExplanation.textContent = modes[m][1];
  document.querySelectorAll('[data-coord]').forEach(b => b.classList.toggle('active', b.dataset.coord === m));
}));

// Two actual illustrative MP4 clips provided with the site. Users may preview local videos
// in their browser without uploading those files anywhere (object URLs are session only).
const videoDialog = document.getElementById('videoDialog');
const dialogVideo = document.getElementById('dialogVideo');
const dialogTitle = document.getElementById('dialogTitle');
const dialogSubtitle = document.getElementById('dialogSubtitle');
const videoEls = { detection: document.getElementById('videoDetection'), reseau: document.getElementById('videoReseau') };
const videoLabels = {
  detection: ['Détection et analyse du trafic','Images annotées · visualisation illustrative'],
  reseau: ['Coordination des intersections','Simulation conceptuelle · projet en développement']
};
const objectUrls = {};
function openVideo(type) {
  const clip = videoEls[type];
  if (!clip || typeof videoDialog.showModal !== 'function') return;
  dialogVideo.src = clip.currentSrc || clip.src;
  dialogTitle.textContent = videoLabels[type][0];
  dialogSubtitle.textContent = videoLabels[type][1];
  videoDialog.showModal();
  dialogVideo.play().catch(() => {});
}
document.querySelectorAll('[data-open-video]').forEach(button => button.addEventListener('click', () => openVideo(button.dataset.openVideo)));
const closeDialog = () => { dialogVideo.pause();dialogVideo.removeAttribute('src');dialogVideo.load();videoDialog.close() };
document.getElementById('closeDialog')?.addEventListener('click', closeDialog);
videoDialog?.addEventListener('click', e => {if (e.target === videoDialog) closeDialog()});
videoDialog?.addEventListener('close', () => {dialogVideo.pause()});
document.querySelectorAll('[data-upload-video]').forEach(input => input.addEventListener('change', e => {
  const type = e.currentTarget.dataset.uploadVideo;
  const file = e.currentTarget.files?.[0];
  if (!file) return;
  if (!file.type.startsWith('video/')) { window.alert('Choisissez un fichier vidéo valide.');return; }
  if (objectUrls[type]) URL.revokeObjectURL(objectUrls[type]);
  objectUrls[type] = URL.createObjectURL(file);
  videoEls[type].src = objectUrls[type];videoEls[type].load();
  videoLabels[type][1] = 'Fichier local · ' + file.name;
  openVideo(type);
}));
window.addEventListener('pagehide', () => Object.values(objectUrls).forEach(url => URL.revokeObjectURL(url)));

// Start the preview clips only while in view, muted, with reduced motion respected.
if ('IntersectionObserver' in window && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
  const videoObserver = new IntersectionObserver(entries => {
    entries.forEach(({target,isIntersecting}) => {
      if (isIntersecting) target.play().catch(() => {});
      else target.pause();
    });
  }, {threshold:.28});
  Object.values(videoEls).filter(Boolean).forEach(el => {el.muted=true;videoObserver.observe(el)});
}

const cityHeroVideo = document.getElementById('city-hero-video');
const cityHeroToggle = document.getElementById('city-hero-toggle');
if (cityHeroVideo && cityHeroToggle) {
  function setCityHeroPlaying(playing) {
    if (playing) cityHeroVideo.src = cityHeroVideo.dataset.src;
    else cityHeroVideo.removeAttribute('src');
    cityHeroToggle.textContent = playing ? 'Arrêter la vidéo de fond' : 'Lire la vidéo de fond';
  }
  cityHeroToggle.hidden = false;
  cityHeroToggle.addEventListener('click', () => setCityHeroPlaying(!cityHeroVideo.hasAttribute('src')));
  setCityHeroPlaying(!cityHeroVideo.hasAttribute('data-poster-first') && !window.matchMedia('(prefers-reduced-motion: reduce)').matches);
}
