"""Configuration de course (race_config.json), modifiable à chaud."""
from __future__ import annotations

import json
import threading
from pathlib import Path

DEFAULTS: dict = {
    "circuit": "rkc",
    "team_name": "",
    "kart_number": None,
    "race_duration_min": None,
    "drivers": [],
    "min_pit_stops": None,
    "max_stint_min": None,
    "min_stint_min": None,
    "min_pit_time_s": None,
    "pit_loss_s": None,
    "min_driving_time_per_driver_min": None,
    "lap_filter_ms": [30000, 300000],
}

_NUM_KEYS = ("race_duration_min", "max_stint_min", "min_stint_min", "min_pit_time_s",
             "pit_loss_s", "min_driving_time_per_driver_min")


def _num(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        f = float(str(v).replace(",", "."))
    except ValueError:
        return None
    return f if f >= 0 else None


def sanitize(raw: dict) -> dict:
    """Valide et normalise une config partielle ; ignore les clés inconnues/invalides."""
    out: dict = {}
    if "circuit" in raw:
        c = str(raw["circuit"] or "").strip().lower()
        out["circuit"] = c or DEFAULTS["circuit"]
    if "team_name" in raw:
        out["team_name"] = str(raw["team_name"] or "").strip()
    if "kart_number" in raw:
        k = raw["kart_number"]
        out["kart_number"] = None if k is None or str(k).strip() == "" else str(k).strip()
    for key in _NUM_KEYS:
        if key in raw:
            out[key] = _num(raw[key])
    if "min_pit_stops" in raw:
        v = _num(raw["min_pit_stops"])
        out["min_pit_stops"] = None if v is None else int(v)
    if "drivers" in raw:
        d = raw["drivers"]
        if isinstance(d, str):
            d = d.replace("\n", ",").split(",")
        out["drivers"] = [str(x).strip() for x in (d or []) if str(x).strip()]
    if "lap_filter_ms" in raw:
        lf = raw["lap_filter_ms"]
        try:
            lo, hi = int(lf[0]), int(lf[1])
            if 0 <= lo < hi:
                out["lap_filter_ms"] = [lo, hi]
        except (TypeError, ValueError, IndexError):
            pass
    return out


class Config:
    def __init__(self, path: str | Path = "race_config.json"):
        self.path = Path(path)
        self._lock = threading.Lock()
        self.data: dict = json.loads(json.dumps(DEFAULTS))
        self.load()

    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self.data.update(sanitize(raw))
        except FileNotFoundError:
            pass
        except Exception as exc:  # fichier cassé : on garde les valeurs par défaut
            print(f"[config] {self.path} illisible ({exc}), valeurs par défaut")

    def update(self, partial: dict) -> dict:
        with self._lock:
            self.data.update(sanitize(partial))
            self.save()
            return dict(self.data)

    def save(self) -> None:
        try:
            self.path.write_text(json.dumps(self.data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except Exception as exc:
            print(f"[config] écriture impossible: {exc}")

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def get(self, key, default=None):
        v = self.data.get(key, DEFAULTS.get(key))
        return default if v is None else v
