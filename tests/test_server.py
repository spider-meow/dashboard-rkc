import asyncio

from fastapi.testclient import TestClient

from rkc.collector import Collector
from rkc.config import Config
from rkc.server import Context, create_app
from rkc.simulate import Simulator
from rkc.state import RaceState


def make_app(tmp_path, frames_n=400):
    cfg = Config(tmp_path / "cfg.json")
    state = RaceState()
    col = Collector(state, None, "demo")
    frames = Simulator(n_teams=6, duration_s=3600, seed=2).run()[:frames_n]
    asyncio.run(col.run_replay(frames, speed=0))
    return create_app(Context(state, cfg, col)), state, cfg


def test_api_flow(tmp_path):
    app, state, cfg = make_app(tmp_path)
    with TestClient(app) as c:
        assert "<title>" in c.get("/").text
        d = c.get("/api/state").json()
        assert d["me"] is None and len(d["standings"]) == 6      # équipe non configurée
        assert d["conn"]["kind"] == "demo"
        r = c.post("/api/config", json={"team_name": "équipe démo", "min_pit_stops": "3", "max_stint_min": 45,
                                        "drivers": "A, B", "junk": 1, "lap_filter_ms": [40000, 200000]})
        assert r.status_code == 200 and r.json()["min_pit_stops"] == 3 and r.json()["drivers"] == ["A", "B"]
        assert "junk" not in r.json()
        assert state.lap_filter == (40000, 200000)
        d = c.get("/api/state").json()
        assert d["me"]["name"] == "Équipe Démo" and d["me"]["pits_required"] == 3
        assert c.post("/api/driver", json={"name": "B"}).json()["driver"] == "B"
        assert c.get("/api/state").json()["me"]["driver"] == "B"
        assert c.get(f"/api/laps/{d['me']['row']}").json()["laps"]
        assert c.get("/api/laps/nope").json()["laps"] == []
        assert c.post("/api/config", data="pas du json").status_code == 400
        # fichier de config persisté
        assert Config(tmp_path / "cfg.json")["team_name"] == "équipe démo"


def test_config_null_values_hide_features(tmp_path):
    app, state, cfg = make_app(tmp_path)
    cfg.update({"team_name": "Équipe Démo"})
    with TestClient(app) as c:
        d = c.get("/api/state").json()
        assert d["me"]["pits_required"] is None and d["corrected"] is None and d["window"] is None
        assert d["me"]["stint"]["max_s"] is None
