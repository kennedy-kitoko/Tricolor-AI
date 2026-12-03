(() => {
  const rows = [
    ['Traffic AI · Satellite Kinshasa','Traffic AI · Kinshasa satellite','Traffic AI · Satélite de Kinshasa'],
    ['Satellite · Kinshasa','Satellite · Kinshasa','Satélite · Kinshasa'],
    ['Carte Folium','Folium map','Mapa Folium'],
    ['Supervision','Monitoring','Monitorização'],
    ['Carte satellite des caméras de Kinshasa','Satellite map of Kinshasa cameras','Mapa por satélite das câmaras de Kinshasa'],
    ['Caméras','Cameras','Câmaras'],
    ['Fond de carte','Basemap','Mapa base'],
    ['Satellite et routes','Satellite and roads','Satélite e estradas'],
    ['Plan routier','Street map','Mapa rodoviário'],
    ['Passer en 3D','Switch to 3D','Mudar para 3D'],
    ['Revenir en 2D','Back to 2D','Voltar a 2D'],
    ['Chargement de la carte…','Loading map…','A carregar o mapa…'],
    ['Couche de congestion','Congestion layer','Camada de congestionamento'],
    ['Vert < 80 % · Jaune ≥ 80 % · Rouge ≥ 100 % ou alerte','Green < 80% · Yellow ≥ 80% · Red ≥ 100% or alert','Verde < 80% · Amarelo ≥ 80% · Vermelho ≥ 100% ou alerta'],
    ['Hors ligne','Offline','Offline'],
    ['Caméras sur la carte','Cameras on the map','Câmaras no mapa'],
    ['Aucune caméra géolocalisée.','No geolocated cameras.','Sem câmaras geolocalizadas.'],
    ['Caméras indisponibles','Cameras unavailable','Câmaras indisponíveis'],
    ['Connexion aux caméras interrompue. Nouvelle tentative en cours…','Camera connection lost. Retrying…','Ligação às câmaras interrompida. A tentar novamente…'],
    ['Jeton public Mapbox à configurer.','Configure a public Mapbox token.','Configure um token público Mapbox.'],
    ['Jeton public Mapbox invalide.','Invalid public Mapbox token.','Token público Mapbox inválido.'],
    ['Mapbox GL ou WebGL 2 indisponible dans ce navigateur.','Mapbox GL or WebGL 2 is unavailable in this browser.','Mapbox GL ou WebGL 2 indisponível neste navegador.'],
    ['Mapbox limite temporairement les tuiles satellite. La vue routière est affichée.','Mapbox is temporarily limiting satellite tiles. Showing the street map.','O Mapbox limita temporariamente as imagens de satélite. A mostrar o mapa rodoviário.'],
    ['Le fond de carte ne répond pas.','The basemap is not responding.','O mapa base não responde.'],
    ['Agrandir la carte','Zoom in','Aumentar o zoom'],
    ['Réduire la carte','Zoom out','Reduzir o zoom'],
    ['Réorienter vers le nord','Reset bearing to north','Orientar para norte'],
    ['Fermer la fiche','Close camera details','Fechar a ficha da câmara'],
    ['Capture en préparation','Preparing snapshot','A preparar a captura'],
    ['Caméra enregistrée, mais aucun comptage actuel ne lui est associé.','This camera has no current counts.','Esta câmara ainda não tem contagens recentes.'],
    ['aucun','none','nenhum']
  ];
  for (const [fr, , pt] of rows) window.trafficPortuguese?.set(fr, pt);
  window.trafficLanguage.add(Object.fromEntries(rows.map(([fr,en]) => [fr,en])));
})();