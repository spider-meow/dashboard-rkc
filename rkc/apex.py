"""Accès Apex Timing : lecture de config.js, URLs WebSocket, requêtes HTTP (sessions passées)."""
from __future__ import annotations

import re
import urllib.parse
import urllib.request
from dataclasses import dataclass

ORIGIN = "https://www.apex-timing.com"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"

# Valeurs par défaut (circuit rkc) si config.js est injoignable.
DEFAULT_HOST = "live-data.apex-timing.com"
DEFAULT_PORT = 7910
DEFAULT_GMT = 2
DEFAULT_REQUEST_URL = "https://live-data.apex-timing.com/live-timing/commonv2/functions/"


@dataclass
class Endpoints:
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    gmt: int = DEFAULT_GMT
    request_url: str = DEFAULT_REQUEST_URL
    source: str = "defaults"

    @property
    def wss_url(self) -> str:
        return f"wss://{self.host}:{self.port + 3}/"

    @property
    def ws_url(self) -> str:
        return f"ws://{self.host}:{self.port + 2}/"


def config_js_url(circuit: str) -> str:
    return f"{ORIGIN}/live-timing/{circuit}/javascript/config.js"


def parse_config_js(text: str) -> Endpoints:
    def grab(name: str, pattern: str) -> str | None:
        m = re.search(name + r"\s*=\s*" + pattern, text)
        return m.group(1) if m else None

    ep = Endpoints(source="config.js")
    host = grab("configHost", r"['\"]([^'\"]+)['\"]")
    port = grab("configPort", r"['\"]?(\d+)['\"]?")
    gmt = grab("configGMT", r"['\"]?(-?\d+)['\"]?")
    req = grab("configRequestUrl", r"['\"]([^'\"]+)['\"]")
    if host:
        ep.host = host
    if port:
        ep.port = int(port)
    if gmt:
        ep.gmt = int(gmt)
    if req:
        ep.request_url = req
    return ep


def _open(req: urllib.request.Request, timeout: float) -> str:
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read().decode("utf-8", errors="replace")


def fetch_endpoints(circuit: str, timeout: float = 10.0) -> Endpoints:
    """Lit config.js ; en cas d'échec retombe sur les valeurs par défaut (jamais d'exception)."""
    try:
        req = urllib.request.Request(config_js_url(circuit), headers={"User-Agent": UA, "Origin": ORIGIN})
        return parse_config_js(_open(req, timeout))
    except Exception:
        return Endpoints()


def http_request(ep: Endpoints, request: str, timeout: float = 20.0) -> str:
    """POST form `port=<port>&request=<request>` sur request.php. '' ou 'error' = pas de données."""
    url = ep.request_url.rstrip("/") + "/request.php"
    body = urllib.parse.urlencode({"port": ep.port, "request": request}).encode()
    req = urllib.request.Request(
        url,
        data=body,
        headers={"User-Agent": UA, "Origin": ORIGIN, "Referer": ORIGIN + "/",
                 "Content-Type": "application/x-www-form-urlencoded"},
    )
    return _open(req, timeout)


def list_sessions(ep: Endpoints) -> list[tuple[str, str]]:
    """Sessions passées : liste de (id, nom)."""
    text = http_request(ep, "S#").strip()
    if not text or text.lower() == "error":
        return []
    out = []
    for line in text.splitlines():
        if "#" in line:
            sid, name = line.split("#", 1)
            out.append((sid.strip(), name.strip()))
    return out


def fetch_session(ep: Endpoints, session_id: str) -> str:
    return http_request(ep, f"S#{session_id}")
