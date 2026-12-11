"""Serveur FastAPI : page statique, SSE, API d'état et de configuration."""
from __future__ import annotations

import asyncio
import json
import socket
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from .collector import Collector
from .config import Config
from .dashboard import build_dashboard, laps_payload
from .state import RaceState

STATIC = Path(__file__).resolve().parent.parent / "static"


def local_ips() -> list[str]:
    ips: list[str] = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # aucun paquet n'est envoyé
            ips.append(s.getsockname()[0])
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127."):
                ips.append(ip)
    except Exception:
        pass
    return ips


class Context:
    def __init__(self, state: RaceState, cfg: Config, collector: Collector):
        self.state, self.cfg, self.collector = state, cfg, collector
        self.version = 0
        self.latest = "{}"

    def payload(self) -> dict:
        now = self.collector.clock.now()
        data = build_dashboard(self.state, self.cfg, now)
        data["conn"] = self.collector.status()
        data["server_time"] = time.time()
        return data

    def refresh(self) -> None:
        try:
            self.latest = json.dumps(self.payload(), default=str, ensure_ascii=False)
        except Exception as exc:  # ne jamais tuer le ticker
            self.latest = json.dumps({"error": f"{type(exc).__name__}: {exc}",
                                      "conn": self.collector.status()})
        self.version += 1


def create_app(ctx: Context, runner=None) -> FastAPI:
    """`runner` : coroutine lancée en arrière-plan (collecteur live ou replay)."""
    tasks: list[asyncio.Task] = []

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async def ticker():
            while True:
                ctx.refresh()
                await asyncio.sleep(1.0)

        async def guarded():
            try:
                await runner()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                ctx.collector.last_error = f"collecteur arrêté: {type(exc).__name__}: {exc}"
                print("[collector]", ctx.collector.last_error)

        ctx.refresh()
        tasks.append(asyncio.create_task(ticker()))
        if runner:
            tasks.append(asyncio.create_task(guarded()))
        try:
            yield
        finally:
            for t in tasks:
                t.cancel()
            if ctx.collector.recorder:
                ctx.collector.recorder.close()

    app = FastAPI(title="Dashboard endurance", lifespan=lifespan)

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/api/state")
    async def api_state():
        return JSONResponse(ctx.payload())

    @app.get("/api/stream")
    async def api_stream(request: Request):
        async def gen():
            last = -1
            idle = 0
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                if ctx.version != last:
                    last = ctx.version
                    idle = 0
                    yield f"data: {ctx.latest}\n\n"
                else:
                    idle += 1
                    if idle % 15 == 0:
                        yield ": keepalive\n\n"
                await asyncio.sleep(0.5)

        return StreamingResponse(gen(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/laps/{row}")
    async def api_laps(row: str):
        return laps_payload(ctx.state, row)

    @app.get("/api/config")
    async def get_config():
        return ctx.cfg.data

    @app.post("/api/config")
    async def set_config(request: Request):
        try:
            body = await request.json()
        except Exception:
            raise HTTPException(400, "JSON invalide")
        if not isinstance(body, dict):
            raise HTTPException(400, "objet JSON attendu")
        data = ctx.cfg.update(body)
        lo, hi = data["lap_filter_ms"]
        ctx.state.set_lap_filter(lo, hi)
        ctx.refresh()
        return data

    @app.post("/api/driver")
    async def set_driver(request: Request):
        body = await request.json()
        me = ctx.state.find_team(ctx.cfg["team_name"] or "", ctx.cfg["kart_number"])
        if me is None:
            raise HTTPException(404, "équipe introuvable")
        ctx.state.set_driver_override(me.row, str(body.get("name", "")))
        ctx.refresh()
        return {"ok": True, "driver": me.driver_name}

    return app


def print_urls(port: int) -> None:
    print("\n  Dashboard :")
    print(f"    local  : http://localhost:{port}")
    for ip in local_ips():
        print(f"    réseau : http://{ip}:{port}   <- à ouvrir sur les téléphones")
    print()
