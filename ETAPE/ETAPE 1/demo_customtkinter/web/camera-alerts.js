(() => {
    function sameSource(left,right){
      if(!left||!right)return false;
      if(left===right)return true;
      const localName=value=>String(value).replace(/^\/data\//,"");
      return localName(left)===localName(right);
    }

    function feedForCamera(camera, data) {
      if (camera.id === "__active__") return data.active || null;
      const feeds = [...(data.feeds || []), data.active].filter(Boolean);
      const direct = feeds.filter(feed => feed.camera_id && String(feed.camera_id) === String(camera.id));
      if (direct.length) return direct.reduce((latest, feed) =>
        Number(feed.updated_at || 0) > Number(latest.updated_at || 0) ? feed : latest);
      const cameras = data.allCameras || data.cameras || [];
      if (cameras.filter(item => sameSource(item.source, camera.source)).length !== 1) return null;
      const legacy = feeds.filter(feed => !feed.camera_id && sameSource(feed.source, camera.source));
      return legacy.length === 1 ? legacy[0] : null;
    }

    function cameraState(camera,active,fallbackThreshold){
      const sameFeed=!!active&&(camera.id==='__active__'||(active.camera_id
        ? String(camera.id)===String(active.camera_id) : sameSource(camera.source,active.source)));
      const fresh=sameFeed&&Number.isFinite(Number(active.updated_at))&&(Date.now()/1000-Number(active.updated_at)<8);
      if(!fresh)return {level:'unknown',label:'Aucune donnée récente',vehicles:null,alerts:0};
      const vehicleThreshold=Number(active.camera_vehicle_threshold)||Number(camera.camera_vehicle_threshold)||fallbackThreshold;
      const vehicles=Math.max(0,Number(active.vehicles)||0);
      const namedZones=(active.zones||[]).filter(zone=>zone.named!==false||zone.parking);
      const zoneRatios=namedZones.map(zone=>Number(zone.present||0)/Math.max(1,Number(zone.capacity)||vehicleThreshold));
      const zoneOver=zoneRatios.some(ratio=>ratio>=1);
      const zoneNear=zoneRatios.some(ratio=>ratio>=.8);
      const incidents = [
        ["stop", "Véhicule immobilisé", Number(active.stops) || 0],
        ["warning", "Zone interdite", Number(active.forbidden_alerts) || 0],
        ["zone-approach", "Approche d’une zone interdite", Number(active.forbidden_approaches) || 0],
        ["wrong_way", "Contresens", Number(active.wrong_way_alerts) || 0],
        ["wait", "Attente maximale atteinte", Number(active.zone_wait_alerts) || 0],
        ["slowdown", "Ralentissement persistant", Number(active.slowdown_alerts) || 0],
      ].filter(([, , count]) => count > 0);
      const alerts = incidents.reduce((total, [, , count]) => total + count, 0);
      const capacityIncidents = [
        ["capacity-frame", "Seuil de l’image entière", Number(vehicles >= vehicleThreshold)],
        ["capacity-zone", "Zone nommée saturée", namedZones.filter(zone => !zone.parking && Number(zone.present) >= (Number(zone.capacity) || vehicleThreshold)).length],
        ["capacity-parking", "Parking complet", namedZones.filter(zone => zone.parking && Number(zone.present) >= (Number(zone.capacity) || vehicleThreshold)).length],
      ].filter(([, , count]) => count > 0);
      incidents.push(...capacityIncidents);
      if(alerts>0)return {level:'alert',label:`${alerts} alerte${alerts>1?'s':''} active${alerts>1?'s':''}`,vehicles,alerts,incidents};
      if(vehicles>=vehicleThreshold||zoneOver)return {level:'congested',label:'Seuil de congestion atteint',vehicles,alerts,incidents};
      if(vehicles>=Math.ceil(vehicleThreshold*.8)||zoneNear)return {level:'warning',label:'Seuil presque atteint',vehicles,alerts};
      return {level:'normal',label:'Trafic sous le seuil',vehicles,alerts};
    }
    const iconFile = key => key === "stop" ? "map-stop" : key === "slowdown" ? "capacity-frame" : key;
  window.trafficCameraAlerts = {sameSource, feedForCamera, cameraState, iconFile};
})();
