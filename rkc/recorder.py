"""Enregistrement des frames bruts (jsonl) et relecture."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Iterator


class Recorder:
    def __init__(self, directory: str | Path = "data", path: str | Path | None = None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        if path is None:
            path = self.directory / time.strftime("raw_%Y%m%d_%H%M.jsonl")
        self.path = Path(path)
        self._fh = open(self.path, "a", encoding="utf-8")

    def frame(self, text: str, ts: float | None = None) -> None:
        self._write({"t": ts if ts is not None else time.time(), "d": text})

    def event(self, name: str, **info) -> None:
        self._write({"t": time.time(), "ev": name, **info})

    def _write(self, obj: dict) -> None:
        try:
            self._fh.write(json.dumps(obj, ensure_ascii=False) + "\n")
            self._fh.flush()
        except Exception:  # l'enregistrement ne doit jamais faire tomber le live
            pass

    def close(self) -> None:
        try:
            self._fh.close()
        except Exception:
            pass


def read_frames(path: str | Path) -> Iterator[tuple[float, str]]:
    """Itère (timestamp, texte) sur un fichier jsonl ; ignore événements et lignes invalides."""
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if "d" in obj and "t" in obj:
                yield float(obj["t"]), str(obj["d"])


def latest_recording(directory: str | Path = "data") -> Path | None:
    files = sorted(Path(directory).glob("raw_*.jsonl"), key=os.path.getmtime)
    return files[-1] if files else None
