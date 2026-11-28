# Tricolor AI — supervision du trafic en interface web

L’interface opérateur est une application **HTML/CSS/JavaScript** servie par **FastAPI**. Le moteur d’inférence demeure en **Python**, avec YOLO, ByteTrack, Supervision, CUDA et TensorRT. Le navigateur reçoit les images annotées en direct par MJPEG et l’état des métriques/alertes par WebSocket.

L’interface web regroupe le choix de la source et du modèle, les annotations, l’éditeur de zones et lignes, les métriques, les alertes Telegram, les réglages, la carte des caméras et les vidéos enregistrées. Le code `app.py` / `app_modern.py` est conservé comme moteur de compatibilité caché pour réutiliser les fonctionnalités existantes pendant la migration ; aucune fenêtre Tkinter n’est présentée à l’opérateur.

Les mesures et alertes sont des aides à l’observation ; elles ne commandent pas de feux réels.

## Démarrer avec Docker Desktop sous Windows

Le conteneur reprend l’image locale `tricolorai:backend`, qui doit déjà contenir les dépendances CUDA et TensorRT du moteur. Le Dockerfile ajoute FastAPI/Uvicorn pour l’interface web ainsi qu’un écran X virtuel pour le moteur de compatibilité.

Depuis ce dossier, exécuter :

```powershell
docker compose -f compose.modern.yaml up -d --build
```

Ouvrir l’interface principale : [http://localhost:6082](http://localhost:6082). La carte caméra est aussi intégrée dans cette interface, et reste accessible directement sur [http://localhost:6082/map](http://localhost:6082/map). Le port noVNC de compatibilité reste disponible sur [http://localhost:6081/vnc.html?autoconnect=1&resize=scale](http://localhost:6081/vnc.html?autoconnect=1&resize=scale). Les ports sont publiés uniquement sur `127.0.0.1`.

Commandes utiles :

```powershell
docker compose -f compose.modern.yaml logs -f tricolorai-modern
docker compose -f compose.modern.yaml stop
docker compose -f compose.modern.yaml start
```

Docker Desktop doit être configuré pour exposer le GPU NVIDIA au conteneur. Le fichier Compose utilise les volumes persistants externes `tricolorai-data` et `tricolorai-config`. Les vidéos, modèles et paramètres de Telegram ne sont pas inclus dans Git ; le profil local sélectionné doit exister dans `/data`.

Les dossiers `Downloads`, `Videos`, `Pictures` et `Desktop` de l’utilisateur Windows sont montés en lecture seule pour parcourir les médias. Les vidéos exportées sont écrites dans `Downloads/TricolorAI`.

## Démarrer directement sur un poste avec environnement graphique

Avec Python 3.10 ou ultérieur et les dépendances du fichier `requirements.txt` :

```powershell
python app.py
```

## Données et vie privée

- Ne pas versionner de vidéos, poids de modèles (`.pt`, `.onnx`, `.engine`), fichiers `.env`, secrets Telegram, cookies X11 ou fichiers de logs.
- Les paramètres persistants et secrets locaux résident dans le volume Docker `tricolorai-config`.
- Le fichier `.gitignore` exclut les sorties locales, les poids, médias, journaux, fichiers compilés Python et le cookie X11.

## Compatibilité TensorRT

Les engines TensorRT sont liés à leur configuration d’export (GPU, version TensorRT/CUDA et dimensions d’entrée). L’application laisse Ultralytics lire la forme d’entrée enregistrée dans l’engine au lieu d’imposer une taille de 640 pixels. Un engine créé pour un autre matériel ou une autre version TensorRT peut devoir être réexporté.

