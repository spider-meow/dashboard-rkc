"""Collecteur : live WebSocket (avec reconnexion), replay de fichier, enregistrement brut."""
from __future__ import annotations

import asyncio
import time
from typing import Callable, Iterable

from . import apex
from .recorder import Recorder
from .state import RaceState

BACKOFF = (1, 2, 5, 10)
IDLE_TIMEOUT_S = 120  # le serveur envoie un "\n" toutes les 60 s


class Clock:
    """Horloge live (heure réelle)."""

    def now(self) -> float:
        return time.time()


class SimClock:
    """Horloge de replay : le temps simulé avance `speed` fois plus vite que le temps réel."""

    def __init__(self, start_ts: float, speed: float):
        self.start_ts, self.speed = start_ts, speed
        self._mono0 = time.monotonic()
        self._frozen: float | None = None

    def now(self) -> float:
        if self._frozen is not None:
            return self._frozen
        return self.start_ts + (time.monotonic() - self._mono0) * self.speed

    def freeze(self, ts: float) -> None:
        self._frozen = ts


class Collector:
    def __init__(self, state: RaceState, recorder: Recorder | None = None, kind: str = "live"):
        self.state = state
        self.recorder = recorder
        self.kind = kind  # live | replay | demo
        self.clock: Clock | SimClock = Clock()
        self.connected = False
        self.url = ""
        self.last_msg_clock: float | None = None  # horloge de course du dernier message
        self.disconnected_since: float | None = time.time()
        self.last_error = ""
        self.reconnects = 0
        self.frames = 0
        self.finished = False  # replay terminé
        self.speed = 1.0

    # --- alimentation -----------------------------------------------------
    def feed(self, text: str, ts: float, record: bool = True) -> None:
        if record and self.recorder is not None:
            self.recorder.frame(text, ts)
        self.frames += 1
        self.last_msg_clock = ts
        self.state.apply_frame(text, ts)

    def status(self) -> dict:
        now = self.clock.now()
        age = (now - self.last_msg_clock) if self.last_msg_clock is not None else None
        if self.kind == "live":
            label = "LIVE" if self.connected else "DISCONNECTED"
        else:
            label = "ENDED" if self.finished else "REPLAY"
        down = None
        if self.kind == "live" and not self.connected and self.disconnected_since is not None:
            down = time.time() - self.disconnected_since
        return {"kind": self.kind, "label": label, "connected": self.connected, "url": self.url,
                "age_s": age, "down_s": down, "reconnects": self.reconnects, "frames": self.frames,
                "error": self.last_error, "speed": self.speed}

    # --- live -------------------------------------------------------------
    async def run_live(self, get_urls: Callable[[], list[str]]) -> None:
        import websockets

        attempt = 0
        idx = 0
        while True:
            urls = await asyncio.to_thread(get_urls)  # lecture HTTP de config.js hors boucle
            url = urls[idx % len(urls)]
            self.url = url
            got_data = False
            try:
                async with websockets.connect(url, origin=apex.ORIGIN, open_timeout=15,
                                              ping_interval=None, max_size=None) as ws:
                    self.connected = True
                    self.disconnected_since = None
                    self.last_error = ""
                    if self.recorder:
                        self.recorder.event("connect", url=url)
                    while True:
                        msg = await asyncio.wait_for(ws.recv(), timeout=IDLE_TIMEOUT_S)
                        if isinstance(msg, bytes):
                            msg = msg.decode("utf-8", errors="replace")
                        got_data = True
                        attempt = 0
                        self.feed(msg, time.time())
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.last_error = f"{type(exc).__name__}: {exc}"[:200]
            self.connected = False
            if self.disconnected_since is None:
                self.disconnected_since = time.time()
            self.reconnects += 1
            if self.recorder:
                self.recorder.event("disconnect", error=self.last_error)
            if not got_data:
                idx += 1  # essaie l'autre URL (wss <-> ws)
            await asyncio.sleep(BACKOFF[min(attempt, len(BACKOFF) - 1)])
            attempt += 1

    # --- replay -----------------------------------------------------------
    async def run_replay(self, frames: Iterable[tuple[float, str]], speed: float = 1.0,
                         record: bool = False) -> None:
        """Rejoue des frames (ts, texte). speed<=0 : instantané."""
        self.speed = speed
        self.connected = True
        self.disconnected_since = None
        it = iter(frames)
        first = next(it, None)
        if first is None:
            self.finished = True
            return
        t0, mono0 = first[0], time.monotonic()
        self.clock = SimClock(t0, speed) if speed > 0 else SimClock(t0, 1.0)
        last_ts = t0
        n = 0
        for ts, text in _chain(first, it):
            if speed > 0:
                delay = mono0 + (ts - t0) / speed - time.monotonic()
                if delay > 0.002:
                    await asyncio.sleep(delay)
            self.feed(text, ts, record=record)
            last_ts = ts
            n += 1
            if n % 200 == 0:
                await asyncio.sleep(0)
        self.clock.freeze(max(last_ts, self.clock.now() if speed > 0 else last_ts))
        self.finished = True


def _chain(first, rest):
    yield first
    yield from rest
