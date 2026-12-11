"""Répétition générale : course de 4 h complète rejouée instantanément, dashboard calculé en continu."""
import asyncio
import json

from rkc.collector import Collector
from rkc.config import Config
from rkc.dashboard import build_dashboard
from rkc.simulate import Simulator
from rkc.state import RaceState


def test_full_4h_replay_no_error(tmp_path):
    cfg = Config(tmp_path / "c.json")
    cfg.update({"team_name": "Équipe Démo", "min_pit_stops": 5, "max_stint_min": 45, "min_stint_min": 20,
                "race_duration_min": 240, "drivers": ["Pilote 1A", "Pilote 1B"], "pit_loss_s": None,
                "min_driving_time_per_driver_min": 30})
    sim = Simulator(n_teams=15, duration_s=4 * 3600, seed=11, reconnect_at=[1800, 7000])
    frames = sim.run()
    state = RaceState()
    col = Collector(state, None, "replay")
    snapshots = []
    for i, (ts, text) in enumerate(frames):
        col.feed(text, ts, record=False)
        if i % 25 == 0:
            d = build_dashboard(state, cfg, ts)
            json.dumps(d, default=str)
            snapshots.append(d)
    assert state.errors == 0
    assert len(frames) > 3000
    last = snapshots[-1]
    assert last["me"] is not None and last["me"]["pits"] >= 4
    assert any(s["window"] for s in snapshots) and any(s["corrected"] for s in snapshots)
    assert any(s["duel"] and s["duel"]["ahead"] for s in snapshots)
