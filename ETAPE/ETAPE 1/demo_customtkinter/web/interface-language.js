"use strict";

(() => {
  const storageKey = "tricolor-language";
  const messages = new Map([["Couches d’analyse vidéo", "Video analysis layers"], ["Indicateur", "Indicator"], ["Aucune couche", "No layer"], ["Vitesse moyenne", "Mean speed"], ["Trajectoires cumulées", "Cumulative trajectories"], ["Accélération entre lignes", "Acceleration between lines"], ["Temps d’arrêt", "Stopped time"], ["Occupation", "Occupancy"], ["Rendu", "Rendering"], ["Grille", "Grid"], ["Carte de chaleur fluide", "Smooth heatmap"], ["Opacité", "Opacity"], ["Tous les véhicules", "All vehicles"], ["Voie ou zone", "Lane or zone"], ["Toutes", "All"], ["Tous", "All"], ["Mouvement entre lignes", "Movement between lines"], ["Période", "Time window"], ["Trajet", "Movement"], ["Rouge à partir de (km/h)", "Red from (km/h)"], ["Rouge à partir de (s)", "Red from (s)"], ["Rouge à partir de (%)", "Red from (%)"], ["Échelle ± (m/s²)", "Scale ± (m/s²)"], ["Vitesse maximale pour considérer un arrêt (km/h)", "Maximum speed for a stop (km/h)"], ["Tracer le mouvement", "Draw movement"], ["Enregistrer le tracé", "Save movement path"], ["Tracé automatique", "Automatic path"], ["Les points sont enregistrés au relâchement. Échap ferme le mode édition.", "Points are saved on release. Escape closes edit mode."], ["Choose a movement", "Choose a movement"], ["Mean travel time", "Mean travel time"], ["Mean time", "Mean time"], ["Both crossings must be within the selected period.", "Both crossings must be within the selected period."], ["Choose a movement between two lines.", "Choose a movement between two lines."], ["Calibrez la chaussée à quatre points pour afficher cette couche.", "Calibrate the road with four points to display this layer."], ["Vert · parcours suivis pendant la période.", "Green · paths tracked during the time window."]]);
  messages.set("Surveillance matérielle", "Hardware monitoring");
  messages.set("Volume total", "Total volume");
  messages.set("Volume par classe", "Volume by class");
  messages.set("Détail par classe", "Breakdown by class");
  messages.set("Aucun trajet sur cette période.", "No trips in this time window.");
  messages.set("Choisir deux lignes", "Select two lines");
  messages.set("Clique sur la ligne de départ.", "Click the starting line.");
  messages.set("Clique sur la ligne d’arrivée.", "Click the destination line.");
  const originals = new WeakMap();
  const attributes = new WeakMap();
  const trackedAttributes = ["placeholder", "title", "aria-label", "alt"];
  let observer;

  // French UI text and its English equivalent. Values used by the API stay in French.
  const entries = `
Activer les labels de vitesse|Enable speed labels
Désactiver les labels de vitesse|Disable speed labels
Alertes et événements|Alerts and events
Analyse des lignes en direct|Live line analysis
Animation schématique d’un carrefour à quatre voies|Four-way intersection animation
Approche d’une zone interdite|Approach to a restricted zone
Arrêts, zones interdites, contresens et seuils de capacité atteints.|Stops, restricted zones, wrong-way events and capacity alerts.
Attente maximale atteinte|Maximum dwell time reached
Attente maximale en zone|Maximum zone dwell time
Aucun|None
Aucun événement confirmé pendant cette analyse.|No confirmed events during this analysis.
Aucun fichier disponible.|No files available.
Aucun objet présent|No objects present
Aucun passage|No crossings
Aucun point à annuler.|No points to undo.
Aucun seuil de capacité atteint.|No capacity threshold reached.
Aucun calibrage actif pour cette source.|No active calibration for this source.
Aucune détection comptabilisée.|No detections counted.
Aucune ligne configurée|No counting lines configured
Aucune zone configurée|No zones configured
Aucune zone personnalisée.|No custom zones.
Aucune zone à représenter.|No zones to display.
Aucune caméra USB accessible au moteur. Avec Docker, la caméra doit être transmise au conteneur.|No USB camera is available. If using Docker, connect the camera to the container.
Avenue, quartier, repère|Street, district or landmark
Badges IN/OUT colorés · texte noir|Colored IN/OUT badges with black text
Calibrage approximatif à deux points.|Approximate two-point calibration.
Calibrage rapide · distance entre deux repères sur la chaussée (m)|Quick calibration · distance between two road markers (m)
Calibrer la vitesse · 4 clics|Calibrate speed · four clicks
Capacité maximale (véhicules)|Maximum capacity (vehicles)
Carte de chaleur des ralentissements|Slowdown heatmap
Carte des caméras Traffic AI|Traffic AI camera map
Carte sur un autre écran|Camera map on another screen
Choisis un rectangle sur la chaussée dont tu connais les dimensions. La largeur se mesure en travers de la voie. La longueur se mesure dans le sens de la circulation.|Choose a rectangle on the road with known dimensions. Measure width across the lane and length along the direction of travel.
Classe des mouvements|Movement class
Classe des passages|Crossing class
Cliquez pour ajouter des sommets · clic droit ou bouton pour annuler le dernier point · double-clic ou Terminer pour fermer une zone|Click to add vertices · right-click or use Undo to remove the last point · double-click or select Finish to close a zone
Congestion et capacité|Congestion and capacity
Contresens|Wrong-way traffic
Début (secondes)|Start (seconds)
Dimensions réelles du tronçon|Actual road segment dimensions
Distance d’approche (pixels de la vidéo)|Approach distance (video pixels)
Détails du flux|Feed details
ELWL · Est–ouest tourne à gauche|ELWL · East–west left turn
ENTRÉE EST · IN|EAST ENTRY · IN
ENTRÉE OUEST · IN|WEST ENTRY · IN
ETWT · Est–ouest tout droit|ETWT · East–west through
Ellipses|Ellipses
Enregistrements traités|Processed recordings
Entrées|Entries
Entrée vidéo|Video time in
Ex. 10|E.g. 10
Ex. 3,5|E.g. 3.5
Fermer|Close
Flouter les personnes pour cette source|Blur people on this feed
Flux de traversée entre zones|Movements between zones
Flux de traversée entre lignes|Movements between lines
Flux par intervalle · temps dans la vidéo|Crossings by interval · video time
Flux vidéo annoté en direct|Live annotated video
Guide des pictogrammes d’alerte|Alert icon guide
Icônes|Icons
Inférence moyenne / pic|Average / peak inference
Intensité de la lueur|Glow intensity
Jaune entre les phases (s)|Yellow between phases (s)
La capacité du parking est atteinte.|The parking area is at capacity.
Largeur en mètres|Width in meters
Le nombre de véhicules détectés sur toute l’image atteint le seuil de la caméra.|The vehicle count across the entire frame reaches the camera threshold.
Le nombre de véhicules présents dans la zone nommée atteint sa capacité.|The vehicle count in the named zone reaches its capacity.
Les graphiques apparaîtront avec les premières métriques.|Charts will appear when the first metrics are available.
Les vidéos et modèles restent sur le poste / conteneur connecté.|Videos and models stay on the connected computer or container.
Lignes|Lines
Lignes · passages par classe|Lines · crossings by class
Longueur en mètres|Length in meters
Lueur intérieure|Inner glow
L’échelle à deux points est approximative, surtout loin des repères et sur une vue en perspective.|The two-point scale is approximate, especially far from the markers and in perspective views.
Modifier l’affectation sur la carte|Change camera assignment on the map
Moteur Python local|Local Python engine
NLSL · Nord–sud tourne à gauche|NLSL · North–south left turn
NORD|NORTH
NTST · Nord–sud tout droit|NTST · North–south through
Opacité|Opacity
Parking complet|Parking full
Parking · comptage et durée de présence|Parking · counts and dwell time
Placer deux repères|Place two markers
Placer les quatre coins|Place the four corners
Ralentissement|Slowdown
Ralentissements par voie|Slowdowns by lane
Ralentissement persistant|Persistent slowdown
Ralentissements persistants|Persistent slowdowns
Rapport de traitement|Processing report
Rechercher les caméras USB|Find USB cameras
SUD|SOUTH
Salle de surveillance|Surveillance room
Seuil de congestion atteint|Congestion threshold reached
Séjour max. (s)|Maximum dwell (s)
Sens équilibrés|Balanced directions
TRAFFIC AI · RAPPORT|TRAFFIC AI · REPORT
Taille IN/OUT|IN/OUT label size
Taille des annotations|Annotation size
Taille des labels|Label size
Telegram · en attente|Telegram · pending
Telegram prêt|Telegram ready
Temps vidéo (s)|Video time (s)
Totaux de la session par ligne|Session totals by line
Tout rouge entre les phases (s)|All-red between phases (s)
Toutes les classes|All classes
Traversées comptées|Crossings counted
Tricolor AI · Centre de trafic|Tricolor AI · Traffic control center
URL RTSP / HTTP caméra|Camera RTSP / HTTP URL
Une classe interdite est détectée près du bord de la zone pendant le délai configuré.|An object of a restricted class stays near the edge of the zone for the configured time.
Un objet d’une classe interdite est détecté dans la zone ou à proximité pendant le délai configuré.|An object of a restricted class stays inside or near the zone for the configured time.
Un objet d’une classe suivie reste dans une zone nommée jusqu’au seuil « Attente maximale dans cette zone », même s’il continue de bouger.|A tracked object reaches the named zone's maximum dwell time, even if it is still moving.
Un objet d’une classe suivie reste immobile dans une zone nommée pendant le délai configuré.|A tracked object remains stationary in a named zone for the configured time.
Un objet franchit une ligne dans le sens opposé au sens configuré, avec l’alerte de contresens activée.|An object crosses a line in the opposite direction while wrong-way detection is enabled.
Utiliser|Use
Véhicules immobiles|Stopped vehicles
Véhicules max. sur l’image entière|Maximum vehicles across the frame
Véhicules mesurés|Measured vehicles
Vidéo|Video
Vitesse médiane|Median speed
Zone nommée saturée|Named zone at capacity
Zones|Zones
Zones · occupation et classes|Zones · occupancy and classes
Épaisseur de la ligne|Line thickness
Épaisseur du texte IN/OUT|IN/OUT text thickness
0 désactive l’alerte d’approche. L’entrée reste surveillée.|0 disables approach alerts. Entry is still monitored.
· Durée, zone, classe et captures.|· Duration, zone, class and snapshots.
· Ligne, classe et captures.|· Line, class and snapshots.
· Nom de la zone, occupation et capture de la scène.|· Zone name, occupancy and scene snapshot.
· Nom du parking, occupation et capture de la scène.|· Parking area, occupancy and scene snapshot.
· Nombre de véhicules, seuil et capture de la scène.|· Vehicle count, threshold and scene snapshot.
· Zone, classe, durée et captures.|· Zone, class, duration and snapshots.
· Zone, classe, durée, seuil et captures.|· Zone, class, duration, threshold and snapshots.
Caméras et métriques|Cameras and metrics
Traffic AI · Réseau de caméras|Traffic AI · Camera network
CAMÉRAS|CAMERAS
Carte de supervision · visualisation expérimentale|Monitoring map · experimental visualization
Interface Traffic AI|Traffic AI interface
Salle de surveillance ↗|Surveillance room ↗
+ Ajouter une caméra|+ Add a camera
Chargement des caméras…|Loading cameras…
Enregistrer un point caméra|Save camera location
Nom · ex. Avenue Kasavubu|Name · e.g. Avenue Kasavubu
Source vidéo / caméra (facultatif)|Video / camera source (optional)
Choisir une vidéo importée|Choose an uploaded video
Choisir une vidéo importée…|Choose an uploaded video…
Seuil propre à la caméra|Camera-specific threshold
Enregistrer le point|Save location
Les points sont enregistrés localement dans le conteneur. Une seule caméra traite actuellement un flux à la fois.|Camera locations are stored locally in the container.
Aucune donnée récente|No recent data
Aucune donnée récente pour ce flux|No recent data for this feed
Caméra enregistrée, mais aucun comptage actuel ne lui est associé.|This camera has no current counts.
Seuil de l’image entière|Frame-wide threshold
Seuil véhicules caméra|Camera vehicle threshold
Moins de 80 %|Below 80%
80 à moins de 100 %|80% to below 100%
Seuil atteint|Threshold reached
Seuil réglable dans Flux en direct · Affichage|Adjust the threshold in Live feed · Display
Véhicules détectés|Vehicles detected
Flux annoté en direct|Live annotated feed
Modifier cette caméra|Edit this camera
Supprimer cette caméra|Delete this camera
Vidéos|Videos
Caméra active|Active camera
Caméra|Camera
Aucun point caméra. Ajoutez une caméra pour commencer.|No camera locations yet. Add a camera to begin.
Véhicules caméra|Vehicles on this camera
Objets, personnes incluses|Objects, including people
Classes|Classes
La chaleur compare le nombre de véhicules dans l’image entière au seuil de la caméra active. Les pictogrammes indiquent les alertes et les saturations de zone.|The heatmap compares the frame-wide vehicle count with each camera threshold. Icons indicate alerts and zones at capacity.
Lancez une source pour afficher son flux et ses métriques ici.|Start a feed to see its video and metrics here.
Carte connectée.|Map connected.
Le service local de caméras est inaccessible.|The local camera service is unavailable.
Coordonnées du point sélectionné sur la carte.|Coordinates selected on the map.
Emplacement de la caméra mis à jour.|Camera location updated.
Caméra enregistrée.|Camera saved.
Supprimer cette caméra enregistrée de la carte ?|Delete this camera from the map?
Caméra supprimée de la carte.|Camera deleted from the map.
Modifier la caméra|Edit camera
Enregistrer les modifications|Save changes
Enregistrement impossible|Could not save
Suppression impossible|Could not delete
Liste des sources ou des profils indisponible.|The source or profile list is unavailable.
Ouvrir cette caméra|Open this camera
Flux principal|Primary feed
Aucune infraction active|No active violations
Capture en préparation|Preparing snapshot
Ouvrir la capture|Open snapshot
Trafic sous le seuil|Traffic below threshold
Seuil presque atteint|Near threshold
Position enregistrée|Saved location
AUCUNE DONNÉE|NO DATA
SOURCE CHARGÉE|SOURCE LOADED
TRAITEMENT EN COURS|PROCESSING
MOTEUR PRÊT|ENGINE READY
Salle de surveillance · Traffic AI|Surveillance room · Traffic AI
Ouvrir la carte sur un autre écran ↗|Open the map on another screen ↗
Une caméra enregistrée sur la carte correspond à un écran. Associe sa vidéo et son profil depuis la carte.|Each camera saved on the map has its own screen. Assign its video and zone profile from the map.
Aucune caméra enregistrée sur la carte.|No cameras saved on the map.
Rapports des analyses|Analysis reports
Flux de la caméra|Camera feed
Démarrer|Start
Réessayer|Try again
Créer un écran|Create screen
Terminer|Finish
Terminer cette analyse et conserver son rapport ?|Finish this analysis and save its report?
Modifier sur la carte|Edit on map
Source à définir sur la carte|Assign a source on the map
Préparation du moteur…|Preparing the engine…
Préparation interrompue|Preparation interrupted
À l’arrêt|Stopped
En cours|Running
Écran non démarré|Screen not started
Affectation modifiée sur la carte. Elle sera appliquée au prochain démarrage.|The map assignment changed. It will take effect on the next start.
Commande impossible.|The action could not be completed.
Moteur indisponible|Engine unavailable
Vert : 1 à 300 s · jaune et tout rouge : 0 à 30 s.|Green: 1–300 s · yellow and all-red: 0–30 s.
Durées enregistrées.|Timings saved.
Appliquer à la caméra|Apply to camera
Sauvegarder et appliquer|Save and apply
Brouillon sauvegardé. Cliquez sur Sauvegarder et appliquer pour l’activer.|Draft saved. Select Save and apply to activate it.
Commande appliquée.|Action applied.
Mesurez un tronçon de route, puis cliquez sur Calibrer la vitesse.|Measure a road segment, then select Calibrate speed.
Sélectionnez au moins une fonction pour une zone.|Select at least one function for the zone.
Cliquez les sommets sur l’image, puis cliquez sur Terminer.|Click the vertices on the image, then select Finish.
Sélectionnez une zone, une ligne ou une voie.|Select a zone, line or approach.
La source a changé. Recommencez le calibrage.|The source has changed. Restart the calibration.
Choisissez deux repères distincts et suffisamment espacés.|Choose two distinct markers far enough apart.
Calibrage enregistré. Réglez l’opacité de la carte de chaleur dans Affichage.|Calibration saved. Adjust the heatmap opacity in Display.
Cliquez d’abord sur Démarrer le dessin.|Select Start drawing first.
Donnez un nom à la zone.|Enter a name for the zone.
Donnez un nom à la ligne.|Enter a name for the line.
Sélectionnez un élément à supprimer.|Select an item to delete.
Élément supprimé et profil mis à jour.|Item deleted and profile updated.
Sélectionnez une zone ou une voie.|Select a zone or approach.
Réglages de zone enregistrés.|Zone settings saved.
Chargez la caméra avant de créer un profil.|Load the camera before creating a profile.
Sélectionnez une vidéo ou une caméra.|Select a video or camera.
Seuil de la caméra enregistré.|Camera threshold saved.
Réglages enregistrés.|Settings saved.
Chargez une vidéo ou une caméra avant le calibrage.|Load a video or camera before calibration.
Cliquez les deux repères, puis Terminer le tracé.|Click the two markers, then select Finish drawing.
Cliquez les quatre coins dans l’ordre. Les deux premiers doivent délimiter la largeur. Puis cliquez sur Terminer le tracé.|Click the four corners in order, starting with the two endpoints of the width. Then select Finish drawing.
Fichier renommé.|File renamed.
Fichier supprimé.|File deleted.
Lecture impossible. La conversion vidéo a échoué.|Playback is unavailable because the video conversion failed.
Lecture vidéo indisponible.|Video playback unavailable.
Supprimer définitivement ce rapport et sa synthèse Markdown ?|Permanently delete this report and its Markdown summary?
Rapport envoyé sur Telegram.|Report sent to Telegram.
Rapport supprimé.|Report deleted.
Nom du profil de zones|Zone profile name
Nouveau nom (conservez l’extension)|New name (keep the file extension)
Positions GPS|GPS coordinates
Total filtré|Filtered total
Total passages|Total crossings
Complet|Full
Places disponibles|Spaces available
Aucune infraction active|No active violations
Derniers trajets horodatés|Latest journeys with timestamps
Aucun trajet identifiable sur cette période.|No identifiable journeys in this interval.
Détection du contresens désactivée sur cette ligne.|Wrong-way detection is disabled on this line.
Aucun passage sur la période.|No crossings in this interval.
Contresens à vérifier|Wrong-way events to review
Entrées dominantes|More entries than exits
Sorties dominantes|More exits than entries
Lieu non renseigné|Location not set
Début inconnu|Unknown start
Fin inconnue|Unknown end
Détections par classe · somme des images|Detections by class · total across frames
classe inconnue|Unknown class
Événement|Event
Événements confirmés|Confirmed events
Image entière · seuil atteint|Whole frame · threshold reached
Capture de la scène|Scene snapshot
Frame annotée de l’événement|Annotated event frame
Caméra USB (direct)|USB camera (direct)
USB direct|Direct USB
Voie / zone|Lane / zone
Débit moyen|Average flow
Rapport|Report
Gérer les caméras|Manage cameras
Configurer|Configure
Rapports|Reports
Surveillance urbaine|Urban monitoring
Non renseigné|Not set
Suivi|Track
Annuler le dernier point|Undo last point
Recherche…|Searching…
API indisponible|API unavailable
Aucune image chargée|No image loaded
Analyse introuvable.|Analysis not found.
La caméra est encore en préparation.|The camera is still being prepared.
Le moteur de cette analyse est arrêté.|This analysis engine has stopped.
Le moteur de cette analyse ne répond pas.|This analysis engine is not responding.
La source vidéo n’a pas pu être chargée.|The video source could not be loaded.
Le relais USB Windows n’est pas configuré.|The Windows USB camera relay is not configured.
Choisissez une caméra enregistrée sur la carte.|Choose a camera saved on the map.
Caméra absente de la carte.|Camera not found on the map.
Associez une vidéo ou un flux à cette caméra sur la carte.|Assign a video or live feed to this camera on the map.
Modifiez la vidéo ou la position depuis la carte.|Change the video or location on the map.
Cette source n’existe pas dans les médias importés.|This source was not found in the uploaded media.
Profil de zones introuvable.|Zone profile not found.
Le profil JSON choisi n’a pas été appliqué.|The selected JSON profile was not applied.
Le profil JSON choisi n’a pas été appliqué à cette source.|The selected JSON profile was not applied to this source.
Le profil doit être un fichier JSON.|The profile must be a JSON file.
Le seuil de congestion doit être un entier de 1 à 10 000 véhicules.|The congestion threshold must be a whole number from 1 to 10,000 vehicles.
Sélectionnez une zone ou une voie existante.|Select an existing zone or approach.
Chargez d’abord une vidéo ou une caméra.|Load a video or camera first.
Aucun objet suivi dans l’image actuelle.|No tracked objects in the current frame.
Cliquez directement sur un objet détecté.|Click directly on a detected object.
Carte indisponible hors ligne; vous pouvez entrer les coordonnées manuellement.|The map is unavailable offline. You can enter coordinates manually.
VEHICULE IMMOBILE|STOPPED VEHICLE
ZONE INTERDITE|RESTRICTED ZONE
APPROCHE ZONE INTERDITE|RESTRICTED ZONE APPROACH
SENS INVERSE|WRONG-WAY TRAFFIC
ATTENTE MAXIMALE ATTEINTE|MAXIMUM DWELL TIME REACHED
RALENTISSEMENT PERSISTANT|PERSISTENT SLOWDOWN
CENTRE DE TRAFIC|TRAFFIC CONTROL CENTER
Arrêts confirmés|Confirmed stops
Alertes zone interdite|Restricted zone alerts
Zones interdites|Restricted zones
Sens inverses|Wrong-way events
Traitement|Processing
Comptage par classe|Counts by class
Seuils par zone|Thresholds by zone
Date indisponible|Date unavailable
Ouvrir l’image complète|Open full image
Ouvrir / graphiques|Open charts
Seuil|Threshold
Métriques|Metrics
Enregistrements|Recordings
Paramètres|Settings
Véhicules|Vehicles
Sorties|Exits

Annuler|Cancel
Latitude|Latitude
Longitude|Longitude
Profil de zones|Zone profile
Sans zones|No zones
Flux en direct|Live feed
Source|Source
Zones et lignes|Zones and lines
Congestion|Congestion
Parking|Parking
Ouvrir|Open
Objets max.|Maximum objects
Lecture|Playback
Dupliquer|Duplicate
Terminer le tracé|Finish drawing
Commencer|Start
En attente d’une source|Waiting for a source
Cliquez deux points pour tracer la ligne.|Click two points to draw the line.
Le tracé doit contenir au moins trois points.|The drawing must contain at least three points.
Une ligne doit avoir exactement deux points.|A line must have exactly two points.
Une zone doit avoir au moins trois points.|A zone must have at least three points.
Choisissez une fonction pour la zone.|Choose a function for the zone.
Profil vide créé. Dessinez puis sauvegardez.|Empty profile created. Draw and save to continue.
Indiquez une distance d’approche valide (0 ou plus).|Enter a valid approach distance of zero or more.
0 % masque la carte de chaleur.|0% hides the heatmap.
Calibrage actif · vitesses en km/h disponibles.|Calibration active · speeds available in km/h.
Aucune donnée|No data
Rafraîchir|Refresh
Tous les sens|Both directions
Historique|History
Derniers passages|Latest crossings
Rapport vidéo|Video report
Classes détectées|Detected classes
Passages|Crossings
Ligne suivante|Next line
Ligne de départ|Starting line
Ligne d’entrée|Entry line
Toutes les lignes|All lines
Fin (secondes)|End (seconds)
Exporter CSV|Export CSV
Fenêtre|Interval
Horodatage|Timestamp
Durée|Duration
Heure|Time
Compte|Count
Première ligne|First line
Rechercher|Search
Événements|Events
Détections|Detections
Enregistrement supprimé.|Recording deleted.
Impossible de charger le flux.|Could not load the feed.
Traitement indisponible — détail enregistré dans les logs.|Processing unavailable. Details are in the logs.
Flux terminé.|Feed ended.

Entrées ·|Entries ·
Historique horodaté indisponible pour cette analyse.|Timestamped history is unavailable for this analysis.
Trajet|Journey
Passage suivant|Next crossing
100 premiers passages affichés. Le CSV contient l’historique complet.|The first 100 crossings are shown. The CSV contains the complete history.
Période de pointe|Peak interval
Graphique|Chart
Sans données|No data
Éditer|Edit
Présent|Present
Sorti|Exited

La langue Telegram n’a pas pu être synchronisée.|Could not synchronize the Telegram language.
Zone interdite|Restricted zone
Véhicule immobilisé|Stopped vehicle
Sens inverse|Wrong-way crossing
Caméra en pause|Camera paused
Langue indisponible.|Language unavailable.

`;
  function add(values) {
    for (const [key, value] of Object.entries(values)) if (!messages.has(key)) messages.set(key, value);
    if (observer && language() !== "fr") refresh();
  }
  for (const line of entries.trim().split("\n")) {
    const separator = line.indexOf("|");
    messages.set(line.slice(0, separator), line.slice(separator + 1));
  }

  const language = () => {const value=localStorage.getItem(storageKey);return ["fr","en","pt"].includes(value)?value:"fr";};
  const patterns = [
    [/^(\d+) alertes? actives?$/i, (_, count) => `${count} active ${count === "1" ? "alert" : "alerts"}`],
    [/^Fin de la vidéo · rapport\s*:\s*(.+)$/, "End of video · report: $1"],
    [/^Média chargé avec (.+?)\s*:\s*(.+)$/, "Media loaded with $1: $2"],
    [/^Source chargée\s*:\s*(.+)$/, "Source loaded: $1"],
    [/^Position caméra enregistrée\s*:\s*(.+?)(?: · prête pour les alertes Telegram\.)?$/, "Camera location saved: $1"],
    [/^Configuration adaptative enregistrée\s*:\s*(.+)$/, "Adaptive configuration saved: $1"],
    [/^Enregistrement en cours\s*:\s*(.+)$/, "Recording in progress: $1"],
    [/^Enregistrement terminé\s*:\s*(.+)$/, "Recording finished: $1"],
    [/^Rapport (.+) envoyé sur Telegram\.$/, "Report $1 sent to Telegram."],
    [/^Objet #(\d+) sélectionné : crop actif\.$/, "Object #$1 selected: crop active."],
    [/^Calibrage (\d+\/\d+)$/, "Calibration $1"],
    [/^Le calibrage demande (\d+) points\.$/, "Calibration requires $1 points."],
    [/^Erreur (\d+)$/, "Error $1"],
    [/^Profil refusé\s*:\s*(.+)$/, "Profile rejected: $1"],
    [/^Profil sauvegardé et activé\s*:\s*(.+)$/, "Profile saved and applied: $1"],
    [/^(.+) mis à jour · fonctions actives\.$/, "$1 updated · settings applied."],
    [/^(.+) importé\.$/, "$1 uploaded."],
    [/^Redessinez (.+), puis cliquez sur Terminer le tracé\.$/, "Redraw $1, then select Finish drawing."],
    [/^Supprimer définitivement (.+) \?$/, "Permanently delete $1?"],
    [/^Depuis l’entrée sur (.+) vers la prochaine ligne observée\. Filtres appliqués ici : période et classe\.$/, "From entry on $1 to the next observed line. Time and class filters apply here."],
  ];
  const fragments = [
    ["Caméra enregistrée, mais aucun comptage actuel ne lui est associé.","This camera has no current counts."],
    ["● TRAITEMENT EN COURS","● PROCESSING"],["● SOURCE CHARGÉE","● SOURCE LOADED"],
    ["passages/h","crossings/h"],["Période de pointe ","Peak interval "],[" % des passages","% of crossings"],[" passages"," crossings"],["Solde IN − OUT","IN − OUT balance"],["Débit moyen","Average flow"],
    ["% d’entrées","% entries"],["Entrées dominantes","More entries than exits"],["Sorties dominantes","More exits than entries"],
    ["Sens équilibrés","Balanced directions"],["Contresens à vérifier","Wrong-way events to review"],
    ["Véhicules mesurés","Measured vehicles"],["Total filtré","Filtered total"],["Total passages","Total crossings"],
    ["occupation ","occupancy "],["Occupation ","Occupancy "],["séjour max ","max dwell "],[" / seuil "," / threshold "],
    [" détections de classe visibles"," visible class detections"],[" traversées · moyenne "," crossings · average "],
    ["Événements confirmés (","Confirmed events ("],[" · rapport"," · report"],[" · seuil "," · threshold "],
    ["Seuil · ","Threshold · "],[" · suivi #"," · track #"],[" · suivi "," · track "],
    [" véhicules"," vehicles"],[" images"," frames"],[" objets"," objects"],[" alertes"," alerts"],[" entrées"," entries"],
    [" · En cours"," · Running"],["En cours ·","Running ·"],["À l’arrêt ·","Stopped ·"],[" · Ouvrir"," · Open"],
    [" · présent"," · present"],[" · sorti"," · exited"],["Caméra · ","Camera · "],
    ["Lieu non renseigné","Location not set"],["Début inconnu","Unknown start"],["Fin inconnue","Unknown end"]
  ];

  const portuguesePatterns = [
    [/^(\d+) alertes? actives?$/i, (_, count) => `${count} ${count==="1"?"alerta ativo":"alertas ativos"}`],
    [/^Fin de la vidéo · rapport\s*:\s*(.+)$/, "Fim do vídeo · relatório: $1"],
    [/^Média chargé avec (.+?)\s*:\s*(.+)$/, "Multimédia carregado com $1: $2"],
    [/^Position caméra enregistrée\s*:\s*(.+?)(?: · prête pour les alertes Telegram\.)?$/, "Localização da câmara guardada: $1"],
    [/^Configuration adaptative enregistrée\s*:\s*(.+)$/, "Configuração adaptativa guardada: $1"],
    [/^Enregistrement en cours\s*:\s*(.+)$/, "Gravação em curso: $1"],
    [/^Rapport (.+) envoyé sur Telegram\.$/, "Relatório $1 enviado pelo Telegram."],
    [/^Objet #(\d+) sélectionné : crop actif\.$/, "Objeto #$1 selecionado: recorte ativo."],
    [/^Le calibrage demande (\d+) points\.$/, "A calibração requer $1 pontos."],
    [/^Erreur (\d+)$/, "Erro $1"],
    [/^Profil sauvegardé et activé\s*:\s*(.+)$/, "Perfil guardado e aplicado: $1"],
    [/^(.+) mis à jour · fonctions actives\.$/, "$1 atualizado · definições aplicadas."],
    [/^(.+) importé\.$/, "$1 importado."],
  ];
  const portugueseFragments = [
    ["Caméra · ","Câmara · "],["En cours ·","Em curso ·"],["À l’arrêt ·","Parado ·"],
    ["● TRAITEMENT EN COURS","● PROCESSAMENTO EM CURSO"],["● SOURCE CHARGÉE","● FONTE CARREGADA"],
    ["Véhicules mesurés","Veículos medidos"],["Total filtré","Total filtrado"],["Total passages","Total de passagens"],
    ["Débit moyen","Fluxo médio"],["passages/h","passagens/h"],["Solde IN − OUT","Saldo IN − OUT"],
    ["occupation ","ocupação "],["Occupation ","Ocupação "],["séjour max ","permanência máx. "],
    [" traversées · moyenne "," passagens · média "],[" détections de classe visibles"," deteções de classe visíveis"],
    ["Période de pointe ","Período de pico "],["Événements confirmés (","Eventos confirmados ("],
    [" · rapport"," · relatório"],[" · seuil "," · limite "],["Seuil · ","Limite · "],
    [" · suivi #"," · seguimento #"],[" véhicules"," veículos"],[" images"," fotogramas"],
    [" objets"," objetos"],[" alertes"," alertas"],[" entrées"," entradas"],[" passages"," passagens"],
    [" · Ouvrir"," · Abrir"],[" · présent"," · presente"],[" · sorti"," · saiu"],
    ["Lieu non renseigné","Localização não definida"],["Début inconnu","Início desconhecido"],["Fin inconnue","Fim desconhecido"]
  ];
  function translate(value) {
    const selected=language();
    if (typeof value !== "string" || selected === "fr") return value;
    const key = value.trim();
    const english = messages.get(key);
    const direct = selected === "pt" ? (window.trafficPortuguese?.get(key) || window.trafficPortuguese?.get(english) || english) : english;
    if (direct) return value.replace(key, () => direct);
    for (const [pattern,replacement] of (selected === "pt" ? portuguesePatterns : patterns)) {
      if (pattern.test(key)) return value.replace(pattern, replacement);
    }
    if (!/\d| · |\//.test(key)) return value;
    return (selected === "pt" ? portugueseFragments : fragments).reduce((result, [from, to]) => result.replaceAll(from, to), value);
  }

  function updateText(node) {
    const current = node.nodeValue;
    const remembered = originals.get(node);
    const original = remembered && current === remembered.result ? remembered.original : current;
    const result = translate(original);
    if (result !== current) {
      const option = node.parentElement;
      if (option?.tagName === "OPTION" && !option.hasAttribute("value")) option.value = original.trim();
      node.nodeValue = result;
    }
    if (result !== original) originals.set(node, {original, result});
    else originals.delete(node);
  }

  function updateAttributes(element) {
    let remembered = attributes.get(element);
    for (const attribute of trackedAttributes) {
      const current = element.getAttribute(attribute);
      if (current === null) {
        remembered?.delete(attribute);
        continue;
      }
      const previous = remembered?.get(attribute);
      const original = previous && previous.result === current ? previous.original : current;
      const result = translate(original);
      if (result !== current) element.setAttribute(attribute, result);
      if (result !== original) {
        if (!remembered) attributes.set(element, remembered = new Map());
        remembered.set(attribute, {original, result});
      } else remembered?.delete(attribute);
    }
  }

  function apply(root = document.documentElement) {
    if (root.nodeType === Node.TEXT_NODE) {
      if (!root.parentElement?.closest("script,style,[data-no-translation]")) updateText(root);
      return;
    }
    if (root.nodeType !== Node.ELEMENT_NODE || root.closest("script,style,[data-no-translation]")) return;
    updateAttributes(root);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
      acceptNode(node) {
        return node.nodeType === Node.ELEMENT_NODE && node.matches("script,style,[data-no-translation]")
          ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
      }
    });
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node.nodeType === Node.TEXT_NODE) updateText(node);
      else updateAttributes(node);
    }
  }

  function refresh() {
    document.documentElement.lang = language();
    for (const select of document.querySelectorAll("[data-interface-language]")) select.value = language();
    if (language() !== "fr" || observer) apply();
  }

  let pendingLanguage;
  let savingLanguage=false;
  async function syncLanguage(value){
    pendingLanguage=value;
    if(savingLanguage)return;
    savingLanguage=true;
    try{
      while(pendingLanguage){
        const selected=pendingLanguage;
        pendingLanguage=null;
        let response;
        try{
          response=await fetch("/api/interface-language",{
            method:"PUT",headers:{"Content-Type":"application/json"},
            body:JSON.stringify({language:selected}),keepalive:true
          });
        }catch{}
        if(pendingLanguage)continue;
        document.dispatchEvent(new CustomEvent("traffic-language-sync",{detail:Boolean(response?.ok)}));
      }
    }finally{savingLanguage=false;}
  }

  function setLanguage(value) {
    localStorage.setItem(storageKey, ["en","pt"].includes(value) ? value : "fr");
    refresh();
    syncLanguage(language());
  }

  function init() {
    refresh();
    const initial=localStorage.getItem(storageKey);
    if(initial)syncLanguage(language());
    else fetch("/api/interface-language",{cache:"no-store"}).then(response=>response.ok?response.json():null).then(preference=>{
      if(preference&&!localStorage.getItem(storageKey)){
        localStorage.setItem(storageKey,preference.language);
        refresh();
      }
    }).catch(()=>{});
    observer = new MutationObserver(records => {
      const nodes = new Set();
      for (const record of records) {
        if (record.type === "childList") for (const node of record.addedNodes) nodes.add(node);
        else nodes.add(record.target);
      }
      if (language() !== "fr") for (const node of nodes) if (node.isConnected) apply(node);
    });
    observer.observe(document.documentElement, {subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:trackedAttributes});
    document.addEventListener("change", event => {
      if (event.target.matches("[data-interface-language]")) setLanguage(event.target.value);
    });
    window.addEventListener("storage", event => {if (event.key === storageKey) refresh();});
  }

  window.trafficLanguage = {
    add, translate, language, setLanguage, refresh,
    locale: () => ({en:"en-GB",fr:"fr-FR",pt:"pt-PT"})[language()],
    confirm: message => window.confirm(translate(message)),
    prompt: (message, value) => window.prompt(translate(message), value)
  };
  if (document.body) init();
  else document.addEventListener("DOMContentLoaded", init, {once:true});
})();
