#!/usr/bin/env python3
"""Sonde Apex Timing : se connecte au WebSocket, affiche et enregistre les frames bruts.

Exemples :
  python probe.py                        # 120 s sur le circuit par défaut
  python probe.py --circuit rkc --seconds 300
  python probe.py --ws-url wss://live-data.apex-timing.com:7913/
  python probe.py --sessions             # liste les sessions passées (S#)
  python probe.py --download 12345       # télécharge le replay d'une session passée
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time

from rkc import apex
from rkc.recorder import Recorder


def preview(text: str, width: int = 150) -> str:
    flat = text.replace("\n", " ⏎ ")
    return flat if len(flat) <= width else flat[:width] + f"… (+{len(flat) - width})"


async def probe(urls: list[str], seconds: float, rec: Recorder) -> int:
    import websockets

    t_end = time.time() + seconds
    n = 0
    for url in urls:
        print(f"[probe] connexion {url}")
        try:
            async with websockets.connect(url, origin=apex.ORIGIN, open_timeout=15,
                                          ping_interval=None, max_size=None) as ws:
                rec.event("connect", url=url)
                print("[probe] connecté (le serveur envoie un snapshot sous ~3 s)")
                while time.time() < t_end:
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=max(1.0, t_end - time.time()))
                    except asyncio.TimeoutError:
                        break
                    if isinstance(msg, bytes):
                        msg = msg.decode("utf-8", errors="replace")
                    n += 1
                    rec.frame(msg)
                    print(f"[{time.strftime('%H:%M:%S')}] #{n:<4} {len(msg):>6} o  {preview(msg)}")
                return n
        except Exception as exc:  # essaye l'URL suivante
            print(f"[probe] échec {url}: {type(exc).__name__}: {exc}")
    return n


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--circuit", default="rkc")
    ap.add_argument("--seconds", type=float, default=120)
    ap.add_argument("--ws-url", default=os.environ.get("APEX_WS_URL"), help="URL WS (ou variable APEX_WS_URL)")
    ap.add_argument("--out", default="data", help="dossier d'enregistrement")
    ap.add_argument("--sessions", action="store_true", help="liste les sessions passées")
    ap.add_argument("--download", metavar="ID", help="télécharge le replay d'une session passée")
    args = ap.parse_args()

    ep = apex.fetch_endpoints(args.circuit)
    print(f"[probe] endpoints ({ep.source}): host={ep.host} port={ep.port} wss={ep.wss_url} ws={ep.ws_url}")

    if args.sessions:
        sessions = apex.list_sessions(ep)
        if not sessions:
            print("[probe] aucune session (réponse vide ou 'error')")
        for sid, name in sessions:
            print(f"{sid}\t{name}")
        return 0

    if args.download:
        text = apex.fetch_session(ep, args.download)
        os.makedirs(args.out, exist_ok=True)
        path = os.path.join(args.out, f"session_{args.download}.txt")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"[probe] {len(text)} octets -> {path}")
        print(preview(text, 600))
        return 0

    urls = [args.ws_url] if args.ws_url else [ep.wss_url, ep.ws_url]
    rec = Recorder(args.out)
    print(f"[probe] enregistrement dans {rec.path}")
    try:
        n = asyncio.run(probe(urls, args.seconds, rec))
    except KeyboardInterrupt:
        n = -1
    finally:
        rec.close()
    print(f"[probe] terminé, {n} frames. Fichier : {rec.path}")
    return 0 if n != 0 else 1


if __name__ == "__main__":
    sys.exit(main())
