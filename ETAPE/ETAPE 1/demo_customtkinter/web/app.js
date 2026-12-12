(() => {
  const $ = (id) => document.getElementById(id);
  const analysisId = new URLSearchParams(location.search).get("analysis");
  const analysisApi = path => analysisId && /^\/api\/(?:state|control|zones|frame\.(?:jpg|mjpg)|stream\.mjpg|reports|recordings|line-analytics|evidence|events)(?:[?\/]|$)/.test(path)
    ? "/api/analyses/" + encodeURIComponent(analysisId) + path.slice(4) : path;
  const classes = [["car","Voiture"],["truck","Camion"],["motorcycle","Moto"],["person","Personne"],["bus","Bus"]];
  const state = { live:null, profile:null, assets:null, selected:null, draft:[], cursor:null, drawing:false, calibration:false, calibrationPoints:[], socket:null, lastFrameKey:"", lastLiveSource:"", saving:false, telegramAlertsDraft:null, cameraStopAlertsDraft:null };
  const navNames = {monitoring:"Surveillance matérielle",live:"Flux en direct",zones:"Zones et lignes",metrics:"Métriques",alerts:"Alertes",map:"Carte des caméras",intersection:"Carrefour illustratif",settings:"Réglages",recordings:"Enregistrements",history:"Historique des analyses",library:"Bibliothèque"};
  const translations = {
    "Historique des analyses":"Analysis history",
    "Classes à compter sur cette ligne":"Classes to count on this line","Appliquer les réglages à la ligne":"Apply line settings","Sélectionnez une ligne dans les éléments enregistrés.":"Select a line from the saved items.","Réglages de la ligne enregistrés.":"Line settings saved.","SUPERVISION URBAINE":"URBAN TRAFFIC CONTROL","TRICOLOR AI":"TRICOLOR AI","CENTRE DE TRAFIC":"TRAFFIC CONTROL CENTER","SOURCE D’ANALYSE":"ANALYSIS SOURCE","Modèle d’inférence":"Inference model","Vidéo ou caméra":"Video or camera","Profil de zones":"Zone profile","Importer un modèle":"Import model","Importer une vidéo":"Import video","Importer JSON":"Import JSON","Actualiser":"Refresh","NAVIGATION":"NAVIGATION","Flux en direct":"Live feed","Zones et lignes":"Zones and lines","Métriques":"Metrics","Alertes":"Alerts","Carte des caméras":"Camera map","Carrefour illustratif":"Intersection demo","Carrefour · démonstration des phases":"Intersection · phase demo","Illustration autonome des mouvements et des temps de feu, sans commande d’un carrefour réel.":"Standalone movement and signal-time illustration; not connected to real traffic lights.","Est–ouest · tout droit":"East–west · straight ahead","Nord–sud · tout droit":"North–south · straight ahead","Est–ouest · tourne-à-gauche":"East–west · left turn","Nord–sud · tourne-à-gauche":"North–south · left turn","Vert : mouvement servi":"Green: movement served","Jaune : transition":"Yellow: transition","Rouge : arrêt":"Red: stop","Transition jaune":"Yellow transition","Tout rouge · sécurité":"All red · clearance","Schéma pédagogique uniquement : il ne mesure pas le trafic réel et ne pilote aucun feu.":"Illustration only: it does not measure real traffic or control traffic lights.","Réglez le vert de chaque mouvement, puis les intervalles jaune et tout rouge.":"Set the green time for each movement, then the yellow and all-red intervals.","Durées du cycle illustratif":"Illustrative cycle timings","Enregistrer les durées":"Save timings","Enregistrement supprimé.":"Recording deleted.","Supprimer":"Delete","Carrefour · démonstration des phases":"Intersection · phase demo","Cycle de démonstration":"Demo cycle","Durées du cycle illustratif":"Illustrative cycle timings","Enregistrer les durées":"Save timings","Jaune vif":"Bright yellow","Taille générale de l’interface":"Interface size","Réglages":"Settings","Enregistrements":"Recordings","Inférence locale · CUDA / TensorRT":"Local inference · CUDA / TensorRT","Connexion…":"Connecting…","Python · local":"Python · local","Charger la source":"Load source","Démarrer l’inférence":"Start inference","Pause":"Pause","Réinitialiser":"Reset","Enregistrer vidéo":"Record video","Arrêter l’enregistrement":"Stop recording","Aucune source chargée":"No source loaded","Flux traité":"Processed feed","Annotations, suivi et événements en direct":"Live detections, tracking and events","LOCAL":"LOCAL","Chargez une vidéo ou une caméra":"Load a video or camera","Le flux annoté apparaîtra ici":"The annotated feed will appear here","En attente d’une source":"Waiting for a source","Vue d’ensemble":"Overview","État du flux actif":"Active feed status","Objets suivis":"Tracked objects","Arrêts confirmés":"Confirmed stops","Zones interdites":"Restricted zones","Sens inverses":"Wrong-way events","Classes détectées":"Detected classes","Aucune donnée":"No data","Alertes actives":"Active alerts","Aucune alerte active.":"No active alerts.","Affichage":"Display","Contrôles rapides du flux":"Quick feed controls","Confiance":"Confidence","Style":"Style","Annotations : vert vif":"Annotations: bright green","Labels":"Labels","Trajectoires":"Trajectories","Vitesse km/h":"Speed km/h","Éditeur de zones et de lignes":"Zone and line editor","Dessinez sur l’image. Sélectionnez une fonction de zone, modifiez ses seuils puis validez le profil.":"Draw on the image. Choose zone functions, adjust thresholds, then save the profile.","Plan de la caméra":"Camera view","Cliquez pour ajouter des sommets · glissez un sommet pour le déplacer":"Click to add points · drag a point to move it","Image source":"Source image","Chargez une source avant de dessiner":"Load a source before drawing","Démarrer le dessin":"Start drawing","Terminer le tracé":"Finish drawing","Sauvegarder le profil":"Save profile","Sauvegarder la map de cette image":"Save this image map","Dessinez directement sur l’image. Une ligne se confirme au deuxième clic ; une zone se termine avec le bouton Terminer. Le profil map est associé à la vidéo.":"Draw directly on the image. A line completes on the second click; click Finish for a zone. The map profile is linked to this video.","ENTRÉE N · IN":"NORTH ENTRY · IN","ENTRÉE S · IN":"SOUTH ENTRY · IN","OUEST · IN":"WEST · IN","EST · IN":"EAST · IN","SORTIE N · OUT":"NORTH EXIT · OUT","SORTIE S · OUT":"SOUTH EXIT · OUT","OUT":"OUT","Charger le profil":"Load profile","Nouveau tracé":"New drawing","Type de tracé":"Drawing type","Zone personnalisée":"Custom zone","Ligne de comptage":"Count line","Voie d’intersection (entrée/sortie)":"Intersection approach (in/out)","Nom de la zone":"Zone name","Zone nommée · arrêts et occupation":"Named zone · stops and occupancy","Zone interdite · alertes Telegram":"Restricted zone · Telegram alerts","Classes suivies dans la zone nommée":"Classes tracked in named zone","Classes interdites (les autres sont autorisées)":"Restricted classes (all others are allowed)","Seuil véhicules max":"Maximum vehicles","Arrêt ZN (secondes)":"Named zone stop threshold (seconds)","Présence ZT avant alerte (secondes)":"Restricted zone alert delay (seconds)","Nom de la ligne":"Line name","Sens normal de comptage":"Normal counting direction","IN · sens normal":"IN · normal direction","OUT · sens normal":"OUT · normal direction","Signaler les passages en sens inverse":"Alert on wrong-way traffic","Voie":"Approach","Type":"Type","Entrée":"Entry","Sortie":"Exit","Appliquer les réglages de zone":"Apply zone settings","Redessiner sélection":"Redraw selection","Éléments enregistrés":"Saved elements","Supprimer sélection":"Delete selection","Nouveau profil":"New profile","Métriques de circulation":"Traffic metrics","Comptages IN/OUT, occupation, attentes, traversées et performance de l’inférence.":"IN/OUT counts, occupancy, delays, crossings and inference performance.","Passages par ligne et classe":"Line crossings by class","Occupation des zones":"Zone occupancy","Flux de traversée":"Movement flow","Aucune donnée disponible":"No data available","Véhicule immobilisé":"Stopped vehicle","Présence interdite":"Restricted-zone presence","Sens inverse":"Wrong-way traffic","Aucun événement actif.":"No active events.","Envoyer une alerte Telegram maintenant":"Send Telegram alert now","En attente":"Pending","Carte des caméras":"Camera map","État du trafic, heatmap spatiale, localisation et métriques par caméra.":"Traffic state, spatial heatmap, camera locations and per-camera metrics.","Réglages et règles":"Settings and rules","Paramètres d’inférence, signalisation adaptative, vitesse et Telegram.":"Inference settings, adaptive signals, speed and Telegram.","Détection et affichage":"Detection and display","Couleur de l’interface":"Interface accent color","Vert vif":"Bright green","Rouge vif":"Bright red","Violet vif":"Bright violet","Seuil de confiance":"Confidence threshold","Classes à détecter":"Classes to detect","Style d’annotation":"Annotation style","Actuelle":"Default","Boîtes":"Boxes","Boîtes arrondies":"Rounded boxes","Points":"Dots","Triangles":"Triangles","Carte de chaleur":"Heatmap","Afficher le nom de la classe":"Show class label","Afficher les trajectoires":"Show trajectories","Afficher la vitesse (véhicules uniquement)":"Show speed (vehicles only)","Crop au clic":"Click to crop","Calibrer la vitesse · 4 clics sur l’image":"Calibrate speed · 4 image clicks","Seuils de congestion et feux":"Congestion and signal thresholds","Véhicules max / caméra":"Maximum vehicles / camera","Véhicules max / voie":"Maximum vehicles / approach","Attente maximale (s)":"Maximum wait (s)","Vert minimal (s)":"Minimum green (s)","Vert maximal (s)":"Maximum green (s)","Transition jaune (s)":"Yellow transition (s)","Tout rouge (s)":"All-red interval (s)","Délai d’arrêt caméra (s)":"Camera stop delay (s)","Carte : vert sous 80 %, jaune près du seuil, rouge au dépassement ou sur alerte.":"Map: green below 80%, yellow near threshold, red when exceeded or on alert.","Localisation et alertes Telegram":"Location and Telegram alerts","Nom / lieu de la caméra":"Camera name / location","Latitude":"Latitude","Longitude":"Longitude","Rappel automatique (s)":"Automatic reminder (s)","Alertes Telegram automatiques activées":"Automatic Telegram alerts enabled","Enregistrer les réglages":"Save settings","Lire":"Play","Télécharger":"Download","Vidéos disponibles":"Available videos","Lire un clip traité dans l’interface et le télécharger sur votre PC.":"Play a processed clip here or download it to your computer.","Actualiser la liste":"Refresh list","Aucun enregistrement disponible.":"No recordings available.","Aucun modèle":"No model","Aucune source":"No source","Sans zones":"No zones","voiture":"car","camion":"truck","moto":"motorcycle","personne":"person","bus":"bus","aucun":"none","Activée":"Enabled","Non":"No","Aucun élément":"No item","Ligne":"Line","Zone":"Zone","Nommer":"Name","Enregistrer vidéo":"Record video"
  };
  Object.assign(translations,{"Sens normal":"Normal direction","Total IN":"IN total","IN par classe":"IN by class","Total OUT":"OUT total","OUT par classe":"OUT by class","Alerte sens inverse":"Wrong-way alert","Présents / seuil":"Present / threshold","Occupation":"Occupancy","Délai max":"Maximum dwell","Fonctions":"Functions","Objets présents":"Objects present","FPS inférence":"Inference FPS","Traversées cumulées":"Total crossings","Temps moyen":"Average time","Aucune donnée disponible":"No data available","Aucun événement actif.":"No active events.","Profil vide créé. Dessinez puis sauvegardez.":"Empty profile created. Draw elements and save.","Aucun profil actif.":"No active profile.","Sélectionnez un profil JSON.":"Select a JSON profile.","Profil sauvegardé :":"Profile saved:","Aucun enregistrement disponible.":"No recordings available.","Aucune détection pour le moment":"No detections yet","Lecture vidéo indisponible.":"Video playback unavailable.","Aucune source":"No source","Traitement sans zones activé.":"Processing without zones enabled.","Média chargé avec":"Media loaded with","Impossible d’ouvrir":"Could not open","Camion":"Truck","Voiture":"Car","Moto":"Motorcycle","Personne":"Person","Bus":"Bus","Ligne ·":"Line ·","Voie ":"Approach ","Zone nommée + interdite":"Named + restricted zone","Zone interdite":"Restricted zone","Zone nommée":"Named zone","Zone personnalisée":"Custom zone","Intersection":"Intersection","Fonctions et seuils de la zone enregistrés.":"Zone functions and thresholds saved.","Cliquez directement sur un objet détecté.":"Click directly on a detected object.","Aucun objet suivi dans l’image actuelle.":"No tracked object in the current frame.","Activez d’abord « Crop au clic » dans les réglages.":"Enable click-to-crop in Settings first.","Telegram · prêt":"Telegram · ready","TRAITEMENT EN COURS":"PROCESSING","SOURCE CHARGÉE":"SOURCE LOADED","MOTEUR PRÊT":"ENGINE READY","API indisponible":"API unavailable","analyse active":"analysis active","en attente":"waiting","IN par classe":"IN by class","OUT par classe":"OUT by class","Arrêt confirmé":"Confirmed stop","Véhicule immobile":"Stopped vehicle","Classes ZN · suivies":"Named zone classes · tracked","Classes ZT · interdites":"Restricted zone classes","Délai d’arrêt caméra (s)":"Camera stop delay (s)"});
  const navEnglish = {monitoring:"Hardware monitoring",live:"Live feed",zones:"Zones and lines",metrics:"Metrics",alerts:"Alerts",map:"Camera map",intersection:"Intersection demo",settings:"Settings",recordings:"Processed recordings",history:"Analysis history",library:"File library"};
  Object.assign(translations,{"Bibliothèque":"Library","Bibliothèque des fichiers":"File library","Vidéos importées":"Uploaded videos","Profils de zones":"Zone profiles","Modèles d’inférence":"Inference models","Renommer":"Rename","Gérer les vidéos importées, les profils de zones et les modèles disponibles pour l’analyse.":"Manage uploaded videos, zone profiles and models available for analysis.","Attente maximale dans cette zone (s)":"Maximum wait in this zone (s)","Attente maximale sur toute l’image (s)":"Maximum wait across the whole image (s)","Attente maximale pour la régulation (s)":"Maximum wait for signal control (s)","Détecter les arrêts sur toute l’image":"Detect stops across the whole image","Ce réglage concerne les arrêts hors zone nommée. Les seuils propres aux zones restent configurés dans l’éditeur.":"This setting applies to stops outside named zones. Each zone keeps its own threshold in the editor.","Annuler le dernier point":"Undo last point","Confirmer la zone par double-clic, ou utiliser Terminer le tracé.":"Double-click to finish the zone, or use Finish drawing.","Charger":"Load"});
  Object.assign(translations,{"Rapports des traitements vidéo":"Video processing reports","Chaque vidéo terminée produit un rapport JSON exploitable et une synthèse Markdown lisible.":"Each completed video produces a structured JSON report and a readable Markdown summary.","Aucun rapport. Un rapport est créé quand l’analyse d’une vidéo atteint sa fin.":"No reports yet. A report is created when video analysis finishes.","Ouvrir l’image complète":"Open full image","Date indisponible":"Date unavailable"});
  const tr=(f,e)=>window.trafficLanguage.language()==="pt"?window.trafficLanguage.translate(f):window.trafficLanguage.language()==="en"?e:f;
  window.trafficLanguage.add(translations);
  const translated=value=>window.trafficLanguage.translate(value);
  function applyLanguage(){
    const language=window.trafficLanguage.language();
    $("language-select").value=language;
    const view=location.hash.slice(1)||"live";
    $("view-title").textContent=(language==="en"?navEnglish[view]:navNames[view])||view;
  }
  document.addEventListener("traffic-language-sync",event=>{
    if(!event.detail)toast("La langue Telegram n’a pas pu être synchronisée.",true);
  });
  let toastTimer;
  function toast(message,error=false){const node=$("toast");node.textContent=translated(message);node.classList.toggle("error",error);node.classList.add("show");clearTimeout(toastTimer);toastTimer=setTimeout(()=>node.classList.remove("show"),3300)}
  function apiErrorMessage(body,status){
    const detail=body?.detail??body?.error;
    if(typeof detail==="string")return detail;
    if(Array.isArray(detail)){
      const messages=detail.filter(item=>typeof item?.msg==="string").map(item=>{
        const field=Array.isArray(item.loc)?item.loc.filter(part=>part!=="body").join(" → "):"";
        return field?`${field} · ${item.msg}`:item.msg;
      });
      if(messages.length)return messages.join(" / ");
    }
    if(typeof detail?.message==="string")return detail.message;
    return `Erreur ${status}`;
  }
  async function request(url,options={}){const response=await fetch(analysisApi(url),{cache:"no-store",...options});let body;try{body=await response.json()}catch{body={}}if(!response.ok)throw new Error(apiErrorMessage(body,response.status));return body}
  async function command(action,payload={}){try{const result=await request("/api/control",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({action,payload})});if(result.status)$("source-status").textContent=result.status;toast(result.status||"Commande appliquée.");await refreshState();return result}catch(error){toast(error.message,true);throw error}}
  const esc=(text)=>String(text??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;","'":"&#39;"}[c]));
  const supervisionTabs = [...document.querySelectorAll(".supervision-tabs [role=tab]")];
  function selectSupervisionTab(selected) {
    for (const tab of supervisionTabs) {
      const active = tab === selected;
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
      $(tab.getAttribute("aria-controls")).hidden = !active;
    }
  }
  supervisionTabs.forEach((tab, index) => {
    tab.addEventListener("click", () => selectSupervisionTab(tab));
    tab.addEventListener("keydown", event => {
      const last = supervisionTabs.length - 1;
      const next = {ArrowLeft:(index + last) % (last + 1), ArrowRight:(index + 1) % (last + 1), Home:0, End:last}[event.key];
      if (next === undefined) return;
      event.preventDefault();
      selectSupervisionTab(supervisionTabs[next]);
      supervisionTabs[next].focus();
    });
  });
  function showView(name){document.querySelectorAll(".view").forEach(node=>node.classList.toggle("active",node.id===`view-${name}`));document.querySelectorAll(".nav-item").forEach(node=>node.classList.toggle("active",node.dataset.view===name));$("view-title").textContent=localStorage.getItem("tricolor-language")==="en"?navEnglish[name]:(navNames[name]||name);history.replaceState(null,"",`#${name}`);window.dispatchEvent(new Event("traffic-view-change"));if(name==="zones")loadEditor();if(name==="recordings"){loadRecordings();loadReports()}if(name==="history")document.querySelector("#history-frame")?.contentWindow?.postMessage({type:"refresh-history"},location.origin);if(name==="library")loadAssets();if(name==="map")setTimeout(()=>document.querySelector("#view-map iframe").contentWindow?.dispatchEvent(new Event("resize")),150)}
  document.querySelectorAll(".nav-item[data-view]").forEach(button=>button.onclick=()=>showView(button.dataset.view));
  window.addEventListener("hashchange",()=>{const name=location.hash.slice(1);if(navNames[name])showView(name)});

  function installState(data){state.live=data;$("connection").className=`status-pill ${data.running?"online":""}`;$("connection").innerHTML=`<i></i>${data.running?"TRAITEMENT EN COURS":data.source?"SOURCE CHARGÉE":"MOTEUR PRÊT"}`;$("gpu-badge").textContent=`GPU · ${data.gpu??0}%`;$("fps-badge").textContent=`${Number(data.fps||0).toFixed(1)} FPS`;$("source-status").textContent=translated(data.status||data.source_name);$("footer-status").textContent=`${data.source_name||"Aucune source"} · ${data.running?tr("analyse active","analysis active"):tr("en attente","waiting")}`;$("telegram-mini").textContent=translated(data.telegram_status||"Telegram · prêt");$("telegram-status").textContent=translated(data.telegram_status||"Telegram prêt");
    $("objects-stat").textContent=data.objects||0;$("stops-stat").textContent=data.stops?.length||0;$("forbidden-stat").textContent=data.forbidden_alerts?.length||0;$("wrong-stat").textContent=data.wrong_way_alerts?.length||0;
    renderClassRose($("class-summary"), Object.entries(data.classes || {}), "", "",
      translated("Objets suivis"), translated("Aucune détection pour le moment"));
    renderCapacitySignals(data);renderAlertsPreview(data);renderMetrics(data);$("slowdown-metrics").innerHTML=slowdownTable(data.slowdowns);renderRecordButton(data);renderOptions(data);fillMediaSelectors(data);
    if(analysisId){
      $("analysis-context").textContent=`Caméra · ${data.source_name} · ${data.profile_name}`;
      const link=$("analysis-map-link");
      link.href=data.camera_id?"/camera-map?edit="+encodeURIComponent(data.camera_id):"/camera-map";
      link.hidden=false;
    }
    const size=data.frame_size||[0,0];$("frame-size").textContent=size[0]?`${size[0]} × ${size[1]}`:"—";$("video-meta").textContent=`${data.source_name||tr("Aucune source","No source")} · ${size[0]?`${size[0]} × ${size[1]}`:tr("image en attente","image pending")} · ${data.objects||0} ${tr("objet(s)","object(s)")}`;
    const shouldShow=Boolean(data.source);$("video-empty").hidden=shouldShow;$("editor-empty").hidden=shouldShow;
    const liveImage=$("video-stream");
    if(shouldShow){
      if(state.lastLiveSource!==data.source||!liveImage.getAttribute("src")){
        state.lastLiveSource=data.source;
        liveImage.src=analysisApi(`/api/stream.mjpg?t=${Date.now()}`);
      }
      const frameKey=`${data.source}:${data.frame_index||0}`;
      if(frameKey!==state.lastFrameKey){state.lastFrameKey=frameKey;$("editor-frame").src=analysisApi(`/api/frame.jpg?t=${Date.now()}`);$("editor-frame").onload=drawEditor}
    }else{
      state.lastLiveSource="";
      liveImage.removeAttribute("src");
      state.lastFrameKey="";
      $("editor-frame").removeAttribute("src");
    }
    drawEditor();applyLanguage();
  }
  function fillMediaSelectors(data){
    const fill=(node,items,selected,placeholder)=>{const values=[...new Set(items||[])];if(selected&&!values.includes(selected))values.unshift(selected);const signature=JSON.stringify(values);if(node.dataset.optionsSignature===signature)return;const current=node.value;node.replaceChildren();if(values.length){for(const value of values){const option=document.createElement("option");option.value=value;option.textContent=value;node.append(option)}}else{const option=document.createElement("option");option.value="";option.textContent=placeholder;node.append(option)}node.dataset.optionsSignature=signature;if(current&&values.includes(current))node.value=current;else if(selected&&values.includes(selected))node.value=selected;else if(values.length)node.value=values[0]};
    const profileNames=(data.zone_options||["Sans zones"]).filter(name=>name==="Sans zones"||!state.assets||profileMatchesSource(state.assets.profiles.find(item=>item.name===name)?.source_name,data.source_name));
    const selectedProfile=analysisId?data.profile_name:profileNames.includes(data.profile_name)?data.profile_name:"Sans zones";
    fill($("model-select"),data.model_options,data.model,"Aucun modèle");fill($("source-select"),data.video_options,data.source_option==="Aucune source"?null:data.source_option,"Aucune source");fill($("profile-select"),profileNames,selectedProfile,"Sans zones");fill($("zone-profile-select"),profileNames,selectedProfile,"Sans zones");
    if(analysisId){
      for(const [id,value] of [["source-select",data.source_option],["profile-select",data.profile_name]]){
        if(!value)continue;
        const select=$(id);
        if(![...select.options].some(option=>option.value===value))select.add(new Option(value,value));
        select.value=value;
      }
    }
  }
  if(analysisId){
    $("load-zones").textContent="Appliquer à la caméra";
    $("save-zones").textContent="Sauvegarder et appliquer";
    for(const id of ["source-select","source-url","profile-select","load-source","use-url","scan-usb","camera-location","camera-lat","camera-lon"])$(id).disabled=true;
  }
  $("scan-usb").onclick = async () => {
    const button = $("scan-usb");
    const status = $("usb-scan-status");
    button.disabled = true;
    status.textContent = "Recherche…";
    try {
      const data = await request("/api/state");
      fillMediaSelectors(data);
      const cameras = (data.video_options || []).filter(name => /^Caméra USB (?:video)?\d+$/.test(name));
      status.textContent = cameras.length
        ? `${cameras.length} source(s) USB disponible(s). Choisissez-en une dans la liste.`
        : "Aucune caméra USB accessible au moteur. Avec Docker, la caméra doit être transmise au conteneur.";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  };
  $("setting-person-blur").onchange = async event => {
    const control = event.currentTarget;
    const enabled = control.checked;
    control.disabled = true;
    try {
      await command("options", {person_blur: enabled, person_blur_source: state.live?.source});
    } catch {
      await refreshState();
    } finally {
      control.disabled = !state.live?.source;
    }
  };
  const {profileMatchesSource}=window.trafficProfileSource;
  function renderRecordButton(data){$("record").textContent=data.recording?"Arrêter l’enregistrement":"Enregistrer vidéo";$("record").classList.toggle("danger",!data.recording);$("record").classList.toggle("green",data.recording)}
  function renderCapacitySignals(data) {
    const signals = [];
    const vehicleNames = new Set(["car","voiture","truck","camion","motorcycle","motorbike","bike","moto","bus","autobus"]);
    const countVehicles = counts => Object.entries(counts || {}).reduce((total, [name, count]) =>
      total + (vehicleNames.has(name.toLowerCase()) ? Number(count) || 0 : 0), 0);
    const total = countVehicles(data.classes);
    const max = Number(data.adaptive?.camera_vehicle_threshold);
    if (max > 0 && total >= max) signals.push(["frame", "Image entière · seuil atteint", total, max]);
    for (const zone of data.zones || []) {
      if (!zone.parking && !zone.named) continue;
      const capacity = Number(zone.capacity);
      const present = zone.parking ? Number(zone.present) : countVehicles(zone.classes);
      if (capacity > 0 && present >= capacity) {
        signals.push([zone.parking ? "parking" : "zone",
          zone.parking ? `Parking ${zone.name} · complet` : `Zone ${zone.name} · seuil atteint`, present, capacity]);
      }
    }
    const renderSignal = ([kind, label, present, capacity]) =>
      `<div class="capacity-signal"><img src="/web/icons/capacity-${kind}.png" alt="" width="24" height="24"><b>${esc(label)}</b><span>${present} / ${capacity}</span></div>`;
    const frame = $("frame-capacity-signal");
    const wholeFrame = signals.find(([kind]) => kind === "frame");
    const frameHtml = wholeFrame ? renderSignal(wholeFrame) : "";
    if (frame.innerHTML !== frameHtml && frame.dataset.signal !== frameHtml) {
      frame.innerHTML = frameHtml;
      frame.dataset.signal = frameHtml;
    }
    frame.hidden = !wholeFrame;
    const zoneSignals = signals.filter(([kind]) => kind !== "frame");
    const target = $("capacity-signals");
    const signature = JSON.stringify(zoneSignals);
    if (target.dataset.signature === signature) return;
    target.dataset.signature = signature;
    target.hidden = !zoneSignals.length;
    target.innerHTML = zoneSignals.map(renderSignal).join("");
  }
  function renderAlertsPreview(data){const all=[...(data.slowdown_alerts||[]),...(data.zone_wait_alerts||[]),...(data.stops||[]).map(x=>({type:"Véhicule immobile",...x})),...(data.forbidden_alerts||[]).map(x=>({type:x.type||"Zone interdite",...x})),...(data.wrong_way_alerts||[]).map(x=>({type:"Sens inverse",...x}))];$("alert-preview").innerHTML=all.length?all.slice(0,4).map(item=>`<div class="event"><b>${esc(translated(item.type))} · ${esc(displayClass(item.class||""))}</b><small>${esc(item.zone||item.line||"")} · ${Number(item.seconds||0).toFixed(1)} s</small></div>`).join(""):`<span class="muted">${translated("Aucune alerte active.")}</span>`;
    renderCapacityEvents(data.capacity_events);
    $("slowdown-events").innerHTML=eventCards(data.slowdown_alerts,"Ralentissement persistant","capacity-frame");
    $("zone-wait-events").innerHTML=eventCards(data.zone_wait_alerts,"Attente maximale atteinte","wait");
    $("stop-events").innerHTML=eventCards(data.stops,"Véhicule immobilisé","stop");$("forbidden-events").innerHTML=eventCards((data.forbidden_alerts||[]).filter(event=>event.type!=="APPROCHE ZONE INTERDITE"),"Présence interdite","warning");$("approach-events").innerHTML=eventCards((data.forbidden_alerts||[]).filter(event=>event.type==="APPROCHE ZONE INTERDITE"),"Approche d’une zone interdite","zone-approach");const routeAlerts=data.wrong_way_alerts||[]; $("wrong-events").innerHTML=routeAlerts.length ? routeAlerts.map(event=>event.type==="MOUVEMENT INTERDIT" ? eventCards([event],"Mouvement interdit","illegal-movement") : eventCards([event],"Sens inverse","wrong_way")).join("") : eventCards([],"Sens inverse","wrong_way");}
  function renderCapacityEvents(events = []) {
    const labels = {"capacity-frame":"Seuil de congestion atteint", "capacity-zone":"Zone nommée saturée", "capacity-parking":"Parking complet"};
    const target = $("capacity-events");
    const signature = JSON.stringify(events);
    if (target.dataset.signature === signature) return;
    target.dataset.signature = signature;
    target.innerHTML = events.filter(event => Object.hasOwn(labels, event.kind)).map(event => {
      const label = labels[event.kind];
      const url = event.image ? analysisApi("/api/evidence/" + encodeURIComponent(event.image)) : "";
      return `<article class="event"><b><img src="/web/icons/${event.kind}.png" width="22" height="22" alt=""> ${label}</b>
        <small>${esc(event.zone)} · ${Number(event.present)} / ${Number(event.capacity)} véhicules</small>
        ${url ? `<a class="event-image-link" href="${url}" target="_blank" rel="noopener"><img class="event-image" src="${url}" alt="${label}" loading="lazy"><span>Ouvrir la capture</span></a>` : ""}
        ${alertVideoLink(event)}
      </article>`;
    }).join("") || '<p class="muted">Aucun seuil de capacité atteint.</p>';
  }
  function alertVideoLink(event) {
    return event.video_url ? `<a href="${esc(analysisApi(event.video_url))}" target="_blank" rel="noopener">${esc(translated("Voir la vidéo"))}</a>` : "";
  }
  function eventCards(items,label,icon){return items?.length?items.map(item=>{const when=item.timestamp?new Date(item.timestamp).toLocaleString(window.trafficLanguage.locale(),{dateStyle:"full",timeStyle:"medium"}):"Date indisponible";return `<div class="event"><b><img class="event-type-icon" src="/web/icons/${icon}.png?v=zone-icon-swap-1" alt="" width="22" height="22"> ${esc(translated(label))} · ${esc(displayClass(item.class||""))}</b><small>${esc(item.zone||item.line||"")} · ${Number(item.seconds||0).toFixed(1)} s${item.type==="APPROCHE ZONE INTERDITE"&&Number.isFinite(item.distance_m)?` · ≈ ${item.distance_m} m`:""} · suivi #${esc(item.track_id??"—")}</small><small>${esc(when)}${item.location?` · ${esc(item.location)}`:""}</small>${item.image_url?`<a class="event-image-link" href="${esc(analysisApi(item.image_url))}" target="_blank" rel="noopener"><img class="event-image" src="${esc(analysisApi(item.image_url))}" alt="Frame annotée de l’événement" loading="lazy"><span>Ouvrir l’image complète</span></a>`:""}${alertVideoLink(item)}</div>`}).join(""):`<p class="muted">${translated("Aucun événement actif.")}</p>`}
  function table(headers,rows){return `<table class="data-table"><thead><tr>${headers.map(h=>`<th>${esc(h)}</th>`).join("")}</tr></thead><tbody>${rows.length?rows.map(row=>`<tr>${row.map(cell=>`<td>${cell}</td>`).join("")}</tr>`).join(""):`<tr><td colspan="${headers.length}" class="muted">Aucune donnée disponible</td></tr>`}</tbody></table>`}
  function slowdownTable(lanes={}){
    return table(["Voie / zone","Véhicules mesurés","Vitesse médiane","Ralentissement"],Object.entries(lanes).map(([name, lane])=>[
      esc(name),String(lane.measured_vehicles),lane.median_kmh==null?"—":`${Number(lane.median_kmh).toFixed(1)} km/h`,
      `${Number(lane.slowdown_seconds).toFixed(1)} s${lane.congested?" · Congestion":""}`
    ]));
  }
  const liveLineClass = $("live-line-class");
  for (const [key, label] of classes) liveLineClass.add(new Option(label, key));
  liveLineClass.onchange = () => renderLiveLines(state.live?.lines);
  function renderClassRose(host, entries, title, subtitle, totalLabel, emptyLabel) {
    host.classList.add("live-passage-chart");
    host.classList.remove("chip-list");
    const counts = new Map();
    for (const [rawClass, value] of entries) {
      const category = ({voiture:"car", camion:"truck", moto:"motorcycle", motorbike:"motorcycle",
        personne:"person", men:"person", pedestrian:"person", autobus:"bus"})[rawClass] || rawClass;
      const count = Number(value);
      if (Number.isFinite(count) && count > 0) counts.set(category, (counts.get(category) || 0) + count);
    }
    if (!counts.size) {
      host.textContent = emptyLabel || translated("Aucune donnée");
      return;
    }
    const labels = Object.fromEntries([...counts.keys()].map(category => [category, displayClass(category)]));
    TrafficWidgets.rose(host, [...counts].map(([cls,count]) => ({cls,count})), {
      classes:[...counts.keys()], labels, title, subtitle, totalLabel, hideZero:true, brand:false, menu:false,
    });
  }
  function renderLiveLines(lines) {
    const entries = Object.entries(lines || {});
    const selected = liveLineClass.value;
    const aliases = {voiture:"car", camion:"truck", moto:"motorcycle", motorbike:"motorcycle", bike:"motorcycle",
      personne:"person", men:"person", pedestrian:"person", autobus:"bus"};
    const breakdown = counts => Object.entries(counts || {}).filter(([name]) =>
      !selected || (aliases[name] || name) === selected);
    const sum = entries => entries.reduce((total, [, count]) => total + Number(count || 0), 0);
    const direction = (label, total, counts) => `<div class="live-direction"><span>${label} <b>${total}</b></span>
      <small>${counts.filter(([, count]) => Number(count) > 0).map(([name, count]) =>
        `${esc(displayClass(name))} ${Number(count)}`).join(" · ") || "Aucun passage"}</small></div>`;
    $("live-line-overview").innerHTML = entries.length ? entries.map(([name, line]) => {
      const incoming = breakdown(line.in);
      const outgoing = breakdown(line.out);
      const inTotal = selected ? sum(incoming) : Number(line.in_total ?? sum(incoming));
      const outTotal = selected ? sum(outgoing) : Number(line.out_total ?? sum(outgoing));
      return `<article class="live-metric-card"><header><b>${esc(name)}</b><span>${selected ? "Total filtré" : "Total passages"} ${inTotal + outTotal}</span></header>
        ${direction("IN", inTotal, incoming)}${direction("OUT", outTotal, outgoing)}<div data-line-class-chart></div></article>`;
    }).join("") : '<span class="muted">Aucune ligne configurée</span>';
    $("live-line-overview").querySelectorAll("[data-line-class-chart]").forEach((host, index) => {
      const line = entries[index][1];
      renderClassRose(host, [...breakdown(line.in), ...breakdown(line.out)], "", "", translated("Volume total"));
    });
  }
  function renderMetrics(data){const lineEntries=Object.entries(data.lines||{});const zoneEntries=data.zones||[];const totals=Object.values(data.classes||{}).reduce((a,b)=>a+Number(b),0);$("metrics-cards").innerHTML=[
    ["Objets présents",data.objects||0],["FPS inférence",Number(data.fps||0).toFixed(1)],["Traversées cumulées",data.total_crossed||0],["Temps moyen",`${Number(data.average_traversal_s||0).toFixed(1)} s`]
  ].map(([label,value])=>`<div class="metric-card"><small>${label}</small><b>${value}</b></div>`).join("");
    const countTotal=counts=>Object.values(counts||{}).reduce((sum,value)=>sum+Number(value||0),0);
    const palette={car:"#72f000",truck:"#ffb547",motorcycle:"#23c7d9",person:"#ffd83d",bus:"#bd68ff",voiture:"#72f000",camion:"#ffb547",moto:"#23c7d9",personne:"#ffd83d"};
    const classBars=counts=>{const entries=Object.entries(counts||{}).filter(([,value])=>Number(value)>0);if(!entries.length)return `<small class="muted">Aucun objet présent</small>`;const max=Math.max(1,...entries.map(([,value])=>Number(value)));return `<div class="live-class-bars">${entries.map(([name,value])=>`<div class="live-class-row"><span>${esc(displayClass(name))} <b>${Number(value)}</b></span><i><em style="width:${Math.max(6,100*Number(value)/max)}%;background:${palette[name]||"#a9b7ad"}"></em></i></div>`).join("")}</div>`};
    $("live-zone-overview").innerHTML=zoneEntries.length?zoneEntries.map(zone=>{if(zone.parking){
      const visits=zone.parking_vehicles||[];
      const stays=visits.slice().sort((a,b)=>Number(b.present)-Number(a.present)).map(visit=>
        `<div>#${Number(visit.track_id)} · ${esc(displayClass(visit.class))} · ${Number(visit.seconds).toFixed(1)} s · ${visit.present?"présent":"sorti"}</div>`).join("");
      const present=Number(zone.present);
      const capacity=Math.max(1,Number(zone.capacity)||20);
      const full=present>=capacity;
      const color=full?"#ff4148":"#39a5ff";
      return `<article class="live-metric-card" style="border-left:3px solid ${color}"><header><b>P · ${esc(zone.name)}</b><span style="color:${color}">${full?"Complet":"Places disponibles"}</span></header><div>${present} / ${capacity} véhicules · ${Number(zone.parking_entries)} entrées</div><div class="live-capacity"><i><em style="width:${Math.min(100,100*present/capacity)}%;background:${color}"></em></i></div>${classBars(zone.classes)}<div class="line-report-history">${stays}</div></article>`;
    }const present=Number(zone.present||0),capacity=Math.max(1,Number(zone.capacity||1)),ratio=Math.min(100,100*present/capacity),dwell=Number(zone.max_dwell_s||0),delay=Number(zone.stationary_threshold_s||0);return `<article class="live-metric-card"><header><b>${esc(zone.name)}</b><span>${present} / ${capacity} · ${esc([zone.named?"ZN":"",zone.forbidden?"ZT":""].filter(Boolean).join(" + ")||"Zone")}</span></header><div class="live-capacity"><i><em style="width:${ratio}%;background:${ratio>=100?"var(--red)":ratio>=75?"var(--yellow)":"var(--green)"}"></em></i></div><small>Occupation ${ratio.toFixed(0)}% · séjour max ${dwell.toFixed(1)} s / seuil ${delay.toFixed(1)} s${zone.forbidden?` · alertes ${Number(zone.forbidden_alerts||0)}`:""}</small>${classBars(zone.classes)}</article>`}).join(""):`<span class="muted">Aucune zone configurée</span>`;
    $("metrics-zone-charts").innerHTML = $("live-zone-overview").innerHTML;
    renderLiveLines(data.lines);
    const monitoringRows=zoneEntries.filter(zone=>!zone.parking).map(zone=>({label:zone.name,kind:"ZONE",value:Math.min(100,100*Number(zone.present||0)/Math.max(1,Number(zone.capacity||1))),detail:`${Number(zone.present||0)} / ${Number(zone.capacity||1)} · ${Number(zone.forbidden_alerts||0)} alertes`,color:Number(zone.present||0)>=Number(zone.capacity||1)?"var(--red)":"var(--green)"}));
    const chartMax=Math.max(1,...monitoringRows.map(row=>row.kind==="ZONE"?100:row.value));
    $("live-monitor-chart").innerHTML=monitoringRows.length?monitoringRows.map(row=>`<div class="monitor-row"><div class="monitor-row-head"><span>${esc(row.label)} <small>${row.kind}</small></span><b>${row.kind==="ZONE"?`${row.value.toFixed(0)}%`:row.value}</b></div><i><em style="width:${Math.max(row.value>0?3:0,100*row.value/chartMax)}%;background:${row.color}"></em></i><small>${esc(row.detail||"Aucun passage")}</small></div>`).join(""):`<span class="muted">Aucune zone à représenter.</span>`;
    $("line-metrics").innerHTML=table(["Ligne","Total IN","IN par classe","Total OUT","OUT par classe","Alerte sens inverse"],lineEntries.map(([name,m])=>[esc(name),String(m.in_total??countTotal(m.in)),countText(m.in),String(m.out_total??countTotal(m.out)),countText(m.out),m.wrong_way_enabled?"Activée":"Non"]));
    $("zone-metrics").innerHTML=table(["Zone","Présents / seuil","Occupation","Délai max","Fonctions"],zoneEntries.map(zone=>[esc(zone.name),`${zone.present||0} / ${zone.capacity||"—"}`,`${(100*Number(zone.occupancy_ratio||0)).toFixed(1)} %`,`${Number(zone.max_dwell_s||0).toFixed(1)} s`,[zone.named?"ZN":"",zone.forbidden?"ZT":""].filter(Boolean).join(" + ")||"—"]));
    $("traversal-summary").textContent=localStorage.getItem("tricolor-language")==="en"?`${data.total_crossed||0} crossings · average ${Number(data.average_traversal_s||0).toFixed(1)} s · ${totals} visible class detections`:`${data.total_crossed||0} traversées · moyenne ${Number(data.average_traversal_s||0).toFixed(1)} s · ${totals} détections de classe visibles`;
    renderIntersectionRoutes(data);
  }
  const intersectionClass = $("intersection-class");
  for (const [key, label] of classes) intersectionClass.add(new Option(label, key));
  intersectionClass.onchange = () => renderIntersectionRoutes(state.live);
  function renderIntersectionRoutes(data) {
    const colors = {N:"#E6194B", S:"#3CB44B", E:"#FFE119", O:"#3C76D1"};
    const selected = intersectionClass.value;
    $("route-grid").innerHTML = Object.entries(data?.routes || {}).map(([path, total]) => {
      const [origin, destination] = path.split(">");
      const count = selected ? data.route_classes?.[path]?.[selected] || 0 : total;
      return `<div class="route-cell" style="border-left:3px solid ${colors[origin] || "currentColor"}">${esc(origin)} IN → ${esc(destination)} OUT<b>${Number(count)}</b></div>`;
    }).join("");
  }
  const classNamesEnglish={car:"Car",voiture:"Car",truck:"Truck",camion:"Truck",motorcycle:"Motorcycle",motorbike:"Motorcycle",moto:"Motorcycle",person:"Person",personne:"Person",bus:"Bus"};
  function displayClass(name){return window.trafficAnalysisClass?.(name) || name}
  function countText(counts){const text=Object.entries(counts||{}).filter(([,n])=>n).map(([name,n])=>`${esc(displayClass(name))} ${n}`).join(" · ");return text||(localStorage.getItem("tricolor-language")==="en"?"none":"aucun")}
  function paintSizeSlider(input, output) {
    const percent = 100 * (input.valueAsNumber - Number(input.min)) / (Number(input.max) - Number(input.min));
    input.style.setProperty("--slider-fill", percent + "%");
    output.value = input.value + (["line-count-thickness", "count-line-stroke"].includes(input.id) ? " px" : " %");
  }
  for (const [kind, key] of [["label","label_size_percent"],["marker","marker_size_percent"],["glow","marker_glow_percent"],["line-count","line_count_size_percent"]]) {
    const input = $(kind + "-size-percent");
    const output = $(kind + "-size-value");
    input.oninput = () => paintSizeSlider(input, output);
    paintSizeSlider(input, output);
    input.onchange = () => command("options", {[key]: input.valueAsNumber}).catch(() => {});
  }
  $("marker-glow").onchange = event => command("options", {
    marker_glow_enabled: event.target.checked,
  }).catch(() => {});
  const annotationPalettes = {
    vert:"#72f000", rouge:"#ff1f2d", violet:"#bd4dff", jaune:"#ffd400", bleu:"#168cff",
  };
  $("line-count-label-style").onchange = event => command("options", {
    line_count_label_style: event.target.checked,
  }).catch(() => {});
  const lineThickness = $("line-count-thickness");
  const thicknessOutput = $("line-count-thickness-value");
  lineThickness.oninput = () => paintSizeSlider(lineThickness, thicknessOutput);
  lineThickness.onchange = () => command("options", {
    line_count_thickness: lineThickness.valueAsNumber,
  }).catch(() => {});
  const lineStroke = $("count-line-stroke");
  const strokeOutput = $("count-line-stroke-value");
  lineStroke.oninput = () => paintSizeSlider(lineStroke, strokeOutput);
  lineStroke.onchange = () => command("options", {
    count_line_stroke: lineStroke.valueAsNumber,
  }).catch(() => {});
  function renderOptions(data){
    if (document.activeElement !== lineStroke) lineStroke.value = data.count_line_stroke ?? 3;
    paintSizeSlider(lineStroke, strokeOutput);
    if (document.activeElement !== lineThickness) lineThickness.value = data.line_count_thickness ?? 3;
    paintSizeSlider(lineThickness, thicknessOutput);
    $("line-count-label-style").checked = Boolean(data.line_count_label_style);
    $("marker-glow").checked = Boolean(data.marker_glow_enabled);
    for (const [kind, value] of [["label",data.label_size_percent],["marker",data.marker_size_percent],["glow",data.marker_glow_percent ?? 45],["line-count",data.line_count_size_percent]]) {
      const input = $(kind + "-size-percent");
      if (document.activeElement !== input) input.value = value ?? 100;
      paintSizeSlider(input, $(kind + "-size-value"));
    }
    renderVideoLayers(data);
    const opacity=$("slowdown-opacity");
    opacity.disabled=!data.source;
    $("slowdown-enabled").disabled=!data.source;
    $("slowdown-enabled").checked=Number(data.slowdown_heatmap_opacity)>0;
    if(document.activeElement!==opacity||opacity.dataset.source!==data.source){
      opacity.value=data.slowdown_heatmap_opacity??0;
      opacity.dataset.source=data.source;
      $("slowdown-opacity-value").textContent=opacity.value+" %";
    }
    $("slowdown-status").textContent=data.speed_calibrated?(data.speed_approximate?"Calibrage approximatif à deux points.":"0 % masque la carte de chaleur."):"Mesurez un tronçon de route, puis cliquez sur Calibrer la vitesse.";
    const blur=$("setting-person-blur");if(!blur.disabled||!state.live?.source)blur.checked=Boolean(data.person_blur);blur.disabled=!data.source;if(document.activeElement!==$("quick-confidence"))$("quick-confidence").value=data.confidence??.15;if(document.activeElement!==$("setting-confidence"))$("setting-confidence").value=data.confidence??.15;$("quick-style").value=data.annotation_style||"Actuelle";$("setting-style").value=data.annotation_style||"Actuelle";const palette = data.annotation_palette || (data.annotation_red ? "rouge" : "vert");
    for (const id of ["quick-color", "setting-color"]) {
      const button = $(id);
      button.textContent = `Annotations : ${palette} vif`;
      button.style.backgroundColor = annotationPalettes[palette] || annotationPalettes.vert;
      button.style.color = "#0c151c";
    }
    const speedButton=$("quick-speed"), speedEnabled=Boolean(data.speed_labels);
    speedButton.setAttribute("aria-pressed",String(speedEnabled));
    speedButton.classList.toggle("green",speedEnabled);
    speedButton.classList.toggle("secondary",!speedEnabled);
    speedButton.textContent=speedEnabled?tr("Désactiver les labels de vitesse","Disable speed labels"):tr("Activer les labels de vitesse","Enable speed labels");
    for(const [id,key] of [["quick-labels","labels"],["setting-labels","labels"],["quick-traces","traces"],["setting-traces","traces"],["setting-crop","crop_click"]])$(id).checked=Boolean(data[key]);$("video-stream").classList.toggle("crop-enabled",Boolean(data.crop_click));$("speed-status").textContent=data.speed_calibrated?"Calibrage actif · vitesses en km/h disponibles.":"Aucun calibrage actif pour cette source.";
    const selected=new Set(data.selected_classes||[]);for(const [name] of classes){const node=$(`class-detect-${name}`);if(node)node.checked=selected.has(name)}
    const adaptive=data.adaptive||{};for(const [id,key] of [["camera-capacity","camera_vehicle_threshold"],["max-vehicles","max_vehicles"],["max-wait","max_wait"],["min-green","min_green"],["max-green","max_green"],["yellow-time","yellow_time"],["all-red-time","all_red_time"],["telegram-interval","telegram_reminder_interval"]])if(document.activeElement!==$(id)&&adaptive[key]!=null)$(id).value=adaptive[key];for(const [phase,id] of [["ETWT","phase-etwt"],["NTST","phase-ntst"],["ELWL","phase-elwl"],["NLSL","phase-nlsl"]])if($(id)&&!$(id).dataset.dirty&&adaptive.phase_green_times?.[phase]!=null)$(id).value=adaptive.phase_green_times[phase];if($("phase-yellow")&&document.activeElement!==$("phase-yellow"))$("phase-yellow").value=adaptive.yellow_time??5;if($("phase-all-red")&&document.activeElement!==$("phase-all-red"))$("phase-all-red").value=adaptive.all_red_time??2;if(document.activeElement!==$("camera-location"))$("camera-location").value=data.location||"";if(document.activeElement!==$("camera-lat"))$("camera-lat").value=data.latitude||"";if(document.activeElement!==$("camera-lon"))$("camera-lon").value=data.longitude||"";$("telegram-enabled").checked=state.telegramAlertsDraft===null?Boolean(adaptive.telegram_alerts_enabled):state.telegramAlertsDraft;if(state.telegramAlertsDraft!==null&&Boolean(adaptive.telegram_alerts_enabled)===state.telegramAlertsDraft)state.telegramAlertsDraft=null;
  }
  function countClassChecks(containerId,prefix,selected=[],red=false){const container=$(containerId);const icons={car:"🚗",truck:"🚚",motorcycle:"🏍️",person:"🚶",bus:"🚌"};container.innerHTML=classes.map(([key,label])=>`<label class="class-chip class-${key}"><input id="${prefix}-${key}" type="checkbox" ${selected.includes(key)?"checked":""} ${red?'style="accent-color:var(--red)"':''}><span class="class-icon" aria-hidden="true">${icons[key]}</span><span>${label}</span></label>`).join("")}

  async function refreshState(){try{const data=await request("/api/state");installState(data);$("connection").classList.toggle("offline",!data.source&&!data.running);return data}catch(error){$("connection").className="status-pill offline";$("connection").innerHTML="<i></i>API indisponible";return null}}
  function connectSocket(){if(analysisId)return;if(state.socket?.readyState===WebSocket.OPEN)return;const proto=location.protocol==="https:"?"wss":"ws";const socket=new WebSocket(`${proto}://${location.host}/api/live`);state.socket=socket;socket.onmessage=event=>{try{installState(JSON.parse(event.data))}catch{}};socket.onclose=()=>setTimeout(connectSocket,1300);socket.onerror=()=>socket.close()}

  let liveLineEdit = false;
  const editorImage = () => $(liveLineEdit ? "video-stream" : "editor-frame");
  function profileFrameSize(){const saved=state.profile?.size||[],active=state.live?.frame_size||[],img=editorImage();return Number(saved[0])>0&&Number(saved[1])>0?saved:Number(active[0])>0&&Number(active[1])>0?active:[img.naturalWidth||1,img.naturalHeight||1]}
  function getFrameGeometry(){const img=editorImage(),stage=$(liveLineEdit?"video-stage":"editor-stage"),canvas=$(liveLineEdit?"live-line-canvas":"editor-canvas");if(!img.naturalWidth||!img.naturalHeight||!stage.clientWidth)return null;const rect=canvas.getBoundingClientRect(),dpr=window.devicePixelRatio||1;if(!rect.width||!rect.height)return null;const backingScaleX=dpr,backingScaleY=dpr;const targetWidth=Math.round(rect.width*backingScaleX),targetHeight=Math.round(rect.height*backingScaleY);if(canvas.width!==targetWidth)canvas.width=targetWidth;if(canvas.height!==targetHeight)canvas.height=targetHeight;const imageRect=img.getBoundingClientRect(),ratio=Math.min(imageRect.width/img.naturalWidth,imageRect.height/img.naturalHeight),width=img.naturalWidth*ratio,height=img.naturalHeight*ratio;const x=imageRect.left-rect.left+(imageRect.width-width)/2,y=imageRect.top-rect.top+(imageRect.height-height)/2;const ctx=canvas.getContext("2d");ctx.setTransform(canvas.width/rect.width,0,0,canvas.height/rect.height,0,0);return {ctx,rect,width,height,x,y,scale:ratio,canvas,dpr}}
  function imagePointFromEvent(event){const geo=getFrameGeometry();if(!geo)return null;const x=event.clientX-geo.rect.left-geo.x,y=event.clientY-geo.rect.top-geo.y;if(x<0||y<0||x>geo.width||y>geo.height)return null;const [sourceWidth,sourceHeight]=profileFrameSize();return [x/geo.scale*sourceWidth/editorImage().naturalWidth,y/geo.scale*sourceHeight/editorImage().naturalHeight]}
  function toCanvas(point,geo){const [sourceWidth,sourceHeight]=profileFrameSize();return [geo.x+point[0]*(editorImage().naturalWidth/sourceWidth)*geo.scale,geo.y+point[1]*(editorImage().naturalHeight/sourceHeight)*geo.scale]}
  function drawEditor(){const geo=getFrameGeometry();if(!geo)return;const {ctx,canvas}=geo;ctx.clearRect(0,0,canvas.width,canvas.height);const size=state.profile?.size||[$("editor-frame").naturalWidth,$("editor-frame").naturalHeight];
    const polygon=(points,color,label,fill=true)=>{if(!points?.length)return;const p=points.map(point=>toCanvas(point,geo));if(p.length>1){ctx.beginPath();ctx.moveTo(...p[0]);p.slice(1).forEach(q=>ctx.lineTo(...q));if(points.length>=3)ctx.closePath();if(fill&&points.length>=3){ctx.fillStyle=color+"22";ctx.fill()}ctx.strokeStyle=color;ctx.lineWidth=3;ctx.stroke()}p.forEach(q=>{ctx.beginPath();ctx.arc(q[0],q[1],5,0,Math.PI*2);ctx.fillStyle="#f7fff5";ctx.fill();ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke()});ctx.fillStyle=color;ctx.font="bold 14px system-ui";ctx.fillText(label,p[0][0]+9,p[0][1]-9)};
    const dirs=liveLineEdit?{}:state.profile?.zones||{};for(const [direction,roles] of Object.entries(dirs))for(const [role,points] of Object.entries(roles||{}))if(points?.length>=3)polygon(points,state.selected?.name===`Voie ${direction} · ${role}`&&state.selected.kind==="approach"?"#ffffff":role==="in"?"#78f24a":"#39a5ff",`${direction} ${role.toUpperCase()}`,true);
    for(const [name,points] of Object.entries(liveLineEdit?{}:state.profile?.custom_zones||{}))polygon(points,state.selected?.kind==="zone"&&state.selected.name===name?"#ffffff":(state.profile.parking_zones||[]).includes(name)?"#39a5ff":(state.profile.named_zones||[]).includes(name)?"#72f000":"#ff4148",(state.profile.parking_zones||[]).includes(name)?`P · ${name}`:name,true);
    for(const [name,points] of Object.entries(state.profile?.count_lines||{}))polygon(points,state.selected?.kind==="line"&&state.selected.name===name?"#ffffff":"#72f000",name,false);
    if(state.draft.length){const preview=state.cursor&&(state.drawing||state.calibration)?[...state.draft,state.cursor]:state.draft;const isZone=$("draw-type").value!=="line";polygon(preview,state.calibration?"#ff5e65":"#ffd43b",state.calibration?`Calibrage ${state.draft.length}/${state.calibrationPointCount}`:`${$("draw-type").value==="line"?$("line-name").value:$("zone-name").value} · ${state.draft.length} point(s)`,isZone&&preview.length>=3)}
    const sizeLabel=`${size[0]||0} × ${size[1]||0}`;$("frame-size").textContent=size[0]?sizeLabel:"—";
  }
  function profileElements(){const list=$("zone-list"),profile=state.profile||{};const items=[];for(const [name,points] of Object.entries(profile.custom_zones||{})){const named=(profile.named_zones||[]).includes(name),forbidden=(profile.forbidden_zones||[]).includes(name);items.push({kind:"zone",name,points,tag:(profile.parking_zones||[]).includes(name)?"Parking":named&&forbidden?"Zone nommée + interdite":forbidden?"Zone interdite":named?"Zone nommée":"Zone personnalisée"})}for(const [name,points] of Object.entries(profile.count_lines||{}))items.push({kind:"line",name,points,tag:`Ligne · ${String(profile.count_line_directions?.[name]||"in").toUpperCase()}`});for(const [direction,roles] of Object.entries(profile.zones||{}))for(const [role,points] of Object.entries(roles||{}))if(points?.length>=3)items.push({kind:"approach",name:`Voie ${direction} · ${role}`,direction,role,points,tag:"Intersection"});
    list.innerHTML=items.length?items.map(item=>`<div class="zone-row ${state.selected?.kind===item.kind&&state.selected?.name===item.name?"active":""}" data-kind="${item.kind}" data-name="${esc(item.name)}"><span><b>${esc(item.name)}</b><small>${esc(item.tag)} · ${item.points?.length||0} points</small></span><span>›</span></div>`).join(""):`<div class="muted">Aucune zone ou ligne dans ce profil.</div>`;
    list.querySelectorAll(".zone-row").forEach(row=>row.onclick=()=>selectElement(row.dataset.kind,row.dataset.name));
    renderIllegalMovements(profile);
  }
  function renderIllegalMovements(profile) {
    const lines = Object.keys(profile.count_lines || {});
    $("illegal-pick").disabled = lines.length < 2;
    $("illegal-rules").replaceChildren(...(profile.illegal_movements || []).map(([start, end]) => {
      const row = document.createElement("div");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "button secondary small";
      remove.textContent = translated("Supprimer");
      remove.onclick = () => updateIllegalMovement(start, end, true);
      row.append(start + " → " + end + " ", remove);
      return row;
    }));
  }
  let savingIllegalMovement = false;
  let pickingIllegalMovement = false, illegalOrigin = null;
  function stopIllegalPicker() {
    pickingIllegalMovement = false;
    illegalOrigin = null;
    $("illegal-pick").setAttribute("aria-pressed", "false");
    $("illegal-pick-status").textContent = "";
  }
  $("illegal-pick").onclick = () => {
    if (pickingIllegalMovement) return stopIllegalPicker();
    if (savingIllegalMovement || state.drawing || state.calibration || !getFrameGeometry()) {
      return toast("Terminez le tracé en cours et affichez l’image de la caméra.", true);
    }
    pickingIllegalMovement = true;
    $("illegal-pick").setAttribute("aria-pressed", "true");
    $("illegal-pick-status").textContent = "Cliquez sur la ligne de départ dans l’image.";
  };
  window.addEventListener("keydown", event => {
    if (event.key === "Escape" && pickingIllegalMovement) stopIllegalPicker();
  });
  async function updateIllegalMovement(start, end, remove = false) {
    if (savingIllegalMovement || !state.profile) return;
    if (!start || !end || start === end) return toast("Sélectionnez deux lignes différentes.", true);
    const profile = structuredClone(state.profile);
    const rules = (profile.illegal_movements || []).filter(pair => pair[0] !== start || pair[1] !== end);
    profile.illegal_movements = remove ? rules : [...rules, [start, end]];
    savingIllegalMovement = true;
    try {
      await saveDrawingProfile(profile, profileFilename(), true);
      profileElements();
      toast("Règles de mouvement enregistrées.");
    } catch (error) {
      toast(error.message, true);
    } finally {
      savingIllegalMovement = false;
    }
  }
  async function loadEditor(){if(!state.live?.source){await refreshState()}try{state.profile=await request("/api/zones");setDrawingFields();profileElements();drawEditor();if(!state.profile.size?.[0]&&state.live?.frame_size)state.profile.size=state.live.frame_size;applyLanguage()}catch(e){toast(e.message,true)}}
  function setDrawingFields(keepName=false){const type=$("draw-type").value;$("zone-fields").hidden=type==="line";$("apply-zone-settings").hidden=type==="line";$("zone-name-field").hidden=type!=="custom";$("parking-option").hidden=type!=="custom";$("line-fields").hidden=type!=="line";$("approach-fields").hidden=type!=="approach";const custom=Object.keys(state.profile?.custom_zones||{}),lines=Object.keys(state.profile?.count_lines||{});if(type==="custom"&&!state.selected&&!keepName)$("zone-name").value=nextName("Z",custom.concat(lines));if(type==="line"&&!state.selected&&!keepName)$("line-name").value=nextName("L",lines.concat(custom));}
  function nextName(prefix,existing){const lower=new Set(existing.map(x=>x.toLowerCase()));let i=1;while(lower.has(`${prefix}${i}`.toLowerCase()))i++;return `${prefix}${i}`}
  function approachName(){return `Voie ${$("approach-direction").value} · ${$("approach-role").value}`}
  function loadZoneRules(name){
    const profile=state.profile||{};
    $("zone-parking").checked=(profile.parking_zones||[]).includes(name);
    $("zone-named").checked=(profile.named_zones||[]).includes(name);$("zone-forbidden").checked=(profile.forbidden_zones||[]).includes(name);$("zone-capacity").value=profile.zone_vehicle_thresholds?.[name]??20;$("zone-stop-delay").value=profile.stationary_thresholds?.[name]??6;$("zone-forbidden-delay").value=profile.forbidden_thresholds?.[name]??6;$("zone-forbidden-distance").value=profile.forbidden_distance_px?.[name]??30;countClassChecks("named-classes","named-class",profile.custom_zone_classes?.[name]||["car","motorcycle"]);countClassChecks("forbidden-classes","forbidden-class",profile.forbidden_zone_classes?.[name]||[],true);
  }
  for(const id of ["approach-direction","approach-role"]){
    $(id).onchange=()=>{state.selected=null;loadZoneRules(approachName());drawEditor()};
  }
  function selectElement(kind,name){state.selected={kind,name};state.draft=[];state.drawing=false;const profile=state.profile;
    if(kind==="zone"){$("draw-type").value="custom";$("zone-name").value=name}
    if(kind==="zone"||kind==="approach")loadZoneRules(name);
    if(kind==="line"){countClassChecks("line-classes","line-class",profile.count_line_classes?.[name]??classes.map(([key])=>key));$("draw-type").value="line";$("line-name").value=name;$("line-direction").value=profile.count_line_directions?.[name]||"in";$("line-wrong-way").checked=(profile.wrong_way_lines||[]).includes(name)}
    if(kind==="approach"){const [_,direction,role]=name.match(/^Voie ([NSEO]) · (in|out)$/)||[];if(direction){$("draw-type").value="approach";$("approach-direction").value=direction;$("approach-role").value=role}}
    setDrawingFields();profileElements();drawEditor();}
  $("draw-type").onchange=()=>{state.selected=null;state.draft=[];setDrawingFields();if($("draw-type").value==="approach")loadZoneRules(approachName());drawEditor()};
  ["zone-named","zone-forbidden"].forEach(id=>$(id).onchange=()=>{if($("draw-type").value==="approach"||$("zone-named").checked||$("zone-forbidden").checked)return;toast("Sélectionnez au moins une fonction pour une zone.",true)});
  const liveLineCanvas = $("live-line-canvas");
  const lineEditButton = $("edit-live-lines");
  const movementPickButton = $("pick-live-movement");
  let pickingMovement = false, movementOrigin = null, pendingMovementEdit = null;
  function closeMovementPicker() {
    pickingMovement=false; movementOrigin=null;
    movementPickButton.setAttribute("aria-pressed","false");
    $("pick-movement-status").textContent="";
  }
  movementPickButton.onclick = async () => {
    if (savingShape || shapeDrag) return;
    if (pickingMovement) {
      closeMovementPicker();
      await lineEditButton.onclick();
      return;
    }
    if (!liveLineEdit) await lineEditButton.onclick();
    if (!liveLineEdit) return;
    if (Object.keys(state.profile?.count_lines || {}).length < 2) {
      await lineEditButton.onclick();
      return toast(tr("Au moins deux lignes sont nécessaires.","At least two lines are required."),true);
    }
    pickingMovement=true; movementOrigin=null;
    movementPickButton.setAttribute("aria-pressed","true");
    $("pick-movement-status").textContent=translated("Clique sur la ligne de départ.");
  };
  function editorPointer(type, listener) {
    for (const canvas of [$("editor-canvas"), liveLineCanvas]) canvas.addEventListener(type, listener);
  }
  lineEditButton.onclick = async () => {
    if (shapeDrag || savingShape) return;
    if (!liveLineEdit) {
      if (!state.live?.source) return toast("Aucune source chargée",true);
      await loadEditor();
      if (!state.profile) return;
      state.drawing=false; state.calibration=false; state.draft=[]; state.selected=null;
    }
    if (liveLineEdit) closeMovementPicker();
    liveLineEdit = !liveLineEdit;
    liveLineCanvas.hidden = !liveLineEdit;
    lineEditButton.setAttribute("aria-pressed", String(liveLineEdit));
    if (liveLineEdit) drawEditor();
  };
  window.addEventListener("traffic-view-change", () => {
    if (location.hash !== "#live" && liveLineEdit) {
      cancelShapeDrag();
      closeMovementPicker();
      liveLineEdit=false;liveLineCanvas.hidden=true;
      lineEditButton.setAttribute("aria-pressed","false");
    }
  });
  $("video-stream").addEventListener("load", () => { if (liveLineEdit) drawEditor(); });
  new ResizeObserver(() => {if(liveLineEdit) drawEditor();}).observe($("video-stage"));
  let shapeDrag = null, savingShape = false;
  function editorShapes(profile) {
    const shapes = [
      ...Object.keys(profile?.count_lines || {}).map(name => ({kind:"line",name})),
      ...Object.keys(profile?.custom_zones || {}).map(name => ({kind:"zone",name})),
    ];
    for (const [direction, roles] of Object.entries(profile?.zones || {})) {
      for (const [role, points] of Object.entries(roles)) {
        if (points.length >= 3) shapes.push({kind:"approach",name:`Voie ${direction} · ${role}`,direction,role});
      }
    }
    return shapes;
  }
  function shapePoints(profile, shape) {
    if (shape.kind === "line") return profile.count_lines[shape.name];
    if (shape.kind === "zone") return profile.custom_zones[shape.name];
    return profile.zones[shape.direction][shape.role];
  }
  function shapeHit(event, linesOnly = liveLineEdit) {
    const geo = getFrameGeometry();
    if (!geo || !imagePointFromEvent(event)) return null;
    const x = event.clientX - geo.rect.left, y = event.clientY - geo.rect.top;
    const shapes = editorShapes(state.profile).filter(shape => !linesOnly || shape.kind==="line").map(shape => ({
      shape, pixels: shapePoints(state.profile, shape).map(point => toCanvas(point, geo))
    }));
    const distance = ([ax,ay],[bx,by]) => {
      const dx=bx-ax, dy=by-ay;
      const t=Math.max(0,Math.min(1,((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy || 1)));
      return Math.hypot(x-ax-t*dx,y-ay-t*dy);
    };
    let vertexHit = null, edgeHit = null, nearestVertex = 10, nearestEdge = 10, containing = null;
    for (const {shape,pixels} of shapes) {
      let inside = false;
      for (const [i,point] of pixels.entries()) {
        const d = Math.hypot(x-point[0], y-point[1]);
        if (d < nearestVertex) {nearestVertex=d;vertexHit={shape,vertex:i};}
        if (shape.kind === "line" && i === pixels.length-1) continue;
        const next = pixels[(i+1)%pixels.length];
        const edge = distance(point,next);
        if (edge < nearestEdge) {nearestEdge=edge;edgeHit={shape,vertex:null};}
        if ((point[1]>y)!==(next[1]>y) && x<(next[0]-point[0])*(y-point[1])/(next[1]-point[1])+point[0]) inside=!inside;
      }
      if (inside && shape.kind !== "line") containing={shape,vertex:null};
    }
    return vertexHit || edgeHit || containing;
  }
  editorPointer("pointerdown", event => {
    if (event.button !== 0 || state.drawing || state.calibration || savingShape || shapeDrag) return;
    if (pickingIllegalMovement && event.currentTarget === $("editor-canvas")) {
      const hit = shapeHit(event, true);
      if (!hit) return;
      const name = hit.shape.name;
      if (!illegalOrigin) {
        illegalOrigin = name;
        selectElement("line", name);
        $("illegal-pick-status").textContent = name + " → Cliquez sur une autre ligne pour l’arrivée.";
      } else if (name !== illegalOrigin) {
        const start = illegalOrigin;
        stopIllegalPicker();
        updateIllegalMovement(start, name);
      }
      return;
    }
    const hit = shapeHit(event);
    if (!hit) return;
    if (pickingMovement && event.currentTarget === liveLineCanvas) {
      const name=hit.shape.name;
      if (!movementOrigin) {
        movementOrigin=name;
        selectElement("line",name);
        $("pick-movement-status").textContent=translated("Clique sur la ligne d’arrivée.");
      } else if (movementOrigin !== name) {
        const route=movementOrigin+" → "+name;
        closeMovementPicker();
        lineEditButton.onclick();
        pendingMovementEdit=route;
        command("options",{layer_route:route}).catch(()=>{pendingMovementEdit=null;});
      }
      return;
    }
    selectElement(hit.shape.kind,hit.shape.name);
    const points = shapePoints(state.profile,hit.shape);
    shapeDrag={...hit,id:event.pointerId,origin:imagePointFromEvent(event),points,
      original:points.map(point=>point.slice()),client:[event.clientX,event.clientY],moved:false};
    event.currentTarget.setPointerCapture(event.pointerId);
  });
  editorPointer("pointermove",event => {
    const drag=shapeDrag;
    if (!drag || drag.id!==event.pointerId) {
      if (!state.drawing && !state.calibration) {
        const hit=shapeHit(event);
        event.currentTarget.style.cursor=hit ? (hit.vertex==null?"move":"grab") : "";
      }
      return;
    }
    if (!drag.moved && Math.hypot(event.clientX-drag.client[0],event.clientY-drag.client[1])<3) return;
    const geo=getFrameGeometry();
    if (!geo) return;
    const size=profileFrameSize();
    const pointer=[(event.clientX-geo.rect.left-geo.x)*size[0]/geo.width,
      (event.clientY-geo.rect.top-geo.y)*size[1]/geo.height];
    const affected=drag.vertex==null?drag.original:[drag.original[drag.vertex]];
    const delta=pointer.map((value,i)=>Math.max(-Math.min(...affected.map(p=>p[i])),
      Math.min(size[i]-Math.max(...affected.map(p=>p[i])),value-drag.origin[i])));
    drag.original.forEach((point,i)=>{
      if(drag.vertex==null || drag.vertex===i) drag.points[i]=point.map((value,j)=>value+delta[j]);
    });
    drag.moved=true;
    drawEditor();
  });
  function cancelShapeDrag() {
    if (!shapeDrag) return;
    const {points,original}=shapeDrag;
    shapeDrag=null;
    points.splice(0,points.length,...original);
    drawEditor();
  }
  editorPointer("pointercancel",cancelShapeDrag);
  editorPointer("lostpointercapture",cancelShapeDrag);
  editorPointer("pointerup",async event=>{
    const drag=shapeDrag;
    if (!drag || event.pointerId!==drag.id) return;
    shapeDrag=null;
    if (!drag.moved) return;
    const distinct=new Set(drag.points.map(point=>point.map(Math.round).join(","))).size;
    if(distinct < (drag.shape.kind==="line"?2:3)){
      drag.points.splice(0,drag.points.length,...drag.original);
      drawEditor();
      return;
    }
    savingShape=true;
    try {await saveDrawingProfile(state.profile);}
    catch(error){drag.points.splice(0,drag.points.length,...drag.original);toast(error.message,true);}
    finally{savingShape=false;profileElements();drawEditor();}
  });
  window.addEventListener("keydown",event=>{
    if ((!$("view-zones").classList.contains("active") && !liveLineEdit) || event.target.closest?.("input,select,textarea,[contenteditable=true]")) return;
    if (event.key==="Escape" && shapeDrag) cancelShapeDrag();
    if (event.key==="Delete" && !state.drawing && !state.calibration && state.selected && !shapeDrag && !savingShape && !pickingMovement && !event.repeat){
      event.preventDefault();
      $("delete-selected").click();
    }
  });
  $("editor-canvas").addEventListener("pointermove",event=>{if(!state.drawing&&!state.calibration)return;state.cursor=imagePointFromEvent(event);drawEditor()});$("editor-canvas").addEventListener("pointerleave",()=>{state.cursor=null;drawEditor()});
  $("editor-canvas").addEventListener("contextmenu",event=>{if(state.drawing||state.calibration){event.preventDefault();undoDrawingPoint()}});
  $("editor-canvas").addEventListener("pointerdown",event=>{if(savingShape||(!state.drawing&&!state.calibration))return;if(event.button!==0)return;const point=imagePointFromEvent(event);if(!point||(state.calibration&&state.draft.length>=state.calibrationPointCount))return;state.draft.push(point);state.cursor=null;drawEditor();if(!state.calibration&&$("draw-type").value==="line"&&state.draft.length===2)finishDrawing()});
  $("editor-canvas").addEventListener("dblclick",event=>{if(!state.drawing||$("draw-type").value==="line")return;event.preventDefault();if(state.draft.length>3&&Math.hypot(...state.draft.at(-1).map((value,index)=>value-state.draft.at(-2)[index]))<3)state.draft.pop();finishDrawing()});
  function undoDrawingPoint(){if(!state.drawing&&!state.calibration)return;if(!state.draft.length)return toast("Aucun point à annuler.");state.draft.pop();state.cursor=null;drawEditor()}
  $("undo-point").onclick=undoDrawingPoint;window.addEventListener("keydown",event=>{if(event.target.closest?.("input,select,textarea,[contenteditable=true]"))return;if((event.key==="Backspace"||event.key==="Delete"||((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="z"))&&(state.drawing||state.calibration)){event.preventDefault();undoDrawingPoint()}});
  $("start-drawing").onclick=()=>{state.drawing=true;state.calibration=false;state.draft=[];state.cursor=null;const creating=!state.selected;state.selected=null;setDrawingFields(creating);toast($("draw-type").value==="line"?"Cliquez deux points pour tracer la ligne.":"Cliquez les sommets sur l’image, puis cliquez sur Terminer.");};
  $("redraw-selected").onclick=()=>{if(!state.selected||!["zone","line","approach"].includes(state.selected.kind))return toast("Sélectionnez une zone, une ligne ou une voie.",true);state.drawing=true;state.calibration=false;state.draft=[];setDrawingFields();drawEditor();toast(`Redessinez ${state.selected.name}, puis cliquez sur Terminer le tracé.`)};
  $("finish-drawing").onclick=()=>finishDrawing();$("cancel-drawing").onclick=()=>{state.draft=[];state.cursor=null;state.drawing=false;state.calibration=false;drawEditor()};
  function profileFilename(){if(analysisId&&state.newCameraProfile)return state.newCameraProfile;const selected=analysisId?state.live?.profile_name:$("zone-profile-select").value;if(selected&&selected!=="Sans zones")return selected;let base=state.live?.source_name||"camera";base=base.replace(/\.[^.]+$/g,"").normalize("NFKD").replace(/[\u0300-\u036f]/g,"").replace(/[^a-zA-Z0-9_-]+/g,"_").replace(/^_+|_+$/g,"")||"camera";return analysisId?`${base}_${state.live?.camera_id||analysisId}_map.json`:`${base}_map.json`}
  async function saveDrawingProfile(profile,filename=profileFilename(),apply=false){
    if (profile.illegal_movements) {
      profile.illegal_movements = profile.illegal_movements.filter(pair =>
        pair.every(line => Object.hasOwn(profile.count_lines || {}, line)));
    }
    const result=await request("/api/zones",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({filename,profile})});
    await refreshState();
    if(analysisId){
      if(apply&&!result.applied){
        await command("load_profile",{profile:result.filename});
        result.applied=true;
      }
      if(result.applied){
        state.newCameraProfile=null;
        state.profile=await request("/api/zones");
        $("zone-profile-select").value=result.filename;
      }else{
        state.profile=profile;
        result.message="Brouillon sauvegardé. Cliquez sur Sauvegarder et appliquer pour l’activer.";
      }
      if(apply)await loadAssets();
      return result;
    }
    $("zone-profile-select").value=result.filename;
    $("profile-select").value=result.filename;
    await command("load_profile",{profile:result.filename});
    state.profile=await request("/api/zones");
    return result;
  }
  $("zone-parking").onchange=()=>{
    if($("zone-parking").checked){$("zone-named").checked=false;$("zone-forbidden").checked=false}
  };
  for(const id of ["zone-named","zone-forbidden"]){
    $(id).addEventListener("change",()=>{if($(id).checked)$("zone-parking").checked=false});
  }
  function writeZoneRules(profile,name){
    const parking=$("draw-type").value==="custom"&&$("zone-parking").checked;
    profile.parking_zones=(profile.parking_zones||[]).filter(item=>item!==name);
    if(parking)profile.parking_zones.push(name);
    profile.forbidden_distance_px ||= {};
    if(!parking && $("zone-forbidden").checked){
      const input=$("zone-forbidden-distance");
      if(input.value===""||!input.validity.valid) throw new Error("Indiquez une distance d’approche valide (0 ou plus).");
      profile.forbidden_distance_px[name]=input.valueAsNumber;
    }else delete profile.forbidden_distance_px[name];
    profile.named_zones=(profile.named_zones||[]).filter(item=>item!==name);profile.forbidden_zones=(profile.forbidden_zones||[]).filter(item=>item!==name);if(!parking&&$("zone-named").checked)profile.named_zones.push(name);if(!parking&&$("zone-forbidden").checked)profile.forbidden_zones.push(name);
      const selectedChecks=(prefix)=>classes.filter(([key])=>$(`${prefix}-${key}`)?.checked).map(([key])=>key);profile.custom_zone_classes=profile.custom_zone_classes||{};profile.forbidden_zone_classes=profile.forbidden_zone_classes||{};profile.stationary_thresholds=profile.stationary_thresholds||{};profile.zone_vehicle_thresholds=profile.zone_vehicle_thresholds||{};profile.forbidden_thresholds=profile.forbidden_thresholds||{};profile.custom_zone_classes[name]=selectedChecks("named-class");profile.forbidden_zone_classes[name]=selectedChecks("forbidden-class");if($("zone-named").checked){profile.stationary_thresholds[name]=Number($("zone-stop-delay").value);profile.zone_vehicle_thresholds[name]=Number($("zone-capacity").value)}else{delete profile.stationary_thresholds[name];if(!parking)delete profile.zone_vehicle_thresholds[name]}if(parking)profile.zone_vehicle_thresholds[name]=Number($("zone-capacity").value);if($("zone-forbidden").checked)profile.forbidden_thresholds[name]=Number($("zone-forbidden-delay").value);else delete profile.forbidden_thresholds[name];
  }
  function drawingName(profile, kind, previous) {
    const isLine = kind === "line";
    const existing = [...Object.keys(profile.count_lines || {}), ...Object.keys(profile.custom_zones || {})];
    const input = $(isLine ? "line-name" : "zone-name");
    const name = input.value.trim() || previous || nextName(isLine ? "L" : "Z", existing);
    if (name !== previous && (existing.some(item => item.toLowerCase() === name.toLowerCase() && item !== previous)
        || Object.hasOwn(Object.prototype, name) || /^Voie [NSEO] · (in|out)$/i.test(name)
        || (isLine && name.includes(" → ")))) {
      throw new Error("Choisissez un nom distinct et valide pour cet élément.");
    }
    return name;
  }
  function renameGeometry(profile, kind, previous, name) {
    if (!previous || previous === name) return;
    const keys = kind === "line"
      ? ["count_lines","count_line_directions","count_line_classes"]
      : ["custom_zones","custom_zone_classes","forbidden_zone_classes","stationary_thresholds",
         "zone_vehicle_thresholds","forbidden_thresholds","forbidden_distance_px"];
    for (const key of keys) {
      if (Object.hasOwn(profile[key] || {}, previous)) {
        profile[key][name] = profile[key][previous];
        delete profile[key][previous];
      }
    }
    const lists = kind === "line" ? ["wrong_way_lines"] : ["named_zones","forbidden_zones","parking_zones"];
    for (const key of lists) profile[key] = (profile[key] || []).map(item => item === previous ? name : item);
    if (kind === "line") {
      profile.illegal_movements = (profile.illegal_movements || []).map(pair =>
        pair.map(line => line === previous ? name : line));
    }
  }
  function writeLineRules(profile,name){
    (profile.count_line_directions??={})[name]=$("line-direction").value;
    (profile.count_line_classes??={})[name]=classes.filter(([key])=>$("line-class-"+key).checked).map(([key])=>key);
    profile.wrong_way_lines=(profile.wrong_way_lines||[]).filter(item=>item!==name);
    if($("line-wrong-way").checked)profile.wrong_way_lines.push(name);
  }
  $("apply-line-settings").onclick=async()=>{
    if (savingShape || shapeDrag) return;
    const selection=state.selected;
    if(selection?.kind!=="line"||!state.profile?.count_lines?.[selection.name])
      return toast(translated("Sélectionnez une ligne dans les éléments enregistrés."),true);
    savingShape=true;
    try{
      const profile=structuredClone(state.profile);
      const name=drawingName(profile,"line",selection.name);
      renameGeometry(profile,"line",selection.name,name);
      writeLineRules(profile,name);
      await saveDrawingProfile(profile,profileFilename(),true);
      selectElement("line",name);
      toast(translated("Réglages de la ligne enregistrés."));
    }catch(error){toast(error.message,true)}finally{savingShape=false}
  };
  async function finishDrawing(){if(savingShape||shapeDrag)return;const previousSelection=state.selected;const type=$("draw-type").value;if(state.calibration){if(state.calibrationSource!==state.live?.source){state.calibration=false;state.draft=[];drawEditor();return toast("La source a changé. Recommencez le calibrage.",true)}if(state.draft.length!==state.calibrationPointCount)return toast(`Le calibrage demande ${state.calibrationPointCount} points.`,true);
      const profile=structuredClone(state.profile||await request("/api/zones"));
      if(state.calibrationPointCount===2){
        const [a,b]=state.draft;
        const pixels=Math.hypot(b[0]-a[0],b[1]-a[1]);
        if(pixels<2)return toast("Choisissez deux repères distincts et suffisamment espacés.",true);
        const [width,height]=profileFrameSize();
        const scale=Number($("calibration-distance").value)/pixels;
        profile.speed_calibration={source_points:[[0,0],[width,0],[width,height],[0,height]],width_m:width*scale,length_m:height*scale,approximate:true};
      }else{
        profile.speed_calibration={source_points:state.draft,width_m:Number($("calibration-width").value),length_m:Number($("calibration-length").value)};
      }
      try{
      const result=await saveDrawingProfile(profile);
      state.calibration=false;
      state.draft=[];
      $("speed-calibration-details").hidden=true;
      showView("live");
      toast(result.message||"Calibrage enregistré. Réglez l’opacité de la carte de chaleur dans Affichage.");
    }catch(e){toast(e.message,true)}return}
    if(!state.drawing){toast("Cliquez d’abord sur Démarrer le dessin.",true);return}const points=state.draft;if(type==="line"&&points.length!==2)return toast("Une ligne doit avoir exactement deux points.",true);if(type!=="line"&&points.length<3)return toast("Une zone doit avoir au moins trois points.",true);if(type!=="line"&&$("zone-forbidden").checked&&($("zone-forbidden-distance").value===""||!$("zone-forbidden-distance").reportValidity()))return;
    savingShape=true;
    try {
      const profile=structuredClone(state.profile||await request("/api/zones"));
      let selection;
      if(type==="custom" || type==="line"){
        const kind=type==="line"?"line":"zone";
        const previous=previousSelection?.kind===kind?previousSelection.name:null;
        const name=drawingName(profile,kind,previous);
        renameGeometry(profile,kind,previous,name);
        if(kind==="line"){
          (profile.count_lines??={})[name]=points;
          writeLineRules(profile,name);
        }else{
          if(!$("zone-named").checked&&!$("zone-forbidden").checked&&!$("zone-parking").checked)
            return toast("Choisissez une fonction pour la zone.",true);
          (profile.custom_zones??={})[name]=points;
          writeZoneRules(profile,name);
        }
        selection={kind,name};
      }else{
        const direction=$("approach-direction").value,role=$("approach-role").value;
        ((profile.zones??={})[direction]??={in:[],out:[]})[role]=points;
        selection={kind:"approach",name:approachName()};
        writeZoneRules(profile,selection.name);
      }
      if(!profile.size?.[0])
        profile.size=state.live?.frame_size||[$("editor-frame").naturalWidth,$("editor-frame").naturalHeight];
      const result=await saveDrawingProfile(profile);
      state.draft=[];
      state.cursor=null;
      state.drawing=!previousSelection&&type!=="approach";
      if(state.drawing){
        state.selected=null;
        setDrawingFields();
        profileElements();
        drawEditor();
      }else selectElement(selection.kind,selection.name);
      toast(result.message||`${result.filename} mis à jour · fonctions actives.`);
    }catch(error){toast(error.message,true)}finally{savingShape=false}
  }
  $("delete-selected").onclick=async()=>{if(savingShape||shapeDrag)return;if(!state.selected)return toast("Sélectionnez un élément à supprimer.",true);const profile=structuredClone(state.profile),selected=state.selected;if(selected.kind==="zone"){delete profile.custom_zones[selected.name];profile.parking_zones=(profile.parking_zones||[]).filter(name=>name!==selected.name);for(const key of ["custom_zone_classes","forbidden_zone_classes","stationary_thresholds","zone_vehicle_thresholds","forbidden_thresholds","forbidden_distance_px"])delete profile[key]?.[selected.name];profile.named_zones=(profile.named_zones||[]).filter(x=>x!==selected.name);profile.forbidden_zones=(profile.forbidden_zones||[]).filter(x=>x!==selected.name)}else if(selected.kind==="line"){delete profile.count_lines[selected.name];delete profile.count_line_directions?.[selected.name];delete profile.count_line_classes?.[selected.name];profile.wrong_way_lines=(profile.wrong_way_lines||[]).filter(x=>x!==selected.name)}else{const match=selected.name.match(/^Voie ([NSEO]) · (in|out)$/);if(match){
      profile.zones[match[1]][match[2]]=[];
      for(const key of ["custom_zone_classes","forbidden_zone_classes","stationary_thresholds","zone_vehicle_thresholds","forbidden_thresholds","forbidden_distance_px"])delete profile[key]?.[selected.name];
      for(const key of ["named_zones","forbidden_zones"])profile[key]=(profile[key]||[]).filter(name=>name!==selected.name);
    }}savingShape=true;try{await saveDrawingProfile(profile);state.selected=null;toast("Élément supprimé et profil mis à jour.");profileElements();drawEditor()}catch(e){toast(e.message,true)}finally{savingShape=false}};
  $("save-zones").onclick=async()=>{if(!state.profile)return toast("Aucun profil actif.",true);const filename=window.trafficLanguage.prompt("Nom du profil de zones",profileFilename());if(filename===null)return;try{const result=await saveDrawingProfile(state.profile,filename.toLowerCase().endsWith(".json")?filename:`${filename}.json`,true);toast(result.message||`Profil sauvegardé et activé : ${result.filename}`);profileElements();drawEditor()}catch(e){toast(e.message,true)}};
  $("load-zones").onclick=async()=>{const name=$("zone-profile-select").value;if(!name)return toast("Sélectionnez un profil JSON.",true);try{await command("load_profile",{profile:name});state.newCameraProfile=null;await loadEditor()}catch{}};
  $("apply-zone-settings").onclick=async()=>{
    if (savingShape || shapeDrag) return;
    const selection=state.selected;
    if(!["zone","approach"].includes(selection?.kind))return toast("Sélectionnez une zone ou une voie.",true);
    if(selection.kind==="zone"&&!$("zone-parking").checked&&!$("zone-named").checked&&!$("zone-forbidden").checked)
      return toast("Choisissez une fonction pour la zone.",true);
    savingShape=true;
    try {
      const profile=structuredClone(state.profile);
      const name=selection.kind==="zone"?drawingName(profile,"zone",selection.name):selection.name;
      if(selection.kind==="zone")renameGeometry(profile,"zone",selection.name,name);
      writeZoneRules(profile,name);
      await saveDrawingProfile(profile,profileFilename(),true);
      selectElement(selection.kind,name);
      toast("Réglages de zone enregistrés.");
    } catch(error) { toast(error.message,true); }finally{savingShape=false}
  };
  $("new-profile").onclick=()=>{
    if(analysisId){
      if(!state.live?.source)return toast("Chargez la caméra avant de créer un profil.",true);
      const label=(state.live.source_name||"camera").replace(/\.[^.]+$/,"").replace(/[^a-zA-Z0-9_-]/g,"_");
      state.newCameraProfile=`${label}_${Date.now()}_${state.live.camera_id||analysisId}_map.json`;
    }
    state.profile={size:state.live?.frame_size||[0,0],zones:{N:{in:[],out:[]},S:{in:[],out:[]},E:{in:[],out:[]},O:{in:[],out:[]}},custom_zones:{},named_zones:[],custom_zone_classes:{},forbidden_zone_classes:{},forbidden_zones:[],stationary_thresholds:{},zone_vehicle_thresholds:{},forbidden_thresholds:{},count_lines:{},count_line_directions:{},wrong_way_lines:[],speed_calibration:null};state.selected=null;profileElements();drawEditor();toast("Profil vide créé. Dessinez puis sauvegardez.")};

  async function upload(kind,file){if(!file)return;const form=new FormData();form.append("file",file);try{const uploaded=await request(`/api/upload/${kind}`,{method:"POST",body:form});await refreshState();await loadAssets();if(kind==="video"){$("source-select").value=uploaded.filename;$("profile-select").value="Sans zones";$("zone-profile-select").value="Sans zones";await command("load_source",{source:uploaded.filename,profile:"Sans zones"});showView("live")}if(kind==="profile"){$("profile-select").value=uploaded.filename;$("zone-profile-select").value=uploaded.filename;await command("load_profile",{profile:uploaded.filename});await loadEditor()}toast(`${file.name} importé.`)}catch(e){toast(e.message,true)}}
  $("upload-video").onclick=()=>$("video-file").click();$("video-file").onchange=()=>upload("video",$("video-file").files[0]);$("upload-model").onclick=()=>$("model-file").click();$("model-file").onchange=()=>upload("model",$("model-file").files[0]);$("upload-profile").onclick=()=>$("profile-file").click();$("profile-file").onchange=()=>upload("profile",$("profile-file").files[0]);
  $("model-select").onchange=()=>command("select_model",{model:$("model-select").value});async function loadSelectedSource(){const source=$("source-select").value,profile=$("profile-select").value||"Sans zones";if(!source)return toast("Sélectionnez une vidéo ou une caméra.",true);await command("load_source",{source,profile})}$("load-source").onclick=loadSelectedSource;$("source-select").onchange=()=>loadSelectedSource().catch(()=>{});async function selectProfile(name){$("profile-select").value=name;$("zone-profile-select").value=name;if(state.live?.source){await command("load_profile",{profile:name});state.profile=await request("/api/zones");profileElements();drawEditor()}}$("profile-select").onchange=()=>selectProfile($("profile-select").value).catch(()=>{});if(!analysisId)$("zone-profile-select").onchange=()=>selectProfile($("zone-profile-select").value).catch(()=>{});$("use-url").onclick=()=>command("load_source",{source:$("source-url").value.trim(),profile:$("profile-select").value});$("start").onclick=()=>command("start");$("pause").onclick=()=>command("pause");$("reset").onclick=()=>command("reset");$("record").onclick=()=>command("record");$("send-alert").onclick=()=>command("manual_alert");$("refresh-state").onclick=refreshState;$("metrics-refresh").onclick=refreshState;
  async function loadSourceWithMatchingProfile(){const source=$("source-select").value;if(!source)return toast("Sélectionnez une vidéo ou une caméra.",true);const choice=$("profile-select").value||"Sans zones",asset=state.assets?.profiles.find(item=>item.name===choice),profile=choice==="Sans zones"||!state.assets||profileMatchesSource(asset?.source_name,source)?choice:"Sans zones";$("profile-select").value=profile;$("zone-profile-select").value=profile;await command("load_source",{source,profile});state.profile=await request("/api/zones");profileElements();drawEditor()}$("load-source").onclick=loadSourceWithMatchingProfile;$("source-select").onchange=()=>loadSourceWithMatchingProfile().catch(()=>{});
  $("video-stream").onclick=event=>{if(!state.live?.crop_click)return;const image=$("video-stream"),rect=image.getBoundingClientRect(),ratio=Math.min(rect.width/image.naturalWidth,rect.height/image.naturalHeight),width=image.naturalWidth*ratio,height=image.naturalHeight*ratio,left=rect.left+(rect.width-width)/2,top=rect.top+(rect.height-height)/2,viewX=(event.clientX-left)/ratio,viewY=(event.clientY-top)/ratio;if(viewX<0||viewY<0||viewX>image.naturalWidth||viewY>image.naturalHeight)return;const [sourceWidth,sourceHeight]=state.live.frame_size||[image.naturalWidth,image.naturalHeight];command("select_track",{x:viewX*sourceWidth/image.naturalWidth,y:viewY*sourceHeight/image.naturalHeight}).catch(()=>{})};

  const lastSlowdownOpacity=new Map();
  const videoLayerFields = [...$("video-layers").querySelectorAll("[data-layer]")];
  const videoLayerLegends = {
    off: "",
    speed: settings => `Bleu 0 · vert ~${settings.speed_max / 2} · rouge ≥ ${settings.speed_max} km/h. Surface calibrée.`,
    paths: "Vert · parcours suivis pendant la période.",
    acceleration: settings => `Bleu ≤ −${settings.acceleration_max} · vert 0 · rouge ≥ +${settings.acceleration_max} m/s². Carte fluide ${settings.route ? "entre les deux lignes" : "sur la surface calibrée"}.`,
    stop: settings => `Bleu faible · vert ~${settings.stop_max / 2} · rouge ≥ ${settings.stop_max} s. Arrêt estimé à ${settings.stop_speed} km/h ou moins.`,
    occupancy: settings => `Bleu faible · vert ~${settings.occupancy_max / 2} · rouge ≥ ${settings.occupancy_max} %. Part du temps observé avec présence.`,
  };
  let movementGeometry;
  let movementSource;
  let movementRefresh = 0;
  function renderVideoLayers(data) {
    const source = JSON.stringify([data.source, data.profile_name, data.video_layer_lines]);
    if (source !== movementSource) {
      movementSource = source;
      movementGeometry = undefined;
      movementRefresh = 0;
    }
    const syncGuide = current => {
      window.renderMovementGuide(
        {...current, video_layer_geometry: movementGeometry},
        (route, points) => command("options", {movement_for: route, movement_points: points}).catch(() => {})
      );
      if (pendingMovementEdit && current.video_layer?.route === pendingMovementEdit && !$("movement-draw").disabled) {
        pendingMovementEdit=null;
        $("movement-draw").click();
      }
    };
    syncGuide(data);
    if (data.video_layer?.route && Date.now() >= movementRefresh) {
      movementRefresh = Date.now() + 3000;
      request("/api/zones").then(profile => {
        if (source !== movementSource) return;
        movementGeometry = profile.count_lines || {};
        if (state.live) syncGuide(state.live);
      }).catch(() => {});
    }
    const settings = data.video_layer || {};
    const lines = data.video_layer_lines || [];
    const choices = {
      lane: data.video_layer_lanes || [],
      route: lines.flatMap(from => lines.filter(to => to !== from).map(to => from + " → " + to)),
    };
    for (const field of videoLayerFields) {
      const key = field.dataset.layer;
      if (choices[key] && field.dataset.choices !== JSON.stringify(choices[key])) {
        field.replaceChildren(new Option(key === "lane" ? "Toutes" : "Tous", ""),
          ...choices[key].map(value => new Option(value, value)));
        field.dataset.choices = JSON.stringify(choices[key]);
      }
      const group = field.closest("[data-layer-for]");
      if (group) group.hidden = !group.dataset.layerFor.split(" ").includes(settings.mode);
      field.disabled = !data.source || (key === "route" && !["paths", "acceleration"].includes(settings.mode)) || Boolean(group?.hidden);
      if (document.activeElement !== field && settings[key] != null) field.value = settings[key];
    }
    const movementRoute = $("live-movement-route");
    const movementPeriod = $("live-movement-period");
    const signature = JSON.stringify(choices.route);
    if (movementRoute.dataset.choices !== signature) {
      movementRoute.replaceChildren(new Option(tr("Choisir un trajet", "Choose a movement"), ""),
        ...choices.route.map(route => new Option(route, route)));
      movementRoute.dataset.choices = signature;
    }
    movementRoute.value = settings.route || "";
    movementRoute.disabled = !data.source || !choices.route.length;
    movementPeriod.value = settings.seconds || 60;
    movementPeriod.disabled = !movementRoute.value;
    const movement = $("live-movement-results");
    const movementStats = data.video_layer_movement || {};
    const counts = movementStats.classes || {};
    const showSeconds = value => Number.isFinite(value)
      ? value.toLocaleString(window.trafficLanguage.locale(), {maximumFractionDigits: 1}) + " s" : "—";
    if (movementRoute.value) {
      const rows = ["car", "motorcycle", "truck", "bus", "bicycle"]
        .filter(name => name !== "bicycle" || counts[name])
        .map(name => [esc(displayClass(name)), String(counts[name]?.count || 0), showSeconds(counts[name]?.mean_seconds)]);
      const open = movement.querySelector("details")?.open;
      movement.innerHTML = '<div data-movement-class-chart></div>' +
        '<p>' + tr("Temps moyen de parcours", "Mean travel time") + ' · <b>' +
        showSeconds(movementStats.mean_seconds) + '</b></p>' +
        '<details' + (open ? ' open' : '') + '><summary>' + translated("Détail par classe") + '</summary>' +
        table([tr("Classe", "Class"), tr("Nombre", "Count"), tr("Temps moyen", "Mean time")], rows) + '</details>' +
        '<small class="muted">' + tr("Les deux franchissements doivent être dans la période.",
          "Both crossings must be within the selected period.") + '</small>';
      renderClassRose(movement.querySelector("[data-movement-class-chart]"),
        Object.entries(counts).map(([name,item]) => [name,item.count]), movementRoute.value,
        movementPeriod.selectedOptions[0]?.textContent || "", translated("Volume total"),
        translated("Aucun trajet sur cette période."));
    } else {
      movement.textContent = choices.route.length
        ? tr("Sélectionne deux lignes pour afficher le comptage.", "Select two lines to display counts.")
        : tr("Au moins deux lignes sont nécessaires.", "At least two lines are required.");
    }
    $("video-layer-opacity").textContent = (settings.opacity ?? 60) + " %";
    const requiresCalibration = ["speed", "stop", "acceleration"].includes(settings.mode);
    $("video-layer-legend").textContent = requiresCalibration && (!data.speed_calibrated || data.speed_approximate)
      ? "Calibrez la chaussée à quatre points pour afficher cette couche."
      : (typeof videoLayerLegends[settings.mode] === "function"
        ? videoLayerLegends[settings.mode](settings) : videoLayerLegends[settings.mode] || "");
  }
  $("live-movement-route").onchange = event =>
    command("options", {layer_route: event.target.value}).catch(() => {});
  $("live-movement-period").onchange = event =>
    command("options", {layer_seconds: Number(event.target.value)}).catch(() => {});
  for (const field of videoLayerFields) {
    field.addEventListener("change", () => {
      const key = field.dataset.layer;
      if (field.type === "number" && (!field.value || !field.reportValidity())) return;
      const value = ["opacity", "seconds"].includes(key) || field.type === "number" ? Number(field.value) : field.value;
      command("options", {["layer_" + key]: value}).catch(() => {});
    });
  }
  $("video-layers").querySelector('[data-layer="opacity"]').addEventListener("input", event => {
    $("video-layer-opacity").textContent = event.target.value + " %";
  });

  $("slowdown-enabled").onchange=event=>{
    const slider=$("slowdown-opacity"), source=slider.dataset.source;
    if(!source)return;
    if(Number(slider.value)>0)lastSlowdownOpacity.set(source,Number(slider.value));
    command("options",{slowdown_heatmap_opacity:event.target.checked?(lastSlowdownOpacity.get(source)||60):0,slowdown_source:source}).catch(()=>{});
  };
  $("slowdown-opacity").oninput=event=>{$("slowdown-opacity-value").textContent=event.target.value+" %"};
  $("slowdown-opacity").onchange=event=>{
    command("options",{slowdown_heatmap_opacity:Number(event.target.value),slowdown_source:event.target.dataset.source}).catch(()=>{});
  };

  $("quick-speed").onclick=async event=>{
    const button=event.currentTarget;
    const enabled=button.getAttribute("aria-pressed")==="true";
    button.disabled=true;
    try{await command("options",{speed_labels:!enabled})}catch{}finally{button.disabled=false}
  };

  function collectOptions(){return {confidence:Number($("setting-confidence").value||$("quick-confidence").value),classes:classes.filter(([key])=>$(`class-detect-${key}`).checked).map(([key])=>key),annotation_style:$("setting-style").value,labels:$("setting-labels").checked,traces:$("setting-traces").checked,crop_click:$("setting-crop").checked}}
  let optionsTimer;function saveOptions(){clearTimeout(optionsTimer);optionsTimer=setTimeout(()=>command("options",collectOptions()).catch(()=>{}),200)}
  ["quick-confidence","setting-confidence"].forEach(id=>$(id).onchange=()=>{if(id==="quick-confidence")$("setting-confidence").value=$(id).value;else $("quick-confidence").value=$(id).value;saveOptions()});["quick-style","setting-style"].forEach(id=>$(id).onchange=()=>{$("quick-style").value=$(id).value;$("setting-style").value=$(id).value;saveOptions()});
  ["quick-color","setting-color"].forEach(id => $(id).onclick = () => {
    const choices = Object.keys(annotationPalettes);
    const current = state.live?.annotation_palette || (state.live?.annotation_red ? "rouge" : "vert");
    return command("options", {annotation_palette: choices[(choices.indexOf(current)+1)%choices.length]}).catch(() => {});
  });
  ["quick-labels","setting-labels","quick-traces","setting-traces","setting-crop"].forEach(id=>$(id).onchange=()=>{const map={"quick-labels":"setting-labels","setting-labels":"quick-labels","quick-traces":"setting-traces","setting-traces":"quick-traces"};if(map[id])$(map[id]).checked=$(id).checked;$("video-stream").classList.toggle("crop-enabled",$("setting-crop").checked);saveOptions()});
  countClassChecks("line-classes","line-class",classes.map(([key])=>key));
  countClassChecks("detect-classes","class-detect",["car","truck","motorcycle","person","bus"]);classes.forEach(([name])=>$(`class-detect-${name}`).onchange=saveOptions);countClassChecks("named-classes","named-class",["car","motorcycle"]);countClassChecks("forbidden-classes","forbidden-class",[],true);
  $("setting-color").textContent="Annotations : vert vif";$("telegram-enabled").onchange=async()=>{const enabled=$("telegram-enabled").checked;state.telegramAlertsDraft=enabled;try{await command("save_config",{telegram_alerts_enabled:enabled});const updated=await refreshState();if(updated&&Boolean(updated.adaptive?.telegram_alerts_enabled)===enabled)state.telegramAlertsDraft=null;$("telegram-enabled").checked=enabled}catch{state.telegramAlertsDraft=null;await refreshState()}};

  $("camera-capacity").onchange = async () => {
    const input = $("camera-capacity");
    if (!input.value || !input.reportValidity()) return;
    await command("save_config", {camera_vehicle_threshold: input.valueAsNumber})
      .then(() => toast("Seuil de la caméra enregistré."))
      .catch(() => {});
  };
  $("save-settings").onclick=()=>command("save_config",{camera_vehicle_threshold:Number($("camera-capacity").value),max_vehicles:Number($("max-vehicles").value),max_wait:Number($("max-wait").value),min_green:Number($("min-green").value),max_green:Number($("max-green").value),yellow_time:Number($("yellow-time").value),all_red_time:Number($("all-red-time").value),phase_green_times:{ETWT:Number($("phase-etwt").value||20),NTST:Number($("phase-ntst").value||20),ELWL:Number($("phase-elwl").value||10),NLSL:Number($("phase-nlsl").value||10)},telegram_reminder_interval:Number($("telegram-interval").value),telegram_alerts_enabled:$("telegram-enabled").checked,camera_location:$("camera-location").value}).then(()=>{if(analysisId){$("settings-status").textContent="Réglages enregistrés.";return}const lat=Number($("camera-lat").value),lon=Number($("camera-lon").value);if(Number.isFinite(lat)&&Number.isFinite(lon))return command("camera_location",{latitude:lat,longitude:lon,place:$("camera-location").value});$("settings-status").textContent="Réglages enregistrés."}).catch(()=>{});
  $("calibrate-speed").onclick=()=>{
    const details=$("speed-calibration-details");
    details.hidden=!details.hidden;
    if(!details.hidden)$("calibration-width").focus();
  };
  function beginSpeedCalibration(pointCount){
    if(!state.live?.source)return toast("Chargez une vidéo ou une caméra avant le calibrage.",true);
    const inputs=pointCount===2?["calibration-distance"]:["calibration-width","calibration-length"];
    if(!inputs.every(id=>$(id).reportValidity()))return;
    state.calibrationPointCount=pointCount;
    state.calibration=true;
    state.calibrationSource=state.live.source;
    state.drawing=false;
    state.draft=[];
    showView("zones");
    toast(pointCount===2?"Cliquez les deux repères, puis Terminer le tracé.":"Cliquez les quatre coins dans l’ordre. Les deux premiers doivent délimiter la largeur. Puis cliquez sur Terminer le tracé.");
  }
  $("start-speed-calibration").onclick=()=>beginSpeedCalibration(4);
  $("start-distance-calibration").onclick=()=>beginSpeedCalibration(2);

  function renderAssets(kind,nodeId){const node=$(nodeId),items=state.assets?.[kind]||[];node.innerHTML=items.length?items.map(item=>`<div class="asset-row"><div><b>${esc(item.name)}</b><small>${kind==="profiles"?`${esc(item.source_name||"Source non identifiée")} · `:""}${kind==="profiles"?`${(item.size/1024).toFixed(1)} Ko`:`${(item.size/1048576).toFixed(1)} Mo`}</small></div><span>${kind==="videos"?`<button class="button green small" data-load-video="${esc(item.name)}">Charger</button>`:""}${kind==="models" && /\.pt$/i.test(item.name)?`<button class="button secondary small" data-export-model="${esc(item.name)}">${exportLabels()[0]}</button>`:""}<button class="button secondary small" data-rename-kind="${item.kind}" data-name="${esc(item.name)}">Renommer</button><button class="button danger small" data-delete-kind="${item.kind}" data-name="${esc(item.name)}">Supprimer</button></span></div>`).join(""):`<p class="muted">Aucun fichier disponible.</p>`}
  const exportLabels = () => ({
    fr:["Convertir en TensorRT","Conversion et validation sur","Moteur prêt","Échec de la conversion","Un moteur existe déjà pour ce GPU.","Une conversion est déjà en cours.","Un GPU NVIDIA compatible CUDA est requis."],
    en:["Convert to TensorRT","Exporting and validating on","Engine ready","Export failed","An engine already exists for this GPU.","An export is already running.","A CUDA-capable NVIDIA GPU is required."],
    pt:["Converter para TensorRT","A converter e validar em","Motor pronto","Falha na conversão","Já existe um motor para esta GPU.","Já existe uma conversão em curso.","É necessária uma GPU NVIDIA compatível com CUDA."],
  }[localStorage.getItem("tricolor-language")] || ["Convertir en TensorRT","Conversion et validation sur","Moteur prêt","Échec de la conversion","Un moteur existe déjà pour ce GPU.","Une conversion est déjà en cours.","Un GPU NVIDIA compatible CUDA est requis."]);
  let lastExport = "";
  function renderModelExport(job) {
    const [button,running,ready,failed] = exportLabels();
    for (const node of document.querySelectorAll("[data-export-model]")) {
      node.disabled = job.status === "running";
      node.textContent = button;
    }
    const output = $("model-export-status");
    if (job.status === "running") output.textContent = running + " " + job.gpu + " · " + job.source;
    else if (job.status === "completed") output.textContent = ready + " · " + job.output;
    else if (job.status === "failed") output.textContent = failed + " · " + job.source;
    else output.textContent = "";
  }
  async function pollModelExport() {
    if (location.hash !== "#library") return;
    try {
      const job = await request("/api/model-export");
      renderModelExport(job);
      const signature = job.status + ":" + job.output;
      if (job.status === "completed" && lastExport !== signature) {
        lastExport = signature;
        await loadAssets();
        await refreshState();
        renderModelExport(job);
      }
    } catch {}
  }
  $("asset-models").addEventListener("click", async event => {
    const button = event.target.closest("[data-export-model]");
    if (!button || button.disabled) return;
    button.disabled = true;
    try {
      const job = await request("/api/model-export/" + encodeURIComponent(button.dataset.exportModel), {method:"POST"});
      renderModelExport(job);
    } catch (error) {
      const labels = exportLabels();
      $("model-export-status").textContent = labels[({exists:4,busy:5,cuda_required:6})[error.message]] || labels[3];
      button.disabled = false;
    }
  });
  setInterval(pollModelExport, 2500);
  async function loadAssets(){try{state.assets=await request("/api/assets");renderAssets("videos","asset-videos");renderAssets("profiles","asset-profiles");renderAssets("models","asset-models");if(state.live)fillMediaSelectors(state.live);document.querySelectorAll("[data-load-video]").forEach(button=>button.onclick=async()=>{const source=button.dataset.loadVideo,profile=state.assets.profiles.find(item=>profileMatchesSource(item.source_name,source))?.name||"Sans zones";$("source-select").value=source;$("profile-select").value=profile;$("zone-profile-select").value=profile;try{await command("load_source",{source,profile});showView("live")}catch(error){toast(error.message,true)}});document.querySelectorAll("[data-rename-kind]").forEach(button=>button.onclick=async()=>{const old=button.dataset.name,ext=old.includes(".")?old.slice(old.lastIndexOf(".")):"",typed=window.trafficLanguage.prompt("Nouveau nom (conservez l’extension)",old);if(typed===null||typed===old)return;const name=typed.includes(".")?typed:`${typed}${ext}`;try{await request(`/api/assets/${button.dataset.renameKind}/${encodeURIComponent(old)}`,{method:"PATCH",headers:{"Content-Type":"application/json"},body:JSON.stringify({name})});toast("Fichier renommé.");await loadAssets();await refreshState()}catch(error){toast(error.message,true)}});document.querySelectorAll("[data-delete-kind]").forEach(button=>button.onclick=async()=>{const name=button.dataset.name;if(!window.trafficLanguage.confirm(`Supprimer définitivement ${name} ?`))return;try{await request(`/api/assets/${button.dataset.deleteKind}/${encodeURIComponent(name)}`,{method:"DELETE"});toast("Fichier supprimé.");await loadAssets();await refreshState()}catch(error){toast(error.message,true)}});applyLanguage()}catch(error){toast(error.message,true)}}$("refresh-assets").onclick=loadAssets;

  async function loadRecordings(){try{const items=await request("/api/recordings");const node=$("recording-list");node.innerHTML=items.length?items.map(item=>`<div class="recording"><span><b>${esc(item.name)}</b><small>${(item.size/1048576).toFixed(1)} Mo · ${new Date(item.modified*1000).toLocaleString(window.trafficLanguage.locale())}</small></span><span><button class="button secondary small" data-play="${esc(item.name)}">Lire</button> <a class="button green small" href="${analysisApi(`/api/recordings/${encodeURIComponent(item.name)}/play?download=true`)}">Télécharger</a> <button class="button danger small" data-delete="${esc(item.name)}">Supprimer</button></span></div>`).join(""):`<p class="muted">Aucun enregistrement disponible.</p>`;node.querySelectorAll("[data-play]").forEach(button=>button.onclick=()=>{const player=$("recording-player");player.onerror=()=>toast("Lecture impossible. La conversion vidéo a échoué.",true);player.src=analysisApi(`/api/recordings/${encodeURIComponent(button.dataset.play)}/play`);player.load();player.play().catch(error=>toast(error.message||"Lecture vidéo indisponible.",true))});node.querySelectorAll("[data-delete]").forEach(button=>button.onclick=async()=>{if(!window.trafficLanguage.confirm(`${tr("Supprimer définitivement","Delete permanently")} ${button.dataset.delete} ?`))return;try{await request(`/api/recordings/${encodeURIComponent(button.dataset.delete)}`,{method:"DELETE"});const player=$("recording-player");player.pause();player.removeAttribute("src");player.load();await loadRecordings();toast("Enregistrement supprimé.")}catch(error){toast(error.message,true)}});applyLanguage()}catch(e){toast(e.message,true)}}$("refresh-recordings").onclick=loadRecordings;

  const reportDialog=$("report-dialog");$("report-close").onclick=()=>reportDialog.close();
  const reportBar=(label,value,max,color)=>{const n=Math.max(0,Number(value)||0),width=max?Math.max(n?2:0,Math.min(100,n/max*100)):0;return `<div class="report-bar-row"><span>${esc(label)}</span><i><em style="width:${width}%;background:${color}"></em></i><b>${n}</b></div>`};
  let analyticsPending = false;
  let analyticsSignature = "";
  async function refreshLineAnalytics() {
    if (location.hash !== "#metrics" || analyticsPending) return;
    analyticsPending = true;
    const target = $("metrics-analytics");
    try {
      const data = await request("/api/line-analytics");
      const signature = JSON.stringify([data.source, data.started_at, Math.floor(data.duration_seconds || 0), data.lines, data.line_passages?.length]);
      if (signature === analyticsSignature || target.contains(document.activeElement)) return;
      analyticsSignature = signature;
      const filters = Object.fromEntries([...target.querySelectorAll("select,input")].map(node => [node.name, node.type === "checkbox" ? node.checked : node.value]));
      const historyOpen = target.querySelector("details")?.open;
      target.replaceChildren();
      renderLineAnalytics(data, target, filters);
      if (historyOpen && target.querySelector("details")) target.querySelector("details").open = true;
      if (!target.firstChild) target.textContent = "Aucune ligne de comptage sur la source active.";
    } catch (error) {
      if (!target.firstChild) target.textContent = error.message;
    } finally {
      analyticsPending = false;
    }
  }
  setInterval(refreshLineAnalytics, 2500);

  function renderReportDistribution(report) {
    const grid = $("report-content").querySelector(".report-chart-grid");
    const distribution = document.createElement("section");
    distribution.className = "panel";
    grid.before(distribution);
    const widgets = window.TrafficWidgets;
    const lang = window.trafficLanguage.language();
    const bins = Object.entries(report.class_detection_minutes || {}).flatMap(([t, classes]) =>
      Object.entries(classes).filter(([, count]) => count > 0).map(([cls, count]) => ({t: Number(t), cls, count})));
    const totals = Object.entries(report.class_detection_frames || {})
      .filter(([, count]) => count > 0).map(([cls, count]) => ({cls, count}));
    const records = bins.length ? bins : totals;
    const classes = [...new Set(records.map(record => record.cls))];
    const options = {lang, classes, t0: 0, t1: Math.max(60, Number(report.duration_seconds) || 0),
      brand: false, hideZero: true, step: 60};
    if (bins.length) {
      grid.firstElementChild.remove();
      widgets.stacked(distribution, bins, {...options, title: translated("Image entière · répartition des objets"),
        footer: translated("Détections cumulées par minute vidéo · un objet peut être compté sur plusieurs images.")});
    } else if (totals.length) {
      grid.firstElementChild.remove();
      widgets.rose(distribution, totals, {...options, title: translated("Image entière · volume par classe"),
        subtitle: translated("Rapport ancien · totaux disponibles sans répartition temporelle.")});
    } else {
      distribution.remove();
    }
    const events = [...(report.events || [])].sort((a, b) =>
      (Date.parse(a.timestamp) || 0) - (Date.parse(b.timestamp) || 0));
    const panel = grid.lastElementChild;
    const counts = new Map();
    for (const event of events) counts.set(event.type, (counts.get(event.type) || 0) + 1);
    const date = new Intl.DateTimeFormat(window.trafficLanguage.locale(), {dateStyle:"medium",timeStyle:"long"});
    panel.innerHTML = `<h3>${esc(translated("Alertes par type"))} · ${events.length}</h3>` +
      [...counts].map(([type, count]) => `<p>${esc(translated(type || "Événement"))} · <b>${count}</b></p>`).join("") +
      (events.length ? `<h3>${esc(translated("Chronologie des événements"))}</h3><div class="report-events">` +
        events.map(event => {
          const timestamp = Date.parse(event.timestamp);
          const position = Number.isFinite(event.video_seconds) ? ` · ${event.video_seconds.toFixed(1)} s` : "";
          return `<div><b>${esc(translated(event.type || "Événement"))} · ${esc(displayClass(event.class || ""))}</b>
            <small>${esc(Number.isFinite(timestamp) ? date.format(timestamp) : "—")}${position} · ${esc(event.line || event.zone || "—")} · #${esc(event.track_id ?? "—")}</small>${alertVideoLink(event)}</div>`;
        }).join("") + "</div>" : `<p>${esc(translated("Aucun événement confirmé pendant cette analyse."))}</p>`);
  }
  function renderLineAnalytics(report, target = $("report-content"), filters = {}) {
    const lines = Object.entries(report.lines || {});
    if (!lines.length) return;
    const panel = document.createElement("section");
    panel.className = "panel";
    panel.innerHTML = `<h3>Passages par ligne et classe</h3>
      <div class="grid2"><label class="field-label">Ligne<select name="line" data-line></select></label>
      <label class="field-label">Intervalle<select name="interval" data-interval>
      <option value="60">1 min</option><option value="300" selected>5 min</option>
      <option value="900">15 min</option><option value="3600">1 h</option></select></label></div>
      <div class="grid2"><label class="field-label">Début (secondes)<input name="from" type="number" min="0" step="any" placeholder="0"></label>
      <label class="field-label">Fin (secondes)<input name="to" type="number" min="0" step="any" placeholder="Fin de la session"></label></div>
      <div class="grid2">
      <label class="field-label">Classe<select name="class"><option value="">Toutes</option></select></label>
      <label class="field-label">Sens<select name="direction"><option value="">IN et OUT</option><option value="in">IN</option><option value="out">OUT</option></select></label>
      <label class="check"><input type="checkbox" name="wrong"> Contresens uniquement</label></div>
      <div data-results></div><section data-routes-section hidden>
      <h4>Flux de traversée entre lignes</h4>
      <label class="field-label">Classe des trajets<select name="routeClass"><option value="">Toutes les classes</option></select></label>
      <div data-line-routes></div></section><button class="button secondary" data-export>Exporter les passages (CSV)</button>`;
    target.prepend(panel);
    const selector = panel.querySelector("[data-line]");
    for (const [name] of lines) selector.add(new Option(name, name));
    const interval = panel.querySelector("[data-interval]");
    const results = panel.querySelector("[data-results]");
    const download = panel.querySelector("[data-export]");
    const history = Array.isArray(report.line_passages) ? report.line_passages : null;
    const sessionDuration = Number(report.duration_seconds) || 0;
    const fromInput = panel.querySelector('[name="from"]');
    const toInput = panel.querySelector('[name="to"]');
    const classFilter = panel.querySelector('[name="class"]');
    const routeClass = panel.querySelector('[name="routeClass"]');
    panel.querySelector("[data-routes-section]").hidden = !history;
    const directionFilter = panel.querySelector('[name="direction"]');
    const wrongFilter = panel.querySelector('[name="wrong"]');
    for (const name of [...new Set((history || []).map(event => event.vehicle_class))].sort()) {
      classFilter.add(new Option(displayClass(name), name));
      routeClass.add(new Option(displayClass(name), name));
    }
    classFilter.disabled = directionFilter.disabled = wrongFilter.disabled = !history;
    wrongFilter.checked = Boolean(filters.wrong);
    for (const node of [selector, interval, fromInput, toInput, classFilter, routeClass, directionFilter]) {
      if (filters[node.name] && (node.tagName !== "SELECT" || [...node.options].some(option => option.value === filters[node.name]))) node.value = filters[node.name];
    }
    fromInput.disabled = toInput.disabled = !history;
    const elapsed = seconds => [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, Math.floor(seconds) % 60]
      .map(value => String(value).padStart(2, "0")).join(":");
    let passages = [];
    function update() {
      const line = {...report.lines[selector.value]};
      const from = Math.min(sessionDuration, Math.max(0, fromInput.valueAsNumber || 0));
      const to = toInput.value === "" ? sessionDuration : Math.min(sessionDuration, Math.max(from, toInput.valueAsNumber || 0));
      const duration = to - from;
      const inPeriod = event => event.elapsed_seconds >= from &&
        (event.elapsed_seconds < to || (toInput.value === "" && event.elapsed_seconds === to));
      const classMatches = event => !classFilter.value || event.vehicle_class === classFilter.value;
      passages = history?.filter(event => event.line === selector.value && inPeriod(event) && classMatches(event)
        && (!directionFilter.value || event.direction === directionFilter.value)
        && (!wrongFilter.checked || event.wrong_way)) || [];
      if (history && (fromInput.value !== "" || toInput.value !== "" || classFilter.value || directionFilter.value || wrongFilter.checked)) {
        line.in_total = line.out_total = 0;
        line.in_by_class = Object.create(null);
        line.out_by_class = Object.create(null);
        for (const event of passages) {
          line[event.direction + "_total"]++;
          const counts = line[event.direction + "_by_class"];
          counts[event.vehicle_class] = (counts[event.vehicle_class] || 0) + 1;
        }
      }
      const incoming = Number(line.in_total) || 0;
      const outgoing = Number(line.out_total) || 0;
      const total = incoming + outgoing;
      const stats = [["Passages", total], ["Entrées", incoming], ["Sorties", outgoing]];
      const classNames = new Set([...Object.keys(line.in_by_class || {}), ...Object.keys(line.out_by_class || {})]);
      const classRows = [...classNames].map(name => {
        const a = Number(line.in_by_class?.[name] || 0), b = Number(line.out_by_class?.[name] || 0);
        return `<tr><td>${esc(displayClass(name))}</td><td>${reportBar("IN",a,Math.max(1,incoming,outgoing),"#57a9ff")}</td><td>${reportBar("OUT",b,Math.max(1,incoming,outgoing),"#b279ff")}</td><td>${total ? ((a+b)*100/total).toFixed(1) : "—"} %</td></tr>`;
      }).join("");
      results.innerHTML = `<div class="report-stats">${stats.map(([label,value]) =>
        `<article><small>${label}</small><b>${value.toLocaleString(window.trafficLanguage.locale())}</b></article>`).join("")}</div>
        <p>Débit moyen ${duration ? (total * 3600 / duration).toFixed(1) : "—"} passages/h · Solde IN − OUT ${incoming-outgoing}
        · ${total ? (incoming*100/total).toFixed(1) + " % d’entrées" : "Aucun passage"}
        · ${incoming === outgoing ? "Sens équilibrés" : incoming > outgoing ? "Entrées dominantes" : "Sorties dominantes"}</p>
        ${classRows ? `<table class="line-report-table"><thead><tr><th>Classe</th><th>IN</th><th>OUT</th><th>Part</th></tr></thead><tbody>${classRows}</tbody></table>` : ""}`;
      download.disabled = !history;
      if (!history) {
        results.insertAdjacentHTML("beforeend", "<p>Historique horodaté indisponible pour cette analyse.</p>");
        return;
      }
      const lastByTrack = new Map();
      const routes = new Map();
      const journeys = [];
      for (const event of history) {
        if (!Number.isInteger(event.track_id) || event.track_id < 0) continue;
        const previous = lastByTrack.get(event.track_id);
        if (previous && previous.line !== event.line && previous.elapsed_seconds < event.elapsed_seconds
            && previous.line === selector.value && previous.direction === "in"
            && inPeriod(previous) && inPeriod(event) && (!routeClass.value || event.vehicle_class === routeClass.value)) {
          const label = `${previous.line} IN → ${event.line} ${event.direction.toUpperCase()}`;
          routes.set(label, (routes.get(label) || 0) + 1);
          journeys.push([label, previous, event]);
        }
        lastByTrack.set(event.track_id, event);
      }
      const ranked = [...routes].sort((a,b) => b[1]-a[1]);
      panel.querySelector("[data-line-routes]").innerHTML = `<p>Depuis l’entrée sur ${esc(selector.value)} vers la prochaine ligne observée. Filtres appliqués ici : période et classe.</p>
        ${ranked.length ? ranked.map(([label,count]) => reportBar(label,count,ranked[0][1],"#57a9ff")).join("")
          : "<p>Aucun trajet identifiable sur cette période.</p>"}
        ${journeys.length ? `<details><summary>Derniers trajets horodatés</summary><div class="table-wrap">${table(
          ["Trajet","Classe","Entrée vidéo","Passage suivant","Suivi"],
          journeys.slice(-100).reverse().map(([label,a,b]) => [esc(label),esc(displayClass(b.vehicle_class)),
            elapsed(a.elapsed_seconds),elapsed(b.elapsed_seconds),String(b.track_id)]))}</div></details>` : ""}`;
      const step = Number(interval.value);
      const bins = Array.from({length: Math.ceil(duration / step)}, () => ({in: 0, out: 0}));
      for (const event of passages) {
        const bucket = bins[Math.floor((event.elapsed_seconds - from) / step)];
        if (bucket) bucket[event.direction]++;
      }
      const scale = bins.reduce((max, bin) => Math.max(max, bin.in, bin.out), 1);
      const peak = bins.reduce((best, bin, index) =>
        best < 0 || bin.in + bin.out > bins[best].in + bins[best].out ? index : best, -1);
      const wrong = passages.filter(event => event.wrong_way);
      results.insertAdjacentHTML("beforeend", `<h4>Flux par intervalle · temps dans la vidéo</h4>
        <p><span class="line-in">●</span> Entrées · <span class="line-out">●</span> Sorties</p>
        <div class="line-report-plot">${bins.map((bin,index) => {
          const time = elapsed(from+index*step);
          return `<div class="line-report-bin" title="${time} · IN ${bin.in} · OUT ${bin.out}">
            <div class="line-report-bars"><i style="height:${bin.in*100/scale}%"></i><i style="height:${bin.out*100/scale}%"></i></div><small>${time}</small></div>`;
        }).join("")}</div>
        <p>${peak >= 0 && passages.length ? `Période de pointe ${elapsed(from+peak*step)}–${elapsed(Math.min(to,from+(peak+1)*step))} · ${bins[peak].in+bins[peak].out} passages` : "Aucun passage sur la période."}</p>
        <p>${line.wrong_way_alert_enabled ? `Contresens à vérifier ${wrong.length}${passages.length ? ` · ${(wrong.length*100/passages.length).toFixed(1)} % des passages` : ""}` : "Détection du contresens désactivée sur cette ligne."}</p>
        ${passages.length ? `<details><summary>Historique · ${passages.length} passages</summary>
          <div class="line-report-history">${passages.slice(0,100).map(event => `<div>${elapsed(event.elapsed_seconds)} · ${esc(event.vehicle_class)} · ${esc(event.direction.toUpperCase())}${event.wrong_way ? " · Contresens à vérifier" : ""}</div>`).join("")}</div>
          ${passages.length > 100 ? "<p>100 premiers passages affichés. Le CSV contient l’historique complet.</p>" : ""}</details>` : ""}`);
    }
    for (const control of [selector, interval, fromInput, toInput, classFilter, routeClass, directionFilter, wrongFilter]) {
      control.onchange = update;
    }
    download.onclick = () => {
      const cell = value => {
        const text = String(value ?? "");
        return '"' + (/^[\s]*[=+\-@]/.test(text) ? "'" : "") + text.replaceAll('"','""') + '"';
      };
      const rows = [["Session", "Source", "Lieu", "Ligne", "Temps vidéo (s)", "Classe", "Sens", "Contresens", "Suivi"],
        ...passages.map(event => [report.started_at, report.source, report.camera_location, event.line,
          event.elapsed_seconds.toFixed(3), event.vehicle_class, event.direction.toUpperCase(), event.wrong_way ? "Oui" : "Non", event.track_id ?? ""])];
      const url = URL.createObjectURL(new Blob(["\uFEFF", rows.map(row => row.map(cell).join(";")).join("\r\n")],
        {type: "text/csv;charset=utf-8"}));
      const link = document.createElement("a");
      link.href = url;
      link.download = `passages-${selector.value}.csv`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    };
    update();
  }

  function renderReport(report){const summary=report.summary||{},lines=report.lines||{},zones=report.zones||[],classes=report.class_detection_frames||{},events=report.events||[],maxLine=Math.max(1,...Object.values(lines).flatMap(line=>[Number(line.in_total)||0,Number(line.out_total)||0])),maxClass=Math.max(1,...Object.values(classes).map(Number));$("report-title").textContent=`${report.source||"Vidéo"} · rapport`;
    $("report-content").innerHTML=`<div class="report-meta">${esc(report.camera_location||"Lieu non renseigné")} · ${esc(report.zone_profile||"Sans zones")}<br>${esc(report.started_at||"Début inconnu")} → ${esc(report.completed_at||"Fin inconnue")} · ${Number(report.duration_seconds||0).toFixed(1)} s · ${(Number(report.processed_frames)||0).toLocaleString()} images</div>
    <div class="report-stats"><article><small>Traversées comptées</small><b>${Number(summary.total_crossings||0)}</b></article><article><small>Arrêts confirmés</small><b>${Number(summary.stop_events||0)}</b></article><article><small>Alertes ZT</small><b>${Number(summary.forbidden_zone_events||0)}</b></article><article><small>Vitesse moyenne</small><b>${summary.average_speed_kmh==null?"—":`${Number(summary.average_speed_kmh).toFixed(1)} km/h`}</b></article><article><small>Inférence moyenne / pic</small><b>${Number(summary.mean_inference_fps||0).toFixed(1)} / ${Number(summary.peak_inference_fps||0).toFixed(1)} FPS</b></article></div>
    <div class="report-chart-grid"><section class="panel"><h3>Détections par classe · somme des images</h3>${Object.entries(classes).length?Object.entries(classes).map(([name,value])=>reportBar(name,value,maxClass,"var(--green)")).join(""):`<p class="muted">Aucune détection comptabilisée.</p>`}</section><section class="panel"><h3>Comptage par ligne et sens</h3>${Object.entries(lines).length?Object.entries(lines).map(([name,line])=>`<div class="report-line"><b>${esc(name)}</b>${reportBar("IN",line.in_total,maxLine,"var(--green)")}${reportBar("OUT",line.out_total,maxLine,"var(--violet)")}<small>IN : ${esc(Object.entries(line.in_by_class||{}).map(([k,v])=>`${k} ${v}`).join(" · ")||"—")}<br>OUT : ${esc(Object.entries(line.out_by_class||{}).map(([k,v])=>`${k} ${v}`).join(" · ")||"—")}</small></div>`).join(""):`<p class="muted">Aucune ligne de comptage.</p>`}</section><section class="panel"><h3>Occupation des zones</h3>${zones.length?zones.map(zone=>`<div class="report-line"><b>${esc(zone.name)}</b>${reportBar("Objets max.",zone.max_objects_in_frame,Math.max(1,...zones.map(item=>Number(item.max_objects_in_frame)||0)),"var(--yellow)")}${reportBar("Séjour max. (s)",zone.max_dwell_seconds,Math.max(1,...zones.map(item=>Number(item.max_dwell_seconds)||0)),"var(--red)")}<small>${zone.named?"ZN":""}${zone.named&&zone.forbidden?" · ":""}${zone.forbidden?"ZT":""}</small></div>`).join(""):`<p class="muted">Aucune zone personnalisée.</p>`}</section><section class="panel"><h3>Événements confirmés (${events.length})</h3>${events.length?`<div class="report-events">${events.map(event=>`<div><b>${esc(event.type||"Événement")} · ${esc(event.class||"classe inconnue")}</b><small>${esc(event.timestamp||"")} · ${esc(event.zone||event.line||"")} · ${Number(event.seconds||0).toFixed(1)} s · #${esc(event.track_id??"—")}</small>${alertVideoLink(event)}</div>`).join("")}</div>`:`<p class="muted">Aucun événement confirmé pendant cette analyse.</p>`}</section></div>`;
    $("report-content").insertAdjacentHTML("beforeend",`<section class="panel"><h3>Ralentissements par voie</h3>${slowdownTable(report.slowdowns)}</section>`);
    renderReportDistribution(report);
    renderLineAnalytics(report);
    const country = window.trafficCountry?.get();
    if (country) {
      const meta = $("report-content").querySelector(".report-meta");
      meta.prepend(document.createTextNode(window.trafficCountry.label(country) + " · "));
    }
    window.trafficLanguage.refresh();
    if (!reportDialog.open) reportDialog.showModal();
  }
  async function loadReports(){try{const items=await request("/api/reports"),node=$("report-list");node.innerHTML=items.length?items.map(item=>`<div class="recording"><span><b>${esc(item.name.replace(/\.json$/i,""))}</b><small>${(item.size/1024).toFixed(1)} Ko · ${new Date(item.modified*1000).toLocaleString(window.trafficLanguage.locale())}</small></span><span class="report-actions"><button class="button green small" data-report-view="${esc(item.name)}">Ouvrir / graphiques</button><a class="button secondary small" href="${esc(analysisApi(item.url))}">JSON</a><button class="button secondary small" data-report-send="${esc(item.name)}">Telegram</button><button class="button danger small" data-report-delete="${esc(item.name)}">Supprimer</button></span></div>`).join(""):`<p class="muted">Aucun rapport. Un rapport est créé quand l’analyse d’une vidéo atteint sa fin.</p>`;
    node.querySelectorAll("[data-report-view]").forEach(button=>button.onclick=async()=>{try{renderReport(await request(`/api/reports/${encodeURIComponent(button.dataset.reportView)}/content`))}catch(error){toast(error.message,true)}});
    node.querySelectorAll("[data-report-send]").forEach(button=>button.onclick=async()=>{try{const result=await request(`/api/reports/${encodeURIComponent(button.dataset.reportSend)}/telegram`,{method:"POST"});toast(result.message||"Rapport envoyé sur Telegram.")}catch(error){toast(error.message,true)}});
    node.querySelectorAll("[data-report-delete]").forEach(button=>button.onclick=async()=>{if(!window.trafficLanguage.confirm(`Supprimer définitivement ce rapport et sa synthèse Markdown ?`))return;try{await request(`/api/reports/${encodeURIComponent(button.dataset.reportDelete)}`,{method:"DELETE"});await loadReports();toast("Rapport supprimé.")}catch(error){toast(error.message,true)}});
  }catch(error){toast(error.message,true)}}
  $("metrics-refresh").onclick=refreshState;window.addEventListener("resize",drawEditor);
  $("refresh-history-view")?.addEventListener("click",()=>document.querySelector("#history-frame")?.contentWindow?.postMessage({type:"refresh-history"},location.origin));
  $("language-select").onchange=()=>{window.trafficLanguage.setLanguage($("language-select").value);applyLanguage()};
  const accent=localStorage.getItem("tricolor-accent")||"green";document.body.dataset.accent=accent;$("accent-select").value=accent;$("accent-select").onchange=()=>{document.body.dataset.accent=$("accent-select").value;localStorage.setItem("tricolor-accent",$("accent-select").value)};const fontSize=localStorage.getItem("tricolor-font-size")||"100";document.body.style.zoom=String(Number(fontSize)/100);$("font-size-select").value=fontSize;$("font-size-select").onchange=()=>{document.body.style.zoom=String(Number($("font-size-select").value)/100);localStorage.setItem("tricolor-font-size",$("font-size-select").value)};
  applyLanguage();refreshState().then(connectSocket);loadAssets();setInterval(()=>{if(state.socket?.readyState!==WebSocket.OPEN)refreshState()},4500);if(navNames[location.hash.slice(1)])showView(location.hash.slice(1));
  const archiveUrl=new URLSearchParams(location.search).get("archive");
  function openSessionReport(url) {
    if (typeof url !== "string" || !/^\/api\/(?:analysis-archives\/[^/?#]+\/[^/?#]+|reports\/[^/?#]+\/content)$/.test(url)) return;
    request(url).then(renderReport).catch(error=>toast(translated(error.message),true));
  }
  const historyFrame = $("history-frame");
  window.addEventListener("message", event => {
    if (event.origin === location.origin && event.source === historyFrame?.contentWindow && event.data?.type === "open-session-report") {
      openSessionReport(event.data.url);
    }
  });
  openSessionReport(archiveUrl);
})();
