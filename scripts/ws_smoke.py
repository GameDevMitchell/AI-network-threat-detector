"""Smoke test for Phase 4 WebSocket streaming, scanner headline shift, and batch latency.

Runs against a local Uvicorn instance (default http://127.0.0.1:8000, or spawns an
ephemeral local server if --spawn is passed), runs the `scanner` scenario at 16x
for up to 30 seconds, and prints real stream progress plus 50-flow batch latency.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import subprocess
import sys
import time

import httpx
import websockets

from backend.app.scenarios import ScenarioLibrary
from backend.app.scoring import ModelScorer


def measure_50_flow_latency() -> float:
    """Measure average scoring latency across 5 batches of 50 flows."""
    scorer = ModelScorer()
    lib = ScenarioLibrary()
    df = lib.get_playlist("scanner").iloc[:250].copy()
    # Warm up once
    scorer.score_batch(df.iloc[:50], k=3)
    times: list[float] = []
    for i in range(5):
        batch = df.iloc[i * 50 : (i + 1) * 50]
        t0 = time.perf_counter()
        scorer.score_batch(batch, k=3)
        times.append((time.perf_counter() - t0) * 1000.0)
    return round(sum(times) / len(times), 2)


async def run_ws_smoke(base_http: str, base_ws: str, duration_s: float = 30.0) -> int:
    """Connect to /ws, switch to scanner @ 16x, and log flow/incident/headline progression."""
    async with httpx.AsyncClient(base_url=base_http, timeout=10.0) as client:
        r_health = await client.get("/api/health")
        r_health.raise_for_status()
        await client.post("/api/control", json={"action": "pause"})
        await client.post("/api/control", json={"action": "set_scenario", "value": "scanner"})
        await client.post("/api/control", json={"action": "set_speed", "value": 16})
        await client.post("/api/control", json={"action": "set_k", "value": 3})

    flows_seen = 0
    flagged_seen = 0
    incidents_seen: dict[int, dict] = {}
    headlines_seen: list[str] = []

    async with websockets.connect(f"{base_ws}/ws") as ws:
        async with httpx.AsyncClient(base_url=base_http, timeout=10.0) as client:
            await client.post("/api/control", json={"action": "start"})

        t_start = time.monotonic()
        last_print = 0.0
        while time.monotonic() - t_start < duration_s:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=2.0)
            except asyncio.TimeoutError:
                continue
            msg = json.loads(raw)
            mtype = msg.get("type")
            if mtype == "flows":
                batch = msg.get("flows", [])
                flows_seen += len(batch)
                flagged_seen += sum(1 for f in batch if f.get("flagged"))
            elif mtype == "incident":
                inc = msg["incident"]
                incidents_seen[int(inc["id"])] = inc
            elif mtype in ("hello", "tick"):
                hl = msg.get("headline", "")
                if hl and (not headlines_seen or headlines_seen[-1] != hl):
                    headlines_seen.append(hl)
                    elapsed = time.monotonic() - t_start
                    print(
                        f"[{elapsed:5.1f}s] HEADLINE -> {hl!r} | deck={msg.get('deck')!r}"
                    )

            elapsed = time.monotonic() - t_start
            if elapsed - last_print >= 5.0:
                last_print = elapsed
                print(
                    f"[{elapsed:5.1f}s] flows={flows_seen:,} flagged={flagged_seen:,} "
                    f"incidents={len(incidents_seen)}"
                )

    print("\n=== VERIFY 4 WebSocket Smoke Summary ===")
    print(f"Duration: {duration_s:.0f}s | Flows received: {flows_seen:,} | Flagged: {flagged_seen:,}")
    print(f"Incidents opened: {len(incidents_seen)}")
    top_inc = sorted(incidents_seen.values(), key=lambda x: (-int(x["flow_count"]), int(x["id"])))[:5]
    for inc in top_inc:
        print(
            f"  Dispatch No. {inc['id']}: {inc['category']} {inc['src']} -> {inc['dst_primary']} "
            f"({inc['flow_count']} flows, {inc['distinct_dst_ports']} ports, severity={inc['severity']})"
        )
    print(f"Headlines observed: {headlines_seen}")

    saw_quiet = any(
        any(w in h.lower() for w in ("quiet", "calm", "nothing"))
        for h in headlines_seen
    )
    saw_scan = any("scan" in h.lower() for h in headlines_seen)
    if not (flows_seen > 0 and flagged_seen > 0 and len(incidents_seen) > 0 and saw_quiet and saw_scan):
        print("FAIL: Did not observe quiet -> scan headline transition and incident opening.")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=30.0)
    parser.add_argument("--spawn", action="store_true", help="Spawn a temporary local uvicorn server.")
    args = parser.parse_args()

    lat_ms = measure_50_flow_latency()
    print(f"Measured 50-flow batch scoring latency: {lat_ms:.2f} ms (target < 100 ms)")
    if lat_ms >= 100.0:
        print("WARNING: 50-flow scoring latency exceeded 100 ms!")

    proc = None
    port = 8000
    if args.spawn:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(60):
            try:
                if httpx.get(f"http://127.0.0.1:{port}/api/health", timeout=1.0).status_code == 200:
                    break
            except Exception:
                time.sleep(0.2)

    try:
        return asyncio.run(
            run_ws_smoke(f"http://127.0.0.1:{port}", f"ws://127.0.0.1:{port}", duration_s=args.duration)
        )
    finally:
        if proc is not None:
            proc.terminate()
            proc.wait(timeout=10)


if __name__ == "__main__":
    raise SystemExit(main())
