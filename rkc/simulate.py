"""Simulateur de course d'endurance : produit des frames au format Apex.

Sert aux tests, à la démo (`python run.py --demo`) et à la répétition générale,
puisque le live Apex n'est pas toujours disponible.
"""
from __future__ import annotations

import bisect
import heapq
import random
from dataclasses import dataclass, field

from .util import fmt_ms

T0 = 1_800_000_000.0  # horodatage de départ arbitraire (déterministe)

# ids de colonnes volontairement "mélangés" : le parseur ne doit pas les supposer
DEFAULT_COLS = {"sta": "1", "rk": "2", "no": "3", "dr": "4", "llp": "5", "blp": "6",
                "gap": "7", "int": "8", "tlp": "9", "otr": "10", "pit": "11"}


@dataclass
class SimTeam:
    row: str
    kart: str
    name: str
    base_ms: float
    drivers: list[str]
    stint_s: float
    pit_s: float
    send_out_at_start: bool
    laps: int = 0
    last_cross: float = 0.0
    cross: list[float] = field(default_factory=list)
    stint_start: float = 0.0
    driver_idx: int = 0
    pits: int = 0
    best: int | None = None
    pit_due: bool = False
    cells: dict[str, str] = field(default_factory=dict)
    pos: int = 0


def _gap_text(a: SimTeam, b: SimTeam) -> str:
    """Écart de `a` sur `b` (b devant), au format affiché par Apex."""
    if a.laps == 0:
        return ""
    n = bisect.bisect_right(b.cross, a.last_cross)
    behind = n - a.laps
    if behind > 0:
        return f"{behind} Tour" + ("s" if behind > 1 else "")
    return f"{a.last_cross - b.cross[a.laps - 1]:.3f}"


class Simulator:
    def __init__(self, n_teams: int = 12, duration_s: float = 4 * 3600, seed: int = 1,
                 team_name: str = "Équipe Démo", cols: dict[str, str] | None = None,
                 reconnect_at: list[float] | None = None, n_drivers: int = 4):
        self.rng = random.Random(seed)
        self.duration_s = duration_s
        self.cols = dict(cols or DEFAULT_COLS)
        self.reconnect_at = sorted(reconnect_at or [])
        self.frames: list[tuple[float, str]] = []
        self.teams: list[SimTeam] = []
        names = [team_name] + [f"Team {chr(65 + i)}" for i in range(n_teams - 1)]
        for i, name in enumerate(names):
            self.teams.append(SimTeam(
                row=str(5000 + i), kart=str(10 + i * 3), name=name,
                base_ms=self.rng.uniform(67_000, 72_000),
                drivers=[f"Pilote {i + 1}{chr(65 + d)}" for d in range(n_drivers)],
                stint_s=self.rng.uniform(30, 42) * 60, pit_s=self.rng.uniform(55, 80),
                send_out_at_start=(i % 2 == 0)))
        for t in self.teams:
            t.cells = {k: "" for k in self.cols}
            t.cells.update({"sta": "", "no": t.kart, "dr": f"{t.name} [0:00]", "tlp": "0", "pit": "0"})
        self._order()

    # --- helpers ----------------------------------------------------------
    def _order(self) -> list[SimTeam]:
        order = sorted(self.teams, key=lambda t: (-t.laps, t.last_cross, t.row))
        for i, t in enumerate(order):
            t.pos = i + 1
        return order

    def _emit(self, ts: float, lines: list[str]) -> None:
        if lines:
            self.frames.append((ts, "\n".join(lines)))

    def _cell(self, t: SimTeam, ctype: str, value: str, css: str | None = None) -> str | None:
        if t.cells.get(ctype) == value and css is None:
            return None
        t.cells[ctype] = value
        return f"r{t.row}c{self.cols[ctype]}|{css or ctype}|{value}"

    def snapshot(self, ts: float) -> str:
        head = "".join(f'<td data-id="c{self.cols[k]}" data-type="{k}">{k}</td>' for k in self.cols)
        rows = []
        for t in sorted(self.teams, key=lambda x: x.pos):
            t.cells["rk"] = str(t.pos)
            cells = []
            for k in self.cols:
                cid = f"r{t.row}c{self.cols[k]}"
                if k == "no":
                    cells.append(f'<td><div data-id="{cid}">{t.cells[k]}</div></td>')
                else:
                    cells.append(f'<td data-id="{cid}" class="{k}">{t.cells[k]}</td>')
            rows.append(f'<tr data-id="r{t.row}">{"".join(cells)}</tr>')
        grid = f'<tbody><tr data-id="r0" class="head">{head}</tr>{"".join(rows)}</tbody>'
        remaining = max(0, int((self.duration_s - (ts - T0)) * 1000))
        return "\n".join(["init|r|", "title1||Endurance Démo", "title2||Course 4h",
                          f"dyn1|countdown|{remaining}", "light|lg|", "track||Piste démo",
                          f"grid||{grid}", "msg||"])

    # --- simulation -------------------------------------------------------
    def run(self) -> list[tuple[float, str]]:
        self.frames.append((T0, self.snapshot(T0)))
        heap: list[tuple[float, int, str, SimTeam]] = []
        seq = 0

        def push(ts, kind, team):
            nonlocal seq
            seq += 1
            heapq.heappush(heap, (ts, seq, kind, team))

        t_first = T0 + 1.0
        for t in self.teams:
            t.last_cross = T0
            t.stint_start = T0
            lines = [f"r{t.row}c{self.cols['dr']}|drteam|{t.drivers[0]} [0:00]"]
            if t.send_out_at_start:
                lines.insert(0, f"r{t.row}|*out|0")
            self._emit(t_first, lines)
            push(T0 + self.rng.uniform(1, 6) + t.base_ms / 1000, "lap", t)

        # chrono et keepalive
        extra: list[tuple[float, str]] = []
        k = 30
        while k < self.duration_s:
            extra.append((T0 + k + 0.2, f"dyn1|countdown|{int((self.duration_s - k) * 1000)}"))
            k += 30
        k = 60
        while k < self.duration_s:
            extra.append((T0 + k, "\n"))
            k += 60
        end = T0 + self.duration_s
        reconnects = [T0 + r for r in self.reconnect_at]

        while heap:
            ts, _, kind, t = heapq.heappop(heap)
            if ts > end + 5:
                break
            while reconnects and reconnects[0] <= ts:
                r = reconnects.pop(0)
                self.frames.append((r, self.snapshot(r)))
            if kind == "lap":
                self._on_lap(ts, t, push, end)
            elif kind == "in":
                self._emit(ts, [f"r{t.row}|*in|0"])
            elif kind == "out":
                t.driver_idx = (t.driver_idx + 1) % len(t.drivers)
                t.stint_start = ts
                self._emit(ts, [f"r{t.row}|*out|0",
                                f"r{t.row}c{self.cols['dr']}|drteam|{t.drivers[t.driver_idx]} [0:00]"])

        self.frames.append((end + 2, "light|lf|\ndyn1|countdown|0"))
        self.frames.extend(extra)
        self.frames.sort(key=lambda f: f[0])
        return self.frames

    def _on_lap(self, ts: float, t: SimTeam, push, end: float) -> None:
        ms = int(round((ts - t.last_cross) * 1000))
        t.laps += 1
        t.cross.append(ts)
        t.last_cross = ts
        lines = [f"r{t.row}|*|{ms}"]
        pit_lap = t.pit_due
        normal = t.base_ms * self.rng.uniform(0.985, 1.02)
        if not pit_lap and ms < (t.best or 10 ** 9) and ms > 40_000:
            t.best = ms
        for ctype, val in (("llp", fmt_ms(ms)), ("tlp", str(t.laps)),
                           ("blp", fmt_ms(t.best) if t.best else "")):
            c = self._cell(t, ctype, val)
            if c:
                lines.append(c)
        order = self._order()
        for i, x in enumerate(order):
            if i == 0:
                gap, intv = "", ""
            else:
                gap, intv = _gap_text(x, order[0]), _gap_text(x, order[i - 1])
            if x.laps == 0:
                gap = intv = ""
            for ctype, val in (("gap", gap), ("int", intv), ("rk", str(x.pos))):
                if x.cells.get(ctype) != val:
                    lines.append(self._cell(x, ctype, val))
                    if ctype == "rk":
                        lines.append(f"r{x.row}|#|{x.pos}")
        self._emit(ts, lines)
        # prochain événement
        if t.pit_due:
            t.pit_due = False
            t.pits += 1
            c = self._cell(t, "pit", str(t.pits))
            nxt_pit_in = ts + 4.0
            push(nxt_pit_in, "in", t)
            push(nxt_pit_in + t.pit_s, "out", t)
            push(ts + normal / 1000 + t.pit_s + self.rng.uniform(-2, 2), "lap", t)
            if c:
                self._emit(nxt_pit_in, [c])
        else:
            if ts - t.stint_start >= t.stint_s and ts + 600 < end:
                t.pit_due = True
            push(ts + normal / 1000, "lap", t)


def simulate(**kwargs) -> list[tuple[float, str]]:
    return Simulator(**kwargs).run()
