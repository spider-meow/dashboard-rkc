"""Modèle d'état de la course, alimenté frame par frame.

Tours, relais et arrêts sont calculés à partir des événements `*`, `*in`, `*out`
(les colonnes affichées changent de sens en endurance).
"""
from __future__ import annotations

from . import protocol as P
from .util import clean_text, norm_name, parse_int, parse_time_s, split_member, strip_suffix

FLAGS = {"lg": "green", "lr": "red", "ly": "yellow", "lf": "finish", "lc": "finish", "lo": "off"}


class Lap:
    __slots__ = ("ts", "ms", "valid", "pit", "stint")

    def __init__(self, ts: float, ms: int, valid: bool, pit: bool, stint: int):
        self.ts, self.ms, self.valid, self.pit, self.stint = ts, ms, valid, pit, stint

    @property
    def ok(self) -> bool:
        """Tour représentatif du rythme (valide et hors passage aux stands)."""
        return self.valid and not self.pit


class Stint:
    def __init__(self, idx: int, driver: str, start_ts: float, estimated: bool = False):
        self.idx = idx
        self.driver = driver
        self.start_ts = start_ts
        self.end_ts: float | None = None
        self.estimated = estimated
        self.laps: list[Lap] = []

    def duration(self, now: float) -> float:
        return max(0.0, (self.end_ts if self.end_ts is not None else now) - self.start_ts)

    @property
    def open(self) -> bool:
        return self.end_ts is None


class Team:
    def __init__(self, row: str):
        self.row = row
        self.kart = ""
        self.name = ""
        self.status = ""
        self.position: int | None = None
        self.driver = ""
        self.driver_override = ""
        self.driver_elapsed: int | None = None  # durée de relais annoncée par `drteam`
        self.driver_ts: float | None = None
        self.raw: dict[str, str] = {}  # data-type -> dernier texte affiché
        self.laps: list[Lap] = []
        self.stints: list[Stint] = []
        self.laps_own = 0
        self.laps_offset = 0
        self.pits_own = 0
        self.pits_offset = 0
        self.in_pit = False
        self.outlap_pending = False
        self.pit_in_ts: float | None = None
        self.pit_durations: list[float] = []
        self.last_lap_ms: int | None = None
        # dernier temps reçu par la colonne `llp` et pas encore compté (repli si `*` arrive vide)
        self.pending_lap_ms: int | None = None
        self.sectors: dict[str, int] = {}

    # --- valeurs dérivées -------------------------------------------------
    @property
    def laps_count(self) -> int:
        return max(0, self.laps_offset + self.laps_own)

    @property
    def pits_count(self) -> int:
        return max(0, self.pits_offset + self.pits_own)

    @property
    def driver_name(self) -> str:
        return self.driver_override or self.driver

    @property
    def current_stint(self) -> Stint | None:
        """Relais en cours (None si aux stands ou pas encore démarré)."""
        if self.stints and self.stints[-1].open:
            return self.stints[-1]
        return None

    def ok_lap_times(self) -> list[int]:
        return [lap.ms for lap in self.laps if lap.ok]

    def best_lap_ms(self) -> int | None:
        valid = [lap.ms for lap in self.laps if lap.valid]
        return min(valid) if valid else None

    def avg_last(self, n: int = 5) -> float | None:
        times = self.ok_lap_times()[-n:]
        return sum(times) / len(times) if times else None

    def resync_counters(self) -> None:
        v = parse_int(self.raw.get("tlp"))
        if v is not None:
            self.laps_offset = v - self.laps_own
        v = parse_int(self.raw.get("pit"))
        if v is not None:
            self.pits_offset = v - self.pits_own


class RaceState:
    def __init__(self, lap_filter: tuple[int, int] = (30000, 300000)):
        self.lap_filter = (int(lap_filter[0]), int(lap_filter[1]))
        self.frames = 0
        self.errors = 0
        self._prev: tuple[str, str, dict[str, Team]] | None = None
        self._reset("n")

    # --- gestion de session ----------------------------------------------
    def _reset(self, mode: str) -> None:
        self.mode = mode
        self.session: dict[str, str] = {"title1": "", "title2": "", "track": "", "msg": "", "flag": ""}
        self.countdown_ms: int | None = None
        self.countdown_ts: float | None = None
        self.col_type: dict[str, str] = {}
        self.teams: dict[str, Team] = {}

    def set_lap_filter(self, lo: int, hi: int) -> None:
        self.lap_filter = (int(lo), int(hi))
        for t in self.teams.values():
            for lap in t.laps:
                lap.valid = lo <= lap.ms <= hi

    def remaining_s(self, now: float) -> float | None:
        if self.countdown_ms is None or self.countdown_ts is None:
            return None
        return max(0.0, self.countdown_ms / 1000.0 - (now - self.countdown_ts))

    # --- entrée principale ------------------------------------------------
    def apply_frame(self, text: str, ts: float) -> None:
        self.frames += 1
        for m in P.parse_frame(text):
            try:
                self._apply(m, ts)
            except Exception:  # une ligne illisible ne doit jamais casser le flux
                self.errors += 1
        self._finish_frame()

    def _apply(self, m: P.Msg, ts: float) -> None:
        subj = m.subject
        if subj == "init":
            self._on_init(m.key, ts)
        elif subj in ("title1", "title2", "track", "msg"):
            self.session[subj] = clean_text(m.value)
        elif subj == "grid":
            self._on_grid(m.value, ts)
        elif subj == "light":
            self.session["flag"] = FLAGS.get(m.key, m.key)
        elif subj == "dyn1":
            if m.key == "countdown":
                v = parse_int(m.value.strip())
                if v is not None:
                    self.countdown_ms, self.countdown_ts = v, ts
        else:
            parsed = P.parse_subject(subj)
            if parsed:
                row, col = parsed
                if col is None:
                    self._on_row_event(row, m.key, m.value, ts)
                else:
                    self._on_cell(row, col, m.key, m.value, ts)

    def _on_init(self, mode: str, ts: float) -> None:
        # on garde l'historique pour le cas d'une simple reconnexion (même session)
        self._prev = (self.mode, self.session.get("title2", ""), self.teams)
        self._reset(mode or "n")

    def _finish_frame(self) -> None:
        prev = getattr(self, "_prev", None)
        if prev is None:
            return
        self._prev = None
        pmode, ptitle, pteams = prev
        if pmode == self.mode and ptitle == self.session.get("title2", "") and self.mode in ("r", "p"):
            for row, old in pteams.items():
                new = self.teams.get(row)
                if new is None:
                    continue
                for attr in ("laps", "stints", "laps_own", "pits_own", "in_pit", "outlap_pending",
                             "pit_in_ts", "pit_durations", "last_lap_ms", "driver_override", "sectors"):
                    setattr(new, attr, getattr(old, attr))
                if not new.driver and old.driver:
                    new.driver = old.driver
                new.laps_offset, new.pits_offset = old.laps_offset, old.pits_offset
                new.resync_counters()

    # --- grid / cellules --------------------------------------------------
    def _team(self, row: str) -> Team:
        t = self.teams.get(row)
        if t is None:
            t = self.teams[row] = Team(row)
        return t

    def _on_grid(self, html_text: str, ts: float) -> None:
        grid = P.parse_grid(html_text)
        self.col_type = dict(grid.columns)
        self.teams = {}
        for r in grid.rows:
            t = self._team(r.row)
            for col, text in r.cells.items():
                self._set_cell(t, self.col_type.get(col), text)

    def _set_cell(self, t: Team, ctype: str | None, value: str) -> None:
        if not ctype:
            return
        text = clean_text(value)
        t.raw[ctype] = text
        if ctype == "rk":
            v = parse_int(text)
            if v:
                t.position = v
        elif ctype == "no":
            if text:
                t.kart = text
        elif ctype == "dr":
            name = strip_suffix(text)
            if name:
                t.name = name
        elif ctype == "sta":
            t.status = text
        elif ctype in ("tlp", "pit"):
            t.resync_counters()

    def _on_cell(self, row: str, col: str, css: str, value: str, ts: float) -> None:
        t = self._team(row)
        if css == "drteam":
            self._on_driver(t, value, ts)
            return
        ctype = self.col_type.get("%s" % col)
        if css.startswith("notc") and ctype is None:
            return
        self._set_cell(t, ctype, value)
        if ctype == "llp":
            secs = parse_time_s(clean_text(value))
            if secs:
                t.pending_lap_ms = int(round(secs * 1000))

    def _on_driver(self, t: Team, value: str, ts: float) -> None:
        name, elapsed = split_member(value)
        if name:
            t.driver = name
            cur = t.current_stint
            if cur is not None and not t.driver_override and not cur.laps:
                cur.driver = name
        t.driver_elapsed, t.driver_ts = elapsed, ts

    # --- événements de ligne ---------------------------------------------
    def _on_row_event(self, row: str, key: str, value: str, ts: float) -> None:
        t = self._team(row)
        if key == "#":
            v = parse_int(value.strip())
            if v:
                t.position = v  # affectation, pas incrément : pas de double comptage avec `rk`
        elif key == "*":
            ms = parse_int(value.strip())
            if not ms:
                # `*` vide (observé sur certains circuits, ex. Cap Karting) : le temps du tour
                # est arrivé juste avant dans la colonne `llp`. Sans temps en attente (ex. signal
                # de départ), on ignore.
                ms = t.pending_lap_ms
            t.pending_lap_ms = None
            if ms:
                self._on_lap(t, ms, ts)
        elif key in ("*i1", "*i2", "*i3"):
            ms = parse_int(value.strip())
            if ms:
                t.sectors[key[1:]] = ms
        elif key == "*in":
            self._on_pit_in(t, ts)
        elif key == "*out":
            self._on_pit_out(t, ts)

    def _new_stint(self, t: Team, start_ts: float, estimated: bool) -> Stint:
        s = Stint(len(t.stints), t.driver_name, start_ts, estimated)
        t.stints.append(s)
        return s

    def _on_lap(self, t: Team, ms: int, ts: float) -> None:
        t.laps_own += 1
        t.last_lap_ms = ms
        # premier tour sans `*out`/`*in` : il démarre le premier relais
        if not t.in_pit and (not t.stints or not t.stints[-1].open):
            self._new_stint(t, ts - ms / 1000.0, estimated=True)
        lo, hi = self.lap_filter
        pit = t.in_pit or t.outlap_pending
        lap = Lap(ts, ms, lo <= ms <= hi, pit, t.stints[-1].idx if t.stints else 0)
        t.laps.append(lap)
        if t.stints:
            t.stints[-1].laps.append(lap)
        t.outlap_pending = False

    def _on_pit_in(self, t: Team, ts: float) -> None:
        if t.in_pit:
            return
        t.in_pit = True
        t.pit_in_ts = ts
        t.pits_own += 1
        if t.stints and t.stints[-1].open:
            t.stints[-1].end_ts = ts

    def _on_pit_out(self, t: Team, ts: float) -> None:
        if t.pit_in_ts is not None:
            t.pit_durations.append(max(0.0, ts - t.pit_in_ts))
        t.in_pit = False
        t.pit_in_ts = None
        t.outlap_pending = True
        if t.stints and t.stints[-1].open:  # `*in` manqué : on ferme le relais précédent
            t.stints[-1].end_ts = ts
        self._new_stint(t, ts, estimated=False)

    # --- API pour le dashboard -------------------------------------------
    def find_team(self, team_name: str = "", kart_number: str | None = None) -> Team | None:
        if kart_number not in (None, ""):
            k = str(kart_number).strip()
            for t in self.teams.values():
                if t.kart == k:
                    return t
        n = norm_name(team_name)
        if n:
            for t in self.teams.values():
                if norm_name(t.name) == n:
                    return t
            if len(n) >= 3:
                for t in self.teams.values():
                    tn = norm_name(t.name)
                    if tn and (n in tn or tn in n):
                        return t
        return None

    def set_driver_override(self, row: str, name: str) -> bool:
        t = self.teams.get(row)
        if t is None:
            return False
        t.driver_override = name.strip()
        cur = t.current_stint
        if cur is not None and t.driver_override:
            cur.driver = t.driver_override
        return True

    def ordered(self) -> list[Team]:
        big = 10 ** 6
        return sorted(self.teams.values(), key=lambda t: (t.position or big, t.row))
