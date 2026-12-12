const mapNode = document.querySelector('#map');
const statusNode = document.querySelector('#status');
const list = document.querySelector('#cameras');
const heat = document.querySelector('#heat');
const markers = new Map();
const labels = {
  stop: 'Véhicule immobilisé', warning: 'Zone interdite', 'zone-approach': 'Approche d’une zone interdite',
  wrong_way: 'Contresens', wait: 'Attente maximale atteinte', slowdown: 'Ralentissement persistant',
  'capacity-frame': 'Seuil de congestion atteint', 'capacity-zone': 'Zone nommée saturée',
  'capacity-parking': 'Parking complet'
};
let map, selected, popup, rows = new Map();
let satelliteData, lastCountry;
const countryFilter = document.querySelector("#satellite-country");
trafficCountry.populate(countryFilter, ["AO", "GA", "TG", "CD", "CG"]);
trafficCountry.bind(countryFilter, () => { if (satelliteData) renderCountry(); });

function renderCountry() {
  const all = satelliteData.cameras || [];
  trafficCountry.populate(countryFilter, all.map(camera => camera.country));
  const country = countryFilter.value;
  trafficCountry.roomLink(document.querySelector('header a[href^="/room"]'), country);
  const cameras = country ? all.filter(camera => camera.country === country) : all;
  render({...satelliteData, cameras, allCameras: all});
  if (country !== lastCountry && country && cameras.length) {
    const bounds = new mapboxgl.LngLatBounds();
    for (const camera of cameras) bounds.extend([camera.longitude, camera.latitude]);
    map.fitBounds(bounds, {padding: 80, maxZoom: 9});
  }
  lastCountry = country;
}
const cameraName = camera => camera.name || 'Caméra';
const api = feed => feed?.analysis_id ? '/api/analyses/' + encodeURIComponent(feed.analysis_id) : '/api';
function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function icon(kind) {
  const image = element('img');
  image.alt = '';
  const file = window.trafficCameraAlerts.iconFile(kind);
  image.src = '/web/icons/' + file + '.png';
  return image;
}
function describe(data, camera) {
  const candidate = window.trafficCameraAlerts.feedForCamera(camera, data);
  const fallback = Math.max(1, Number(data.camera_vehicle_threshold) || 20);
  const state = window.trafficCameraAlerts.cameraState(camera, candidate, fallback);
  const feed = state.level === 'unknown' ? null : candidate;
  const threshold = Number(feed?.camera_vehicle_threshold) || Number(camera.camera_vehicle_threshold) || fallback;
  const incidents = (feed?.incidents || []).filter(event => Object.hasOwn(labels, event.kind));
  const badges = [...(state.incidents || [])];
  for (const kind of new Set(incidents.map(event => event.kind))) {
    if (!badges.some(([key]) => key === kind)) badges.push([kind, labels[kind], incidents.filter(event => event.kind === kind).length]);
  }
  const color = ({alert:'#ff1824', congested:'#ff1824', warning:'#ffd43b', normal:'#72f000', unknown:'#66736a'})[badges.length ? 'alert' : state.level];
  const ratio = state.vehicles === null ? null : state.vehicles / threshold;
  return {camera, feed, vehicles:state.vehicles, threshold, badges, ratio, color};
}
function renderPopup(entry) {
  const root = popup.getElement().querySelector('.camera-detail');
  const {camera, feed, threshold} = entry;
  const html = window.trafficCameraPopup.popup(camera, feed, threshold);
  if (html === root.renderedContent) return;
  root.renderedContent = html;
  const template = document.createElement('template');
  template.innerHTML = html;
  const current = root.querySelector('[data-preview-url]');
  const replacement = template.content.querySelector('[data-preview-url]');
  if (current && replacement && current.dataset.previewUrl === replacement.dataset.previewUrl) {
    replacement.replaceWith(current);
  }
  const scroll = root.querySelector('.map-incident-list')?.scrollTop || 0;
  root.replaceChildren(template.content);
  const alerts = root.querySelector('.map-incident-list');
  if (alerts) alerts.scrollTop = scroll;
  window.trafficCameraPopup.startPopupPreview(popup);
}
function openCamera(id) {
  const entry = rows.get(id);
  if (!entry) return;
  popup?.remove();
  const panel = element('div', null, 'camera-detail');
  panel.addEventListener('click', async event => {
    const edit = event.target.closest('[data-edit-camera]');
    if (edit) {
      location.href = '/camera-map?edit=' + encodeURIComponent(edit.dataset.editCamera);
      return;
    }
    const remove = event.target.closest('[data-delete-camera]');
    if (!remove || !window.trafficLanguage.confirm('Supprimer cette caméra enregistrée de la carte ?')) return;
    remove.disabled = true;
    try {
      const response = await fetch('/api/cameras?id=' + encodeURIComponent(remove.dataset.deleteCamera), {method:'DELETE'});
      if (!response.ok) throw new Error('Suppression impossible.');
      popup?.remove();
      await loadCameras();
    } catch (error) {
      statusNode.textContent = error.message;
    } finally {
      remove.disabled = false;
    }
  });
  selected = id;
  popup = new mapboxgl.Popup({offset:36, maxWidth:'none', closeOnClick:false})
    .setLngLat([entry.camera.longitude, entry.camera.latitude]).setDOMContent(panel).addTo(map);
  popup.on('close', () => { selected = null; });
  renderPopup(entry);
}
const featureCollection = features => ({type:'FeatureCollection', features});
let latestCongestion = featureCollection([]);
function render(data) {
  const next = new Map();
  const points = [];
  for (const camera of data.cameras || []) {
    if (camera.id == null || camera.longitude == null || camera.latitude == null) continue;
    const coordinates = [Number(camera.longitude), Number(camera.latitude)];
    if (!coordinates.every(Number.isFinite) || Math.abs(coordinates[0]) > 180 || Math.abs(coordinates[1]) > 90) continue;
    const id = String(camera.id);
    const entry = describe(data, camera);
    next.set(id, entry);
    let record = markers.get(id);
    if (!record) {
      const pin = element('button', null, 'pin');
      pin.type = 'button';
      pin.addEventListener('click', () => openCamera(id));
      const row = element('button', null, 'camera-row');
      row.type = 'button';
      row.addEventListener('click', () => {
        const {camera} = rows.get(id);
        map.flyTo({center:[camera.longitude,camera.latitude], zoom:Math.max(map.getZoom(), 15)});
        openCamera(id);
      });
      list.append(row);
      record = {pin, row, marker:new mapboxgl.Marker({element:pin, anchor:'bottom'}).setLngLat(coordinates).addTo(map)};
      markers.set(id, record);
    }
    record.marker.setLngLat(coordinates);
    record.pin.title = cameraName(camera);
    record.pin.setAttribute('aria-label', cameraName(camera));
    const signature = JSON.stringify([entry.color, entry.badges]);
    if (record.pin.dataset.signature !== signature) {
      record.pin.dataset.signature = signature;
      record.pin.style.setProperty('--state', entry.color);
      const primary = entry.badges[0]?.[0] || 'map-camera';
      const badges = element('span', null, 'pin-badges');
      entry.badges.forEach(([kind, label, count], index) => {
        const remaining = count - (index === 0 ? 1 : 0);
        for (let i = 0; i < Math.min(remaining, 2); i++) {
          const badge = element('span');
          badge.title = label;
          badge.append(icon(kind));
          if (i === 1 && remaining > 2) badge.append(element('b', '+' + (remaining - 2)));
          badges.append(badge);
        }
      });
      record.pin.replaceChildren(icon(primary), badges);
    }
    const name = element('span', cameraName(camera));
    name.setAttribute('data-no-translation', '');
    record.row.replaceChildren(name, ' · ', entry.vehicles === null ? 'Hors ligne' : entry.vehicles + ' / ' + entry.threshold);
    if (entry.ratio > 0) points.push({type:'Feature', geometry:{type:'Point',coordinates}, properties:{ratio:Math.min(entry.ratio,1)}});
  }
  for (const [id, record] of markers) {
    if (next.has(id)) continue;
    record.marker.remove();
    record.row.remove();
    markers.delete(id);
  }
  rows = next;
  if (selected && rows.has(selected)) renderPopup(rows.get(selected));
  else popup?.remove();
  latestCongestion = featureCollection(points);
  map.getSource('congestion')?.setData(latestCongestion);
  statusNode.replaceChildren(...(rows.size ? ['Caméras sur la carte', ' · ' + rows.size] : ['Aucune caméra géolocalisée.']));
}
async function loadCameras() {
  const response = await fetch('/api/cameras', {cache:'no-store', signal:AbortSignal.timeout(5000)});
  if (!response.ok) throw new Error('Caméras indisponibles');
  satelliteData = await response.json();
  renderCountry();
}
async function refresh() {
  try { await loadCameras(); } catch {
    statusNode.textContent = 'Connexion aux caméras interrompue. Nouvelle tentative en cours…';
  }
  setTimeout(refresh, 2000);
}
async function start() {
  try {
    const response = await fetch('/web/satellite.local.json', {cache:'no-store'});
    if (!response.ok) throw new Error('Jeton public Mapbox à configurer.');
    const {token} = await response.json();
    if (!token?.startsWith('pk.')) throw new Error('Jeton public Mapbox invalide.');
    if (!window.mapboxgl?.supported()) throw new Error('Mapbox GL ou WebGL 2 indisponible dans ce navigateur.');
    mapboxgl.accessToken = token;
    const basemap = document.querySelector('#basemap');
    const notice = document.querySelector('#basemap-status');
    const styles = {
      satellite: 'mapbox://styles/mapbox/satellite-streets-v12',
      streets: 'mapbox://styles/mapbox/streets-v12'
    };
    const viewToggle = document.querySelector('#view-mode');
    let is3D = false;
    let activeStyle = basemap.value;
    map = new mapboxgl.Map({container:mapNode, style:styles[activeStyle], locale:{'NavigationControl.ZoomIn':'Agrandir la carte','NavigationControl.ZoomOut':'Réduire la carte','NavigationControl.ResetBearing':'Réorienter vers le nord','Popup.Close':'Fermer la fiche'}, center:[15.285, -4.33], zoom:13});
    map.addControl(new mapboxgl.NavigationControl());
    function setBasemap(style) {
      activeStyle = style;
      basemap.value = style;
      map.setStyle(style === 'streets' && is3D ? 'mapbox://styles/mapbox/standard' : styles[style], {diff:false});
    }
    basemap.addEventListener('change', () => {
      notice.textContent = '';
      setBasemap(basemap.value);
    });
    function updateTerrain() {
      if (!map.getSource('congestion')) return;
      if (is3D && activeStyle === 'satellite') {
        if (!map.getSource('kinshasa-terrain')) {
          map.addSource('kinshasa-terrain', {type:'raster-dem', url:'mapbox://mapbox.mapbox-terrain-dem-v1', tileSize:512, maxzoom:14});
        }
        map.setTerrain({source:'kinshasa-terrain', exaggeration:1.2});
      } else if (map.getTerrain()) {
        map.setTerrain(null);
      }
    }
    viewToggle.addEventListener('click', () => {
      is3D = !is3D;
      viewToggle.setAttribute('aria-pressed', String(is3D));
      viewToggle.textContent = is3D ? 'Revenir en 2D' : 'Passer en 3D';
      if (activeStyle === 'streets') setBasemap(activeStyle);
      else updateTerrain();
      map.easeTo({pitch:is3D ? 58 : 0, bearing:is3D ? -18 : 0, duration:700});
    });
    map.on('error', event => {
      const error = event.error;
      const limited = error?.status === 429 || /\b429\b|too many requests/i.test(error?.message || '');
      if (activeStyle === 'satellite' && limited) {
        notice.textContent = 'Mapbox limite temporairement les tuiles satellite. La vue routière est affichée.';
        setBasemap('streets');
      } else if (!map.getSource('congestion')) {
        notice.textContent = 'Le fond de carte ne répond pas.';
      }
    });
    const updateVisibility = () => {
      if (map.getLayer('congestion-halos')) map.setLayoutProperty('congestion-halos','visibility',heat.checked ? 'visible' : 'none');
    };
    heat.addEventListener('change', updateVisibility);
    map.on('style.load', () => {
      map.addSource('congestion', {type:'geojson', data:latestCongestion});
      map.addLayer({id:'congestion-halos', type:'circle', source:'congestion', paint:{
        'circle-radius': ['interpolate',['linear'],['get','ratio'],0,18,1,53],
        'circle-color': ['step',['get','ratio'],'#76ff00',.8,'#ffcf3b',1,'#ff1824'],
        'circle-blur':.8, 'circle-opacity':.78
      }});
      updateVisibility();
      updateTerrain();
    });
    refresh();
  } catch (error) {
    statusNode.textContent = error.message;
  }
}
start();
