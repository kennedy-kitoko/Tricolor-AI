(() => {
    const {cameraState, iconFile} = window.trafficCameraAlerts;
    const esc=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const counts=obj=>Object.entries(obj||{}).filter(([,v])=>Number(v)>0).map(([k,v])=>`${esc(k)} ${Number(v)}`).join(' · ')||'aucun';
    const cameraSvg='<svg class="camera-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M4 7.5h3l1.6-2h6.8l1.6 2h3A2 2 0 0 1 22 9.5v8a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-8a2 2 0 0 1 2-2Z" fill="currentColor"/><circle cx="12" cy="13.5" r="4" fill="#17300b"/><circle cx="12" cy="13.5" r="2.2" fill="#d9ffad"/></svg>';
    function renderIncidentEvidence(incidents = [], api = "/api") {
      const labels = {stop:"Véhicule immobilisé", warning:"Zone interdite", "zone-approach":"Approche d’une zone interdite", wrong_way:"Contresens", wait:"Attente maximale atteinte",
        "slowdown":"Ralentissement persistant", "capacity-frame":"Seuil de congestion atteint", "capacity-zone":"Zone nommée saturée", "capacity-parking":"Parking complet"};
      return incidents.map(event => {
        const label = labels[event.kind];
        if (!label) return "";
        const href = event.image ? api + "/evidence/" + encodeURIComponent(event.image) : "";
        const detail = [event.class, event.zone, event.kind === "zone-approach" && Number.isFinite(event.distance_m) ? `≈ ${event.distance_m} m` : "", Number.isFinite(event.capacity) ? `${event.present} / ${event.capacity} véhicules` : ""].filter(Boolean).join(" · ");
        return `<article class="map-incident">
          <div><img src="/web/icons/${iconFile(event.kind)}.png?v=zone-icon-swap-1" alt="" width="18" height="18"> <b>${label}</b></div>
          ${href ? `<a href="${esc(href)}" target="_blank" rel="noopener" aria-label="Ouvrir la capture"><img class="map-incident-image" src="${esc(href)}" alt="${label} · capture de l’infraction" loading="lazy"></a>`
            : '<small>Capture en préparation</small>'}
          <small>${esc(detail)}${event.seconds > 0 ? ` · ${Number(event.seconds).toFixed(1)} s` : ""}</small>
        </article>`;
      }).join("") || '<small>Aucune infraction active</small>';
    }
    function feedApi(feed){return feed?.analysis_id?"/api/analyses/"+encodeURIComponent(feed.analysis_id):"/api"}
    const previewLoops=new WeakSet();
    function startPopupPreview(popup){
      const image=popup?.getElement()?.querySelector('img[data-preview-url]');
      if(!image||previewLoops.has(image))return;
      previewLoops.add(image);
      let currentUrl;
      async function update(){
        if(!image.isConnected){
          if(currentUrl)URL.revokeObjectURL(currentUrl);
          previewLoops.delete(image);
          return;
        }
        try{
          const response=await fetch(image.dataset.previewUrl,{cache:'no-store',signal:AbortSignal.timeout(3000)});
          if(response.ok&&response.headers.get('content-type')?.startsWith('image/jpeg')){
            const frame=await response.blob();
            if(image.isConnected){
              const nextUrl=URL.createObjectURL(frame);
              image.src=nextUrl;
              if(currentUrl)URL.revokeObjectURL(currentUrl);
              currentUrl=nextUrl;
            }
          }
        }catch{}
        setTimeout(update,250);
      }
      update();
    }

    function popup(camera,active,fallbackThreshold){
      const api=feedApi(active);
      const vehicleThreshold=Number(active?.camera_vehicle_threshold)||Number(camera.camera_vehicle_threshold)||fallbackThreshold;
      const state=cameraState(camera,active,fallbackThreshold);const isLive=state.level!=='unknown';
      const zoneSummary=isLive?(active.zones||[]).map(zone=>`<div class="popup-meta"><b>${esc(zone.name)}</b>${zone.named!==false?` · occupation ${Number(zone.present)||0}/${Number(zone.capacity)||vehicleThreshold}`:''}${zone.forbidden?` · ZT ${Number(zone.forbidden_count)||0} alerte(s) · seuil ${Number(zone.forbidden_threshold_s)||6}s`:''}</div>`).join(''):'';
      const metrics=isLive?`<div class="status-pill ${state.level==='alert'||state.level==='congested'?'alert':state.level==='warning'?'warning':'normal'}"><i class="state-dot ${state.level==='alert'||state.level==='congested'?'red':state.level==='warning'?'yellow':'green'}"></i>${esc(state.label)}</div><div class="kv"><span>Véhicules détectés</span><b data-camera-load>${state.vehicles??0} / ${vehicleThreshold}</b><span>Arrêts confirmés</span><b data-live-field="stops">${Number(active.stops)||0}</b><span>Alertes zone interdite</span><b data-live-field="forbidden_alerts">${Number(active.forbidden_alerts)||0}</b><span>Sens inverses</span><b data-live-field="wrong_way_alerts">${Number(active.wrong_way_alerts)||0}</b><span>Traitement</span><b data-live-field="performance">${Number(active.fps)||0} FPS · GPU ${Number(active.gpu)||0}%</b></div>${zoneSummary?`<div class="rule"></div><b>Seuils par zone</b>${zoneSummary}`:''}<div class="rule"></div><b>Comptage par classe</b><div class="popup-meta" data-camera-classes>${counts(active.classes)}</div>${(active.lines||[]).map(line=>`<div class="popup-meta"><b>${esc(line.name)}</b> · IN ${counts(line.in)} · OUT ${counts(line.out)}</div>`).join('')}<div class="map-preview-layout">
        <img class="popup-preview" data-preview-url="${api}/frame.jpg?max_side=640" alt="Flux annoté en direct">
        <div class="map-incident-list" data-camera-incidents>${renderIncidentEvidence(active.incidents,api)}</div>
      </div>`:`<div class="status-pill unknown"><i class="state-dot gray"></i>Aucune donnée récente pour ce flux</div><div class="popup-meta">Caméra enregistrée, mais aucun comptage actuel ne lui est associé. Seuil · ${vehicleThreshold} véhicules.</div>`;
      const controls=camera.id&&camera.id!=='__active__'?`<button class="delete-button" data-edit-camera="${esc(camera.id)}" title="Modifier cette caméra" aria-label="Modifier cette caméra">✎</button><button class="delete-button" data-delete-camera="${esc(camera.id)}" title="Supprimer cette caméra" aria-label="Supprimer cette caméra">×</button>`:'';
      const selection=camera.id==="__active__"
        ? '<a class="configure-button" href="/#live" target="_top">Flux principal</a>'
        : `<a class="configure-button" href="/room?camera=${encodeURIComponent(camera.id)}" target="_top">${cameraSvg}Ouvrir cette caméra</a>`;
      return `<div class="popup-title">${esc(camera.name||camera.camera||'Caméra')}</div><div class="popup-meta">${esc(camera.place||'')}${camera.latitude!=null?` · ${Number(camera.latitude).toFixed(6)}, ${Number(camera.longitude).toFixed(6)}`:''}</div>${metrics}<div class="popup-buttons">${selection}<a href="/${active?.analysis_id?"?analysis="+encodeURIComponent(active.analysis_id):""}#recordings" target="_top">Vidéos</a>${controls}</div>`;
    }
    window.trafficCameraPopup = {esc, counts, cameraSvg, renderIncidentEvidence, feedApi, startPopupPreview, popup};
})();
