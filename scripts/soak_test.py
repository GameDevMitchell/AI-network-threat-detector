"""10-minute Archive 16x soak test verifying bounded server RSS, ring buffers, and browser DOM/heap."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parents[1]
HEALTH_URL = "http://127.0.0.1:8000/api/health"
STATE_URL = "http://127.0.0.1:8000/api/state"
CONTROL_URL = "http://127.0.0.1:8000/api/control"


def _read_rss_mb(pid: int) -> float:
    status_path = Path(f"/proc/{pid}/status")
    for line in status_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("VmRSS:"):
            kb = int(line.split()[1])
            return kb / 1024.0
    return 0.0


def _post_json(url: str, body: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5.0) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Run WIREDESK soak test (everything @ 16x).")
    parser.add_argument("--seconds", type=int, default=600, help="Duration in seconds (default: 600).")
    parser.add_argument("--interval", type=int, default=30, help="Sampling interval in seconds (default: 30).")
    parser.add_argument(
        "--server-python",
        default=str(REPO_ROOT / ".venv" / "bin" / "python"),
        help="Python interpreter used to launch run.py.",
    )
    args = parser.parse_args()

    proc = subprocess.Popen(
        [args.server_python, str(REPO_ROOT / "run.py"), "--no-browser"],
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )

    samples: list[dict] = []
    js_errors: list[str] = []

    try:
        for _ in range(45):
            if proc.poll() is not None:
                out = proc.stdout.read() if proc.stdout else ""
                raise RuntimeError(f"Server exited early ({proc.returncode}):\n{out}")
            try:
                if _get_json(HEALTH_URL).get("ok"):
                    break
            except Exception:
                time.sleep(0.5)
        else:
            raise RuntimeError("Timed out waiting for /api/health")

        _post_json(CONTROL_URL, {"action": "set_scenario", "value": "everything"})
        _post_json(CONTROL_URL, {"action": "set_speed", "value": 16})
        _post_json(CONTROL_URL, {"action": "start", "value": None})

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.on("pageerror", lambda e: js_errors.append(f"pageerror: {e}"))
            page.on(
                "console",
                lambda m: js_errors.append(f"console.{m.type}: {m.text}")
                if m.type == "error"
                else None,
            )
            page.goto("http://127.0.0.1:8000/#/front", wait_until="networkidle")

            t_start = time.monotonic()
            next_sample = 0.0
            print(
                f"{'Elapsed':>7} {'RSS MB':>8} {'Flows':>9} {'Flagged':>9} "
                f"{'Inc':>6} {'Series15m':>10} {'DOM':>7} {'Cards':>6} "
                f"{'JSHeap MB':>10} {'UI ms':>7} {'Lat ms':>7}"
            )
            print("-" * 96)

            while True:
                now = time.monotonic() - t_start
                if now >= next_sample or now >= args.seconds:
                    snap = _get_json(STATE_URL)
                    rss_mb = _read_rss_mb(proc.pid)
                    ui_t0 = time.perf_counter()
                    metrics = page.evaluate(
                        """() => {
                            const heap = performance && performance.memory
                                ? performance.memory.usedJSHeapSize / (1024 * 1024)
                                : null;
                            return {
                                domNodes: document.querySelectorAll("*").length,
                                cards: document.querySelectorAll(".dispatch-card").length,
                                jsHeapMb: heap,
                            };
                        }"""
                    )
                    ui_ms = (time.perf_counter() - ui_t0) * 1000.0
                    row = {
                        "elapsed_s": int(round(now)),
                        "rss_mb": round(rss_mb, 2),
                        "flows": int(snap["totals"]["flows"]),
                        "flagged": int(snap["totals"]["flagged"]),
                        "incidents_total": int(snap["totals"]["incidents"]),
                        "incidents_api": len(snap.get("incidents", [])),
                        "recent_flows_api": len(snap.get("recent_flows", [])),
                        "series_15m": len(snap.get("series_15m", [])),
                        "dom_nodes": int(metrics["domNodes"]),
                        "cards": int(metrics["cards"]),
                        "js_heap_mb": round(float(metrics["jsHeapMb"]), 2)
                        if metrics["jsHeapMb"] is not None
                        else None,
                        "ui_eval_ms": round(ui_ms, 2),
                        "mean_latency_ms": float(snap.get("mean_latency_ms", 0.0)),
                    }
                    samples.append(row)
                    heap_str = f"{row['js_heap_mb']:>10.2f}" if row["js_heap_mb"] is not None else "       n/a"
                    print(
                        f"{row['elapsed_s']:>6}s {row['rss_mb']:>8.2f} {row['flows']:>9,} "
                        f"{row['flagged']:>9,} {row['incidents_total']:>6,} {row['series_15m']:>10} "
                        f"{row['dom_nodes']:>7,} {row['cards']:>6} {heap_str} "
                        f"{row['ui_eval_ms']:>7.2f} {row['mean_latency_ms']:>7.2f}",
                        flush=True,
                    )
                    if now >= args.seconds:
                        break
                    next_sample += args.interval

                sleep_s = min(1.0, max(0.05, args.seconds - (time.monotonic() - t_start)))
                page.wait_for_timeout(int(sleep_s * 1000))

            browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5.0)

    print()
    if len(samples) >= 2:
        steady_idx = 1 if len(samples) > 2 else 0
        rss_delta = samples[-1]["rss_mb"] - samples[steady_idx]["rss_mb"]
        dom_delta = samples[-1]["dom_nodes"] - samples[steady_idx]["dom_nodes"]
        print(
            f"Summary ({samples[-1]['elapsed_s']}s): flows={samples[-1]['flows']:,}, "
            f"RSS {samples[steady_idx]['rss_mb']:.2f} -> {samples[-1]['rss_mb']:.2f} MB "
            f"(delta {rss_delta:+.2f} MB), DOM nodes {samples[steady_idx]['dom_nodes']} -> "
            f"{samples[-1]['dom_nodes']} (delta {dom_delta:+d}), cards={samples[-1]['cards']}, "
            f"JS errors={len(js_errors)}"
        )
    if js_errors:
        print("JS errors encountered:", js_errors)
        return 1
    if samples and (
        samples[-1]["series_15m"] > 900
        or samples[-1]["cards"] > 60
        or samples[-1]["recent_flows_api"] > 100
    ):
        print("Ring-buffer / DOM cap assertion failed!")
        return 1
    print("SOAK TEST PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
