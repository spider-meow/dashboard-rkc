import asyncio
import json

import websockets

from rkc import collector as C
from rkc.recorder import Recorder, read_frames
from rkc.simulate import Simulator
from rkc.state import RaceState


def test_live_reconnects_and_records(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "BACKOFF", (0.05,))
    frames = [f for _, f in Simulator(n_teams=4, duration_s=1200).run()]
    connections = []

    async def handler(ws):
        connections.append(1)
        await ws.send("\n")
        for f in frames[:60] if len(connections) == 1 else frames[:5]:
            await ws.send(f)
        await ws.close()  # coupure : le collecteur doit se reconnecter et recevoir un nouveau snapshot

    async def main():
        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            state = RaceState()
            rec = Recorder(tmp_path)
            col = C.Collector(state, rec, "live")
            task = asyncio.create_task(col.run_live(lambda: [f"ws://127.0.0.1:{port}/"]))
            for _ in range(100):
                await asyncio.sleep(0.05)
                if len(connections) >= 2 and col.frames >= 65:
                    break
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            rec.close()
            return state, col, rec

    state, col, rec = asyncio.run(main())
    assert len(connections) >= 2 and col.reconnects >= 1
    assert state.errors == 0 and len(state.teams) == 4
    recorded = list(read_frames(rec.path))
    assert len(recorded) == col.frames
    events = [json.loads(l).get("ev") for l in rec.path.read_text().splitlines()]
    assert "connect" in events and "disconnect" in events


def test_live_falls_back_to_second_url(monkeypatch):
    monkeypatch.setattr(C, "BACKOFF", (0.05,))

    async def handler(ws):
        await ws.send("init|r|\ntitle2||X")
        await asyncio.sleep(0.5)

    async def main():
        async with websockets.serve(handler, "127.0.0.1", 0) as server:
            port = server.sockets[0].getsockname()[1]
            col = C.Collector(RaceState(), None, "live")
            task = asyncio.create_task(col.run_live(lambda: ["ws://127.0.0.1:1/", f"ws://127.0.0.1:{port}/"]))
            for _ in range(60):
                await asyncio.sleep(0.05)
                if col.frames:
                    break
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            return col

    col = asyncio.run(main())
    assert col.frames >= 1 and col.status()["label"] in ("LIVE", "DISCONNECTED")


def test_replay_from_file_roundtrip(tmp_path):
    frames = Simulator(n_teams=5, duration_s=1800, seed=3).run()
    rec = Recorder(tmp_path, tmp_path / "raw_test.jsonl")
    for ts, text in frames:
        rec.frame(text, ts)
    rec.close()
    s1, s2 = RaceState(), RaceState()
    for ts, text in frames:
        s1.apply_frame(text, ts)
    col = C.Collector(s2, None, "replay")
    asyncio.run(col.run_replay(read_frames(tmp_path / "raw_test.jsonl"), speed=0))
    assert col.finished and col.status()["label"] == "ENDED"
    assert [(t.row, t.laps_count, t.pits_count) for t in s1.ordered()] == \
           [(t.row, t.laps_count, t.pits_count) for t in s2.ordered()]


def test_replay_speed_is_respected():
    import time
    frames = [(1000.0, "init|r|\ntitle2||X"), (1010.0, "dyn1|countdown|1000"), (1020.0, "dyn1|countdown|500")]
    col = C.Collector(RaceState(), None, "replay")
    t = time.monotonic()
    asyncio.run(col.run_replay(frames, speed=200))
    assert 0.05 <= time.monotonic() - t < 1.0
    assert col.state.countdown_ms == 500
