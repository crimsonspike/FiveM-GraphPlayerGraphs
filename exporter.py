from http.server import BaseHTTPRequestHandler, HTTPServer
import urllib.request
import json
import time
import threading

# ── Server registry ────────────────────────────────────────────────────────────
SERVERS = {
    "Apollo":   "ddvr9j",
    "Zephyr":   "o9kk7r",
    "Hydrate":  "l9yp9v",
    "FDG":      "3y3jjr",
    "Daybreak": "ooylmr",
    "Tidal":    "vqqrekr",
    "Hardline":  "zjvlyrd",
}

# ── Config ─────────────────────────────────────────────────────────────────────
PORT      = 9101
CACHE_TTL = 30   # seconds between refreshes
TIMEOUT   = 10   # per-request timeout

API_URL = "https://frontend.cfx-services.net/api/servers/single/{}"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Accept":     "application/json, text/plain, */*",
    "Referer":    "https://servers.fivem.net/",
    "Origin":     "https://servers.fivem.net",
}

# ── Cache ──────────────────────────────────────────────────────────────────────
_cache:     dict  = {}
_cache_ts:  float = 0.0
_cache_lock        = threading.Lock()


def fetch_server(name: str, join_code: str) -> dict:
    try:
        req = urllib.request.Request(API_URL.format(join_code), headers=HEADERS)
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            raw = json.loads(resp.read())

        # The response may wrap fields under a "Data" key or expose them directly.
        # Handle both shapes defensively.
        data  = raw.get("Data", raw)
        vars_ = data.get("vars", {})

        players = int(
            data.get("clients", 0)
        )
        max_players = int(
            data.get("sv_maxclients")
            or vars_.get("sv_maxclients")
            or vars_.get("sv_maxClients")
            or 0
        )

        print(f"[OK]    {name} ({join_code}): {players}/{max_players}")
        return {"players": players, "max_players": max_players, "up": 1}

    except Exception as exc:
        print(f"[ERROR] {name} ({join_code}): {exc}")
        return {"players": 0, "max_players": 0, "up": 0}


def fetch_all() -> dict:
    """Query all servers in parallel."""
    results: dict = {}
    threads: list = []

    def worker(name, code):
        results[name] = fetch_server(name, code)

    for name, code in SERVERS.items():
        t = threading.Thread(target=worker, args=(name, code), daemon=True)
        threads.append(t)
        t.start()

    for t in threads:
        t.join(timeout=TIMEOUT + 2)

    return results


def get_metrics() -> dict:
    global _cache, _cache_ts
    with _cache_lock:
        if time.monotonic() - _cache_ts >= CACHE_TTL:
            print("\n[REFRESH] Fetching metrics …")
            _cache    = fetch_all()
            _cache_ts = time.monotonic()
        return dict(_cache)


# ── HTTP handler ───────────────────────────────────────────────────────────────
class MetricsHandler(BaseHTTPRequestHandler):

    def do_GET(self):
        if self.path == "/metrics":
            self._metrics()
        elif self.path == "/health":
            self._health()
        else:
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b"Not Found\n")

    def _metrics(self):
        m = get_metrics()
        lines = []

        lines.append("# HELP fivem_up 1 if the server API responded, 0 if unreachable")
        lines.append("# TYPE fivem_up gauge")
        for name, d in m.items():
            lines.append(f'fivem_up{{server="{name}"}} {d["up"]}')

        lines.append("# HELP fivem_players Current number of connected players")
        lines.append("# TYPE fivem_players gauge")
        for name, d in m.items():
            lines.append(f'fivem_players{{server="{name}"}} {d["players"]}')

        lines.append("# HELP fivem_max_players Maximum player slots on the server")
        lines.append("# TYPE fivem_max_players gauge")
        for name, d in m.items():
            lines.append(f'fivem_max_players{{server="{name}"}} {d["max_players"]}')

        body = ("\n".join(lines) + "\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _health(self):
        body = b"OK\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        print(f"[HTTP] {self.address_string()} — {fmt % args}")


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"FiveM Prometheus exporter  ::{PORT}")
    print(f"  /metrics  →  Prometheus scrape endpoint")
    print(f"  /health   →  liveness check")
    print(f"  API       :  {API_URL}")
    print(f"  Cache TTL :  {CACHE_TTL}s")
    print(f"  Servers   :  {len(SERVERS)}\n")
    print(f"  This is Ai Coded slop quality is not garenteed\n")
    HTTPServer(("0.0.0.0", PORT), MetricsHandler).serve_forever()
