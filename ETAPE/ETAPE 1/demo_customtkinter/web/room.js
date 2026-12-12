"use strict";
const message = document.getElementById("message");
const feeds = document.getElementById("feeds");
const cards = new Map();
const selectedCamera = new URLSearchParams(location.search).get("camera");
let scrolled = false;

async function request(url, options) {
  const response = await fetch(url, {cache:"no-store",signal:AbortSignal.timeout(options?.method?95000:6000), ...options});
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Commande impossible.");
  return data;
}

function post(url, body) {
  return request(url, {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
}

function addButton(nav, label, action) {
  const button=document.createElement("button");
  button.textContent=label;
  button.onclick=async()=>{
    button.disabled=true;
    message.textContent="";
    try { await action(); await refresh(); }
    catch(error){message.textContent=error.message;}
    finally{button.disabled=false;}
  };
  nav.append(button);
  return button;
}

function addLink(nav, url, text) {
  const link=document.createElement("a");
  link.href=url;
  link.textContent=text;
  nav.append(link);
}

function updatePreview(image, api, running) {
  image.dataset.running=String(running);
  if(image.dataset.previewStarted)return;
  image.dataset.previewStarted="true";
  let currentUrl;
  let needsFrame=true;
  async function readFrame(){
    if(!image.isConnected){
      if(currentUrl)URL.revokeObjectURL(currentUrl);
      return;
    }
    const active=image.dataset.running==="true";
    if(active||needsFrame){
      try{
        const response=await fetch(api+"/frame.jpg?max_side=640",{cache:"no-store",signal:AbortSignal.timeout(2500)});
        if(response.ok){
          const frame=await response.blob();
          if(image.isConnected){
            const nextUrl=URL.createObjectURL(frame);
            image.src=nextUrl;
            if(currentUrl)URL.revokeObjectURL(currentUrl);
            currentUrl=nextUrl;
            needsFrame=active;
          }
        }
      }catch{}
    }
    setTimeout(readFrame,active?350:900);
  }
  setTimeout(readFrame,Math.random()*250);
}

function renderCard(camera, item) {
  let card=cards.get(camera.id);
  const analysisId=item?.id||"";
  const phase=item?.preparing?"preparing":item?.failed?"failed":item?"ready":"idle";
  const hasSource=String(Boolean(camera.source));
  if(!card||card.dataset.analysis!==analysisId||card.dataset.hasSource!==hasSource||card.dataset.phase!==phase){
    const previous=card;
    card=document.createElement("article");
    card.className="feed";
    card.id="camera-"+camera.id;
    card.dataset.analysis=analysisId;
    card.dataset.hasSource=hasSource;
    card.dataset.phase=phase;
    card.classList.toggle("selected", camera.id===selectedCamera);
    card.innerHTML='<header><h2></h2><small class="profile"></small></header><img alt="Flux de la caméra" hidden><footer><small class="stats"></small><small class="status"></small><nav class="actions"></nav></footer>';
    const nav=card.querySelector("nav");
    if(item&&phase==="ready"){
      const api="/api/analyses/"+encodeURIComponent(item.id);
      const workspace="/?analysis="+encodeURIComponent(item.id);
      const image=card.querySelector("img");
      image.hidden=false;
      const run=addButton(nav,"Démarrer",()=>post(api+"/control",{action:run.dataset.action,payload:{}}));
      run.className="run primary";
      for(const [hash,label] of [["live","Flux"],["zones","Zones et lignes"],["metrics","Métriques"],["alerts","Alertes"],["settings","Paramètres"],["recordings","Vidéos et rapports"]]){
        addLink(nav,workspace+"#"+hash,label);
      }
      addButton(nav,"Terminer",async()=>{
        if(!window.trafficLanguage.confirm("Terminer cette analyse et conserver son rapport ?"))return;
        await request(api,{method:"DELETE"});
        await loadArchives();
      });
    }else if(camera.source&&phase!=="preparing"){
      addButton(nav,phase==="failed"?"Réessayer":"Créer un écran",()=>post("/api/analyses",{camera_id:camera.id})).className="create primary";
    }
    addLink(nav,"/camera-map?edit="+encodeURIComponent(camera.id),"Modifier sur la carte");
    cards.set(camera.id,card);
    if(previous)previous.replaceWith(card);else feeds.append(card);
  }
  card.querySelector("h2").textContent=camera.name;
  const savedProfile=camera.profile||"Sans zones";
  card.querySelector(".profile").textContent=camera.source ? camera.source+" · "+savedProfile : "Source à définir sur la carte";
  const assignmentChanged=item?.profile && (item.profile!==savedProfile || (item.source_option && item.source_option!==camera.source));
  card.querySelector(".stats").textContent=phase==="preparing"?"Préparation du moteur…":phase==="failed"?"Préparation interrompue":item
    ? `${item.running?"En cours":"À l’arrêt"} · ${item.objects} objets · ${item.alerts} alertes · ${Number(item.fps).toFixed(1)} FPS`
    : "Écran non démarré";
  card.querySelector(".status").textContent=assignmentChanged
    ? "Affectation modifiée sur la carte. Elle sera appliquée au prochain démarrage."
    : item?.status||"";
  const run=card.querySelector(".run");
  if(run){
    updatePreview(card.querySelector("img"),"/api/analyses/"+encodeURIComponent(item.id),item.running);
    run.dataset.action=item.running?"pause":"start";
    run.textContent=item.running?"Pause":"Démarrer";
  }
  if(!scrolled&&camera.id===selectedCamera){
    requestAnimationFrame(()=>card.scrollIntoView({block:"nearest"}));
    scrolled=true;
  }
}

let refreshing=false;
const supervisionCountry = document.getElementById("supervision-country");
trafficCountry.useLinkCountry();
let countryCameraIds = new Set();
let archiveCountry = null;
trafficCountry.watch(supervisionCountry, () => {
  refresh();
});
async function refresh() {
  if(refreshing)return;
  refreshing=true;
  try {
    const [analysisResult, map]=await Promise.all([
      request("/api/analyses").then(items => ({items}), error => ({items: [], error})),
      request("/api/cameras")
    ]);
    const analyses = analysisResult.items;
    const country = trafficCountry.get();
    const cameras = (map.cameras || []).filter(camera =>
      !country || country === (camera.country || "unknown"));
    countryCameraIds = new Set(cameras.map(camera => camera.id));
    if (archiveCountry !== country) {
      archiveCountry = country;
      if (document.getElementById("archives").parentElement.open) loadArchives();
    }
    const visible=new Set(cameras.map(camera=>camera.id));
    const byCamera=new Map(analyses.map(item=>[item.camera_id,item]));
    for(const [id, card] of cards){
      if(!visible.has(id)){card.remove();cards.delete(id);}
    }
    document.getElementById("empty").hidden=cameras.length>0;
    document.getElementById("empty").textContent = country
      ? "Aucune caméra attribuée à " + trafficCountry.label(country) + "."
      : "Aucune caméra enregistrée sur la carte.";
    cameras.forEach(camera=>renderCard(camera,byCamera.get(camera.id)));
    message.textContent = analysisResult.error ? "État des analyses temporairement indisponible." : "";
  }catch(error){document.getElementById("empty").hidden=true;message.textContent=error.message;}
  finally{refreshing=false;}
}

async function loadArchives(){
  const archive=document.getElementById("archives");
  try{
    const reports=await request("/api/analysis-archives");
    archive.replaceChildren(...reports.filter(report=>
      (!selectedCamera || report.camera_id === selectedCamera) &&
      (!trafficCountry.get() || countryCameraIds.has(report.camera_id))
    ).map(report=>{
      const row=document.createElement("li"), link=document.createElement("a");
      const query = new URLSearchParams({archive: report.url});
      if (report.session_id) query.set("session", report.session_id);
      link.href="/?"+query+"#history";
      link.target="_blank";link.rel="noopener";
      link.textContent=[report.source,report.profile,report.completed_at,`${report.frames} images · Ouvrir`].filter(Boolean).join(" · ");
      row.append(link);
      return row;
    }));
  }catch(error){message.textContent=error.message;}
}
document.getElementById("archives").parentElement.addEventListener("toggle",event=>{if(event.currentTarget.open)loadArchives()});
refresh();
setInterval(refresh,2200);
