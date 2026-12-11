#!/usr/bin/env python3
"""Lance le dashboard.

  python run.py                                  # live Apex Timing
  python run.py --replay data/raw_xxx.jsonl --speed 10
  python run.py --demo --speed 60                # course simulée (aucun réseau)
  python run.py --resume                         # relit le dernier enregistrement puis repasse en live
"""
from __future__ import annotations

import argparse
import os
import sys

import uvicorn

from rkc import apex
from rkc.collector import Collector
from rkc.config import Config
from rkc.recorder import Recorder, latest_recording, read_frames
from rkc.server import Context, create_app, print_urls
from rkc.simulate import Simulator
from rkc.state import RaceState


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="race_config.json")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--data-dir", default="data")
    ap.add_argument("--ws-url", default=os.environ.get("APEX_WS_URL"),
                    help="URL WebSocket à forcer (ou variable APEX_WS_URL)")
    ap.add_argument("--replay", metavar="FICHIER", help="rejoue un enregistrement jsonl")
    ap.add_argument("--speed", type=float, default=1.0, help="vitesse du replay/démo (0 = instantané)")
    ap.add_argument("--demo", action="store_true", help="course d'endurance simulée de 4 h")
    ap.add_argument("--resume", nargs="?", const="latest", metavar="FICHIER",
                    help="reconstruit l'état depuis un enregistrement puis continue en live")
    ap.add_argument("--no-record", action="store_true", help="ne pas enregistrer les frames bruts")
    args = ap.parse_args()

    cfg = Config(args.config)
    lo, hi = cfg["lap_filter_ms"]
    state = RaceState((lo, hi))

    if args.demo:
        if not cfg["team_name"] and not cfg["kart_number"]:
            cfg.data["team_name"] = "Équipe Démo"
        frames = Simulator(reconnect_at=[7200]).run()
        collector = Collector(state, None, kind="demo")
        runner = lambda: collector.run_replay(frames, args.speed)  # noqa: E731
        print(f"[run] démo simulée x{args.speed}")
    elif args.replay:
        collector = Collector(state, None, kind="replay")
        runner = lambda: collector.run_replay(read_frames(args.replay), args.speed)  # noqa: E731
        print(f"[run] replay {args.replay} x{args.speed}")
    else:
        recorder = None
        if args.resume:
            path = latest_recording(args.data_dir) if args.resume == "latest" else args.resume
            if path:
                n = 0
                for ts, text in read_frames(path):
                    state.apply_frame(text, ts)
                    n += 1
                print(f"[run] état reconstruit depuis {path} ({n} frames)")
                recorder = None if args.no_record else Recorder(args.data_dir, path)
        if recorder is None and not args.no_record:
            recorder = Recorder(args.data_dir)
        if recorder:
            print(f"[run] enregistrement brut : {recorder.path}")
        collector = Collector(state, recorder, kind="live")

        def get_urls() -> list[str]:
            if args.ws_url:
                return [args.ws_url]
            ep = apex.fetch_endpoints(cfg["circuit"])  # relu à chaque (re)connexion
            return [ep.wss_url, ep.ws_url]

        runner = lambda: collector.run_live(get_urls)  # noqa: E731

    ctx = Context(state, cfg, collector)
    app = create_app(ctx, runner)
    print_urls(args.port)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    sys.exit(main())
