# Brief : dashboard live endurance (Apex Timing)

Dashboard temps réel pour une course d'endurance karting chronométrée par **Apex Timing**.
Un laptop au stand (4G partagée) fait tourner le collecteur ; le dashboard s'ouvre sur le laptop et sur les téléphones de l'équipe (même réseau).

Principes :

- **Robustesse avant beauté** : le programme ne doit jamais planter sur une donnée inattendue.
- **Rien de spécifique à une course en dur** : circuit, équipe, règles d'arrêt, durées sont des paramètres (`race_config.json` ou UI), modifiables à chaud.
- Toute valeur de config `null` = la fonctionnalité correspondante est masquée.

## 1. Source des données : Apex Timing (pas d'API officielle)

Page publique : `https://www.apex-timing.com/live-timing/<circuit>/`.
Le fichier `https://www.apex-timing.com/live-timing/<circuit>/javascript/config.js` donne `configHost`, `configPort`, `configGMT`, `configRequestUrl` (à relire à chaque lancement).

### 1.1 WebSocket

- `wss://<configHost>:<configPort+3>/` ; repli non chiffré `ws://<configHost>:<configPort+2>/`.
- Le client **n'envoie jamais rien**. Le serveur envoie un `"\n"` toutes les 60 s ; sans message pendant 2 min, la connexion est considérée morte.
- Reconnexion automatique avec backoff (1, 2, 5, 10 s max). Le premier message de chaque connexion est un snapshot complet.
- L'URL WS doit pouvoir être surchargée (argument / variable d'env) pour corriger en 10 s.

### 1.2 Format des messages

Une frame = plusieurs lignes `sujet|verbe|valeur` séparées par `\n`.

Snapshot (premier frame) :

```
init|r|              r = course, p = essais/qualif, n = rien en live
title1||...          nom de l'événement
title2||...          nom de la session
dyn1|countdown|<ms>  ms restantes au moment de la RÉCEPTION
light|lg|            drapeau
track||...
grid||<tbody>...</tbody>   tout le tableau en HTML
msg||...
```

Deltas :

| Ligne | Sens |
|---|---|
| `r<row>c<col>\|<css>\|<valeur>` | mise à jour d'une cellule |
| `r<row>\|#\|<pos>` | nouvelle position |
| `r<row>\|*\|<ms>` | tour bouclé (source la plus fiable) |
| `r<row>\|*i1\|<ms>`, `*i2` | secteurs (souvent absents) |
| `r<row>\|*in\|0`, `r<row>\|*out\|0` | entrée / sortie des stands |
| `r<row>c<col>\|drteam\|Nom [M:SS]` | pilote actuel + durée du relais (si activé) |
| `r<row>c<col>\|notcXXX\|<num>` | changement de kart / catégorie |
| `dyn1\|countdown\|<ms>` | resynchro du chrono (~30 s) |
| `init\|...` | nouveau snapshot : reset de l'état |

### 1.3 Tableau HTML (`grid`)

- Ligne d'en-tête `<tr data-id="r0" class="head">` : chaque `<td data-id="cN" data-type="...">` définit les colonnes. **Ne jamais coder les numéros de colonne en dur.**
- data-types connus : `sta`, `rk`, `no`, `dr`, `llp`, `blp`, `gap`, `int`, `tlp`, `otr`, `pit`. Ignorer les inconnus.
- Lignes : `<tr data-id="r12345">`, cellules `data-id="r12345c4"` ; pour `no` le data-id est sur le `div` enfant.
- Le nom d'équipe peut contenir un suffixe `[M:SS]` à retirer.

### 1.4 Pièges (mode endurance)

- Certaines colonnes changent de sens sans nouveau `grid` : calculer **tours, temps au tour, relais à partir des événements `*`, `*in`, `*out`** ; les colonnes ne servent qu'à l'affichage brut.
- Filtre des temps au tour configurable (`lap_filter_ms`).
- Position envoyée deux fois (`#` et colonne `rk`) : ne pas compter double.
- Compte à rebours relatif à la réception : horodater et décompter côté serveur.
- Équipe sans `*in` initial : le premier tour démarre son premier relais.

### 1.5 HTTP (POST form sur `configRequestUrl` + `request.php`)

- `port=<configPort>&request=S#` : liste des sessions passées (`id#nom`).
- `port=<configPort>&request=S#<id>` : replay d'une session passée, format `init@index@<messages>`.
- Réponse `error` ou vide = pas de données.

## 2. Architecture

Un seul process, une seule commande (`python run.py`).

- Python 3.11+ : `websockets`, `FastAPI` + `uvicorn`.
- Collecteur : état en mémoire + **enregistrement de chaque frame brut horodaté** dans `data/raw_*.jsonl`.
- Mode replay : `python run.py --replay data/raw_xxx.jsonl --speed 10` (même code que le live).
- Frontend : une page HTML/JS sans framework ni build, mise à jour par Server-Sent Events, lisible sur téléphone (mode sombre, gros chiffres).
- Au démarrage : afficher l'URL locale et l'URL réseau (`http://192.168.x.x:8000`).
- Indicateur bien visible LIVE / DÉCONNECTÉ depuis Xs.

## 3. Contenu du dashboard

**P1 (indispensable)** : bandeau (temps restant, position, tours, arrêts faits/requis, drapeau) ; relais en cours (pilote, durée, alerte orange à -5 min / rouge à -2 min de la durée max) ; rythme (dernier, meilleur, moyenne 5 tours hors tours de stand, tendance vs relais précédent) ; duel devant/derrière (écart, gain/perte par tour, tours pour recoller) ; classement compact avec notre équipe surlignée.

**P2** : concurrents directs (3 devant / 3 derrière) ; classement corrigé des arrêts restants ; historique des relais par pilote ; graphique des temps au tour (nous + rival).

**P3** : fenêtre d'arrêt recommandée ; mesure automatique du temps perdu par arrêt.

## 4. Paramètres (`race_config.json`, éditables depuis l'UI)

| Clé | Rôle |
|---|---|
| `circuit` | slug Apex du circuit |
| `team_name`, `kart_number` | identification de notre équipe (nom d'abord, numéro en repli) |
| `race_duration_min` | durée de la course |
| `drivers` | liste des pilotes (saisie manuelle du pilote en cours) |
| `min_pit_stops` | arrêts requis |
| `max_stint_min`, `min_stint_min` | durée max / min d'un relais |
| `min_pit_time_s` | temps mini aux stands |
| `pit_loss_s` | temps perdu par arrêt (sinon mesuré automatiquement) |
| `min_driving_time_per_driver_min` | temps de conduite mini par pilote |
| `lap_filter_ms` | bornes de validité d'un temps au tour |

## 5. Plan de travail

1. `probe.py` : sonde WS + enregistrement + liste/téléchargement des sessions.
2. Parseur + modèle d'état, tests unitaires.
3. Serveur + page P1, testés en replay accéléré.
4. P2, puis P3.
5. Répétition générale : replay ×10 d'une course de 4 h sans erreur.

Plans de repli si la connexion directe est bloquée : polling `live_ajax.php`, puis userscript lisant le DOM de la page Apex ouverte.

## 6. Références (à lire, pas à copier)

- github.com/pawelangelow/apex-timing-mirror (MIT) : `docs/apex-protocol.md`
- github.com/mdurieuxx/apex-analyzer-v3 : `docs/ws-protocol-analysis.md`
- github.com/engijulian/Karting-CrewChief (MIT) : `docs/apex-timing-api.md`
- github.com/tankyx/LT-Analyzer (BSL, inspiration seulement)
