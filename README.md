<div align="center">

# 🏁 Dashboard endurance

**Le mur des stands, en direct.**
Chrono de relais, écarts, rythme et stratégie pour une course d'endurance karting chronométrée par [Apex Timing](https://www.apex-timing.com).

![Python](https://img.shields.io/badge/python-3.11+-4CC2FF?style=flat-square&logo=python&logoColor=white&labelColor=11161D)
![FastAPI](https://img.shields.io/badge/FastAPI-SSE-34D399?style=flat-square&logo=fastapi&logoColor=white&labelColor=11161D)
![Tests](https://img.shields.io/badge/tests-23%20passed-34D399?style=flat-square&labelColor=11161D)
![Status](https://img.shields.io/badge/status-beta-FBBF24?style=flat-square&labelColor=11161D)

<br>

<img src="docs/desktop.png" alt="Dashboard sur ordinateur" width="900">

</div>

<br>

## Sur téléphone, dans les mains du stand

<div align="center">
<img src="docs/mobile.png" alt="Dashboard sur téléphone : course, alerte de relais, rivaux" width="900">
</div>

<br>

## Ce qu'il fait

- **Relais** : chrono, pilote en piste, alerte ambre puis rouge avant la durée max
- **Duel** : écart devant et derrière, gain ou perte par tour, tours pour recoller
- **Rythme** : dernier tour, meilleur, moyenne sur 5, tendance d'un relais à l'autre
- **Stratégie** : classement corrigé des arrêts restants, fenêtre d'arrêt, perte par arrêt mesurée
- **Robuste** : reconnexion automatique, enregistrement brut de chaque frame, replay et reprise après crash

## Démarrer

```bash
pip install -r requirements.txt

python run.py --demo --speed 60     # course simulée de 4 h, sans réseau
python run.py                       # live Apex Timing
```

Ouvrir `http://localhost:8000`. L'adresse réseau pour les téléphones est affichée au lancement.
Équipe, règles et pilotes se règlent depuis ⚙ dans la page (ou dans `race_config.json`).

<details>
<summary>Autres commandes</summary>

<br>

```bash
python probe.py                                     # tester la connexion et enregistrer 2 min
python run.py --replay data/raw_xxx.jsonl --speed 10  # rejouer un enregistrement
python run.py --resume                              # reconstruire l'état après un crash
python -m pytest -q                                 # tests
```

</details>

<br>

<div align="center"><sub>Cahier des charges dans <a href="BRIEF.md">BRIEF.md</a></sub></div>
