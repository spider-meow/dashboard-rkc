# Dashboard live endurance (Apex Timing)

Collecteur + dashboard web pour une course d'endurance chronométrée par Apex Timing.
Voir [BRIEF.md](BRIEF.md) pour le cahier des charges.

## Installation

```bash
python -m venv .venv && source .venv/bin/activate   # Windows : .venv\Scripts\activate
pip install -r requirements.txt
python -m pytest -q                                  # 23 tests, doivent passer
```

## Vérifier sans course (démo simulée)

```bash
python run.py --demo --speed 60      # course de 4 h simulée, 1 min = 1 h
```

Ouvrir `http://localhost:8000`. Le panneau ⚙ Réglages permet de saisir l'équipe, les règles, les pilotes.

## Avant la course : tester la connexion réelle

```bash
python probe.py --seconds 120        # affiche et enregistre les frames bruts dans data/
python probe.py --sessions           # liste des sessions passées (S#)
python probe.py --download <id>      # télécharge un replay brut dans data/session_<id>.txt
```

Si la connexion échoue : ouvrir la page live Apex dans Chrome, DevTools > Network > WS, copier l'URL réelle puis
`python probe.py --ws-url wss://...` ou `APEX_WS_URL=wss://... python run.py`.
Le circuit se règle dans `race_config.json` (`"circuit": "rkc"`), les hôte/port sont relus dans `config.js` à chaque connexion.

## Le jour J

```bash
python run.py                        # live, enregistrement brut dans data/raw_YYYYMMDD_HHMM.jsonl
```

- L'URL réseau (`http://192.168.x.x:8000`) est affichée au démarrage, à ouvrir sur les téléphones (même Wi-Fi/hotspot).
- Après un crash : `python run.py --resume` relit le dernier enregistrement, reconstruit l'état (tours, relais, arrêts) et repasse en live.
- Rejouer un enregistrement : `python run.py --replay data/raw_xxx.jsonl --speed 10` (`--speed 0` = instantané).
- Garder le laptop branché, veille désactivée.
- Pas d'authentification : n'exposer que sur le réseau de l'équipe.

## Structure

| Fichier | Rôle |
|---|---|
| `rkc/protocol.py` | parsing des frames et du grid HTML |
| `rkc/state.py` | état de course (tours, relais, arrêts) à partir des événements `*`, `*in`, `*out` |
| `rkc/dashboard.py` | calculs affichés (rythme, duel, classement corrigé, fenêtre d'arrêt…) |
| `rkc/collector.py` | WebSocket live avec reconnexion, replay |
| `rkc/server.py`, `static/index.html` | FastAPI + SSE, page unique |
| `rkc/simulate.py` | simulateur de course (tests, démo, répétition générale) |

## Limites connues

Le protocole a été implémenté d'après la documentation (non vérifié sur des données réelles au moment de l'écriture) :
ce qui doit être confirmé avec `probe.py` : codes du drapeau (`light|…`), contenu de `drteam`, forme des colonnes `gap`/`int`
en endurance, et format du replay `S#<id>` (pas encore converti en frames rejouables).
