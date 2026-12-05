"""Sonda de rendimiento de los endpoints principales (H6), solo biblioteca estándar.

Uso: docker compose exec backend python scripts/perf_probe.py [repeticiones]
Mide latencia de extremo a extremo dentro de la red de Compose, sin proxy.
"""

from __future__ import annotations

import json
import statistics
import sys
import time
import urllib.parse
import urllib.request

BASE = "http://localhost:8000"
REPEATS = int(sys.argv[1]) if len(sys.argv) > 1 else 7

ENDPOINTS = [
    ("Salud", "/api/health", None),
    ("KPIs del panorama", "/api/dashboard/summary", None),
    ("Excedencias ECA", "/api/dashboard/exceedances", None),
    ("Serie mensual DBO5", "/api/dashboard/timeseries", {"variable": "DBO5"}),
    ("Mapa de estaciones", "/api/dashboard/map", {"variable": "DBO5"}),
    ("Observaciones (100)", "/api/observations", {"limit": 100}),
    ("Catálogo de fuentes", "/api/sources", {"limit": 200}),
    ("EDA descriptivo", "/api/eda/summary", None),
    ("Informe PDF gerencial", "/api/reports/management.pdf", None),
]


def _request(path: str, params: dict | None, token: str | None = None) -> tuple[bytes, float]:
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url)
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=180) as response:  # noqa: S310 — local
        body = response.read()
    return body, (time.perf_counter() - started) * 1000


def main() -> None:
    payload = json.dumps({"username": "admin", "password": "Interop#2026"}).encode()
    request = urllib.request.Request(BASE + "/api/auth/login", data=payload, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        token = json.loads(response.read())["access_token"]

    print(f"{'Endpoint':28s} {'p50 ms':>8s} {'p95 ms':>8s} {'máx ms':>8s} {'bytes':>10s}")
    for label, path, params in ENDPOINTS:
        times: list[float] = []
        size = 0
        for _ in range(REPEATS):
            body, elapsed = _request(path, params, token)
            times.append(elapsed)
            size = len(body)
        times.sort()
        p50 = statistics.median(times)
        p95 = times[min(len(times) - 1, int(len(times) * 0.95))]
        print(f"{label:28s} {p50:8.1f} {p95:8.1f} {max(times):8.1f} {size:10,d}")


if __name__ == "__main__":
    main()
