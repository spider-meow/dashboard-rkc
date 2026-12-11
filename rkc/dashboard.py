"""Calcule le JSON affiché par le dashboard à partir de l'état et de la config."""
from __future__ import annotations

import statistics

from .state import RaceState, Team
from .util import parse_gap, parse_time_s


def _avg(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def stint_info(t: Team, now: float) -> dict | None:
    s = t.current_stint
    if s is None:
        return None
    return {"n": s.idx + 1, "driver": s.driver or t.driver_name, "duration_s": s.duration(now),
            "laps": len(s.laps), "estimated": s.estimated}


def measured_pit_loss(t: Team) -> float | None:
    """Temps perdu par arrêt : (tour d'entrée + tour de sortie) - 2 tours normaux, médiane sur les arrêts."""
    ref = t.avg_last(10)
    if ref is None:
        return None
    ref_ms = ref
    losses = []
    groups: list[list] = []  # tours "stand" consécutifs (entrée + sortie)
    cur: list = []
    for lap in t.laps:
        if lap.pit:
            cur.append(lap)
        elif cur:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)
    for g in groups:
        total = sum(x.ms for x in g)
        loss = (total - len(g) * ref_ms) / 1000.0
        if 5 <= loss <= 600:
            losses.append(loss)
    return statistics.median(losses) if losses else None


def _row(t: Team, now: float, me: Team | None) -> dict:
    s = t.current_stint
    return {
        "row": t.row, "pos": t.position, "kart": t.kart, "name": t.name, "laps": t.laps_count,
        "pits": t.pits_count, "gap": t.raw.get("gap", ""), "int": t.raw.get("int", ""),
        "last_ms": t.last_lap_ms, "best_ms": t.best_lap_ms(), "avg5_ms": t.avg_last(5),
        "in_pit": t.in_pit, "driver": t.driver_name, "stint_s": s.duration(now) if s else None,
        "is_me": me is not None and t.row == me.row,
    }


def _duel_side(me: Team, other: Team | None, ahead: bool, now: float) -> dict | None:
    if other is None:
        return None
    # écart affiché : l'intervalle de celui qui est derrière
    behind_team = me if ahead else other
    gap_text = behind_team.raw.get("int", "")
    gap_s, gap_laps = parse_gap(gap_text)
    a_me, a_ot = me.avg_last(5), other.avg_last(5)
    rate = None
    if a_me is not None and a_ot is not None:
        rate = ((a_ot - a_me) if ahead else (a_me - a_ot)) / 1000.0  # >0 : l'écart se réduit
    catch = None
    if gap_s is not None and rate is not None and rate > 0.02:
        catch = gap_s / rate
    s = other.current_stint
    return {"row": other.row, "pos": other.position, "kart": other.kart, "name": other.name,
            "gap_text": gap_text, "gap_s": gap_s, "gap_laps": gap_laps, "rate_s_per_lap": rate,
            "catch_laps": catch, "avg5_ms": a_ot, "last_ms": other.last_lap_ms,
            "pits": other.pits_count, "in_pit": other.in_pit,
            "stint_s": s.duration(now) if s else None, "driver": other.driver_name}


def build_dashboard(state: RaceState, cfg, now: float) -> dict:
    ordered = state.ordered()
    me = state.find_team(cfg["team_name"] or "", cfg["kart_number"])
    remaining = state.remaining_s(now)
    race_min = cfg["race_duration_min"]
    out: dict = {
        "now": now,
        "session": {"mode": state.mode, **state.session},
        "remaining_s": remaining,
        "race_duration_s": race_min * 60 if race_min else None,
        "teams_count": len(ordered),
        "candidates": [{"row": t.row, "kart": t.kart, "name": t.name} for t in ordered],
        "config": dict(cfg.data),
        "me": None, "duel": None, "neighbors": None, "corrected": None,
        "stints": None, "drivers": None, "pit": None,
        "standings": [_row(t, now, me) for t in ordered],
        "errors": state.errors,
    }
    if me is None:
        return out

    min_stops = cfg["min_pit_stops"]
    cur = me.current_stint
    max_s = cfg["max_stint_min"] * 60 if cfg["max_stint_min"] else None
    min_s = cfg["min_stint_min"] * 60 if cfg["min_stint_min"] else None
    stint = stint_info(me, now)
    if stint is not None:
        d = stint["duration_s"]
        stint["max_s"], stint["min_s"] = max_s, min_s
        stint["to_max_s"] = (max_s - d) if max_s else None
        level = "ok"
        if max_s:
            if max_s - d <= 120:
                level = "crit"
            elif max_s - d <= 300:
                level = "warn"
        stint["level"] = level
    # rythme
    ok_laps = me.ok_lap_times()
    prev_avg = None
    if len(me.stints) >= 2:
        prev = [l.ms for l in me.stints[-2].laps if l.ok]
        prev_avg = _avg(prev)
    avg5 = me.avg_last(5)
    pace = {"last_ms": me.last_lap_ms, "best_ms": me.best_lap_ms(), "avg5_ms": avg5,
            "prev_stint_avg_ms": prev_avg,
            "trend_s": ((avg5 - prev_avg) / 1000.0) if (avg5 is not None and prev_avg is not None) else None,
            "ok_laps": len(ok_laps),
            "recent": [{"ms": l.ms, "ok": l.ok} for l in me.laps[-20:]]}
    out["me"] = {
        "row": me.row, "kart": me.kart, "name": me.name, "pos": me.position, "laps": me.laps_count,
        "pits": me.pits_count, "pits_required": min_stops,
        "pits_left": max(0, min_stops - me.pits_count) if min_stops is not None else None,
        "driver": me.driver_name, "driver_manual": bool(me.driver_override), "in_pit": me.in_pit,
        "stint": stint, "pace": pace, "status": me.status,
        "pit_since_s": (now - me.pit_in_ts) if (me.in_pit and me.pit_in_ts) else None,
        "last_pit_s": me.pit_durations[-1] if me.pit_durations else None,
        "min_pit_time_s": cfg["min_pit_time_s"],
    }
    # duel + voisins
    idx = next((i for i, t in enumerate(ordered) if t.row == me.row), None)
    if idx is not None:
        ahead = ordered[idx - 1] if idx > 0 else None
        behind = ordered[idx + 1] if idx + 1 < len(ordered) else None
        out["duel"] = {"ahead": _duel_side(me, ahead, True, now),
                       "behind": _duel_side(me, behind, False, now)}
        out["neighbors"] = {
            "ahead": [_row(t, now, me) for t in ordered[max(0, idx - 3):idx]],
            "behind": [_row(t, now, me) for t in ordered[idx + 1: idx + 4]],
        }
    # perte par arrêt
    measured = measured_pit_loss(me)
    pit_loss = cfg["pit_loss_s"] if cfg["pit_loss_s"] is not None else measured
    out["pit"] = {"loss_measured_s": measured, "loss_used_s": pit_loss,
                  "durations_s": list(me.pit_durations)}
    # classement corrigé
    if min_stops is not None and pit_loss is not None:
        ref_lap = (avg5 or 70000) / 1000.0
        rows = []
        for t in ordered:
            if t.position == 1:
                g = 0.0
            else:
                gs, gl = parse_gap(t.raw.get("gap"))
                g = gs if gs is not None else (gl * ref_lap if gl is not None else None)
            if g is None:
                continue
            left = max(0, min_stops - t.pits_count)
            rows.append({"row": t.row, "pos": t.position, "kart": t.kart, "name": t.name,
                         "pits": t.pits_count, "pits_left": left, "gap_s": g,
                         "corrected_s": g + left * pit_loss, "is_me": t.row == me.row})
        rows.sort(key=lambda r: r["corrected_s"])
        base = rows[0]["corrected_s"] if rows else 0
        for i, r in enumerate(rows):
            r["corr_pos"] = i + 1
            r["corrected_rel_s"] = r["corrected_s"] - base
        my = next((r for r in rows if r["is_me"]), None)
        if my:
            for r in rows:
                r["vs_me_s"] = r["corrected_s"] - my["corrected_s"]
        out["corrected"] = rows
    # relais + pilotes
    stints = []
    per_driver: dict[str, dict] = {}
    for s in me.stints:
        oks = [l.ms for l in s.laps if l.ok]
        dur = s.duration(now)
        best = min((l.ms for l in s.laps if l.valid), default=None)
        stints.append({"n": s.idx + 1, "driver": s.driver or "?", "duration_s": dur, "laps": len(s.laps),
                       "avg_ms": _avg(oks), "best_ms": best, "open": s.open, "estimated": s.estimated})
        d = per_driver.setdefault(s.driver or "?", {"driver": s.driver or "?", "stints": 0, "time_s": 0.0,
                                                    "laps": 0, "ok": [], "best_ms": None})
        d["stints"] += 1
        d["time_s"] += dur
        d["laps"] += len(s.laps)
        d["ok"].extend(oks)
        if best is not None and (d["best_ms"] is None or best < d["best_ms"]):
            d["best_ms"] = best
    out["stints"] = stints
    need = cfg["min_driving_time_per_driver_min"]
    drivers = []
    for name in list(dict.fromkeys(list(cfg["drivers"] or []) + list(per_driver))):
        d = per_driver.get(name, {"stints": 0, "time_s": 0.0, "laps": 0, "ok": [], "best_ms": None})
        row = {"driver": name, "stints": d["stints"], "time_s": d["time_s"], "laps": d["laps"],
               "avg_ms": _avg(d["ok"]), "best_ms": d["best_ms"]}
        if need:
            row["missing_s"] = max(0.0, need * 60 - d["time_s"])
        drivers.append(row)
    out["drivers"] = drivers
    # fenêtre d'arrêt (P3)
    window = None
    if remaining is not None and (max_s or min_s or min_stops is not None):
        elapsed = cur.duration(now) if cur else 0.0
        left = max(0, min_stops - me.pits_count) if min_stops is not None else None
        w = {"stops_left": left, "elapsed_s": elapsed,
             "opens_in_s": max(0.0, min_s - elapsed) if min_s else 0.0,
             "closes_in_s": (max_s - elapsed) if max_s else None,
             "avg_stint_needed_s": (remaining / (left + 1)) if left is not None else None}
        w["feasible"] = True
        if w["avg_stint_needed_s"] and max_s and w["avg_stint_needed_s"] > max_s:
            w["feasible"] = False
        missing = sum(d.get("missing_s", 0) for d in drivers)
        w["driving_missing_s"] = missing if need else None
        if need and missing > remaining:
            w["feasible"] = False
        window = w
    out["window"] = window
    return out


def laps_payload(state: RaceState, row: str, limit: int = 200) -> dict:
    t = state.teams.get(row)
    if t is None:
        return {"row": row, "name": "", "laps": []}
    laps = t.laps[-limit:]
    first = len(t.laps) - len(laps)
    return {"row": row, "name": t.name, "kart": t.kart,
            "laps": [{"n": first + i + 1, "ms": l.ms, "pit": l.pit, "valid": l.valid, "stint": l.stint}
                     for i, l in enumerate(laps)]}
