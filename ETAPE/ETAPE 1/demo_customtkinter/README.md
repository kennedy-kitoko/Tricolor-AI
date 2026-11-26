# Tricolor AI — interface d’observation du trafic

Cette application **CustomTkinter** analyse une vidéo ou une caméra avec YOLO, suit les objets avec ByteTrack et présente les mesures de circulation dans un tableau de bord. Elle permet notamment de choisir un modèle (`.pt`, `.onnx` ou `.engine`), les classes et le seuil de confiance, les annotations et leurs couleurs, de dessiner des zones et lignes, et d’enregistrer la vidéo traitée. L’alerte d’immobilité peut transmettre des images annotées sur Telegram lorsque les identifiants Telegram sont configurés localement.

Les mesures et alertes sont des aides à l’observation ; elles ne commandent pas de feux réels.

## Démarrer avec Docker Desktop sous Windows

Le conteneur reprend l’image locale `tricolorai:backend`, qui doit déjà contenir les dépendances CUDA et TensorRT utilisées par le projet. Le Dockerfile ajoute uniquement Xvfb, un gestionnaire de fenêtres léger et noVNC pour afficher l’interface Tkinter dans le navigateur.

Depuis ce dossier, exécuter :

```powershell
docker compose up -d --build
```

Ouvrir ensuite [http://localhost:6080/vnc.html?autoconnect=1&resize=scale](http://localhost:6080/vnc.html?autoconnect=1&resize=scale). Le port noVNC est publié uniquement sur `127.0.0.1`.

Commandes utiles :

```powershell
docker compose logs -f tricolorai
docker compose stop
docker compose start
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

