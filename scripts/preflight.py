"""Pre-demonstration readiness checklist for WIREDESK."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import platform
import socket
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from run import REQUIRED_ARTEFACTS  # noqa: E402
from scripts.fetch_assets import ASSETS, validate_asset  # noqa: E402

GREEN = "\033[32m"
YELLOW = "\033[33m"
RED = "\033[31m"
BOLD = "\033[1m"
RESET = "\033[0m"


def _badge(level: str, use_color: bool) -> str:
    if not use_color:
        return f"[{level}]"
    colour = {"PASS": GREEN, "WARN": YELLOW, "FAIL": RED}.get(level, "")
    return f"{colour}{BOLD}[{level}]{RESET}"


def _check_python() -> tuple[str, str]:
    ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    if sys.version_info >= (3, 12):
        return "PASS", f"Python {ver} ({sys.executable})"
    return "FAIL", f"Python {ver} is older than required 3.12+"


def _check_artefacts() -> tuple[str, str]:
    artefacts_dir = REPO_ROOT / "ml" / "artefacts"
    missing = [
        name
        for name in REQUIRED_ARTEFACTS
        if not (artefacts_dir / name).is_file() or (artefacts_dir / name).stat().st_size == 0
    ]
    if missing:
        return "FAIL", f"Missing trained artefacts ({', '.join(missing)}) — run `python -m ml.train`"
    try:
        results = json.loads((artefacts_dir / "results.json").read_text(encoding="utf-8"))
        model_count = len(results.get("models", []))
    except Exception as exc:
        return "FAIL", f"Corrupt results.json: {exc}"
    return "PASS", f"All {len(REQUIRED_ARTEFACTS)} ML artefacts present ({model_count} detectors in results.json)"


def _check_assets() -> tuple[tuple[str, str], tuple[str, str]]:
    font_results = []
    d3_result = ("FAIL", "frontend/vendor/d3.min.js missing")
    for asset in ASSETS:
        ok, size, detail = validate_asset(asset)
        if asset.kind == "js":
            if ok:
                d3_result = ("PASS", f"D3 vendored offline ({asset.dest.name}, {size:,} B, {detail})")
            else:
                d3_result = ("FAIL", f"D3 asset invalid ({asset.dest.name}: {detail})")
        else:
            font_results.append((asset.dest.name, ok, size, detail))

    bad_fonts = [f"{name} ({detail})" for name, ok, _sz, detail in font_results if not ok]
    if bad_fonts:
        fonts_status = ("FAIL", f"Invalid/missing fonts: {', '.join(bad_fonts)} — run `python scripts/fetch_assets.py`")
    else:
        total_kb = sum(sz for _n, _ok, sz, _d in font_results) / 1024.0
        fonts_status = ("PASS", f"All {len(font_results)} offline WOFF2 fonts valid ({total_kb:.1f} KB total)")
    return fonts_status, d3_result


def _check_port_free(host: str = "127.0.0.1", port: int = 8000) -> tuple[str, str]:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.settimeout(0.5)
        if sock.connect_ex((host, port)) == 0:
            return "FAIL", f"Port {port} is already in use on {host}"
        return "PASS", f"Port {port} is free on {host}"
    finally:
        sock.close()


def _check_latency() -> tuple[str, str]:
    try:
        from backend.app.scenarios import ScenarioLibrary
        from backend.app.scoring import ModelScorer

        scorer = ModelScorer()
        lib = ScenarioLibrary()
        sample = lib.get_playlist("quiet").iloc[:50].copy()

        # Warmup twice before measuring steady-state 50-flow batch latency.
        for _ in range(2):
            scorer.score_batch(sample, k=3, now_t=time.time())
        timings_ms: list[float] = []
        for _ in range(5):
            t0 = time.perf_counter()
            scorer.score_batch(sample, k=3, now_t=time.time())
            timings_ms.append((time.perf_counter() - t0) * 1000.0)
        timings_ms.sort()
        median_ms = timings_ms[len(timings_ms) // 2]
        if median_ms < 100.0:
            return "PASS", f"50-flow ensemble median latency {median_ms:.1f} ms (< 100 ms budget)"
        return "FAIL", f"50-flow ensemble median latency {median_ms:.1f} ms exceeded 100 ms budget"
    except Exception as exc:
        return "FAIL", f"ModelScorer latency probe failed: {exc}"


def _check_live_readiness(require_live: bool) -> tuple[str, str]:
    sysname = platform.system()
    if sysname == "Windows":
        try:
            is_admin = bool(ctypes.windll.shell32.IsUserAnAdmin())  # type: ignore[attr-defined]
        except Exception:
            is_admin = False
        npcap_ok = any(
            Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "Npcap" / dll
            for dll in ("wpcap.dll",)
            if (Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "Npcap" / dll).exists()
        )
        if is_admin and npcap_ok:
            return "PASS", "Live capture ready (Windows Administrator + Npcap detected)"
        level = "FAIL" if require_live else "WARN"
        return (
            level,
            f"Live capture unavailable (admin={is_admin}, npcap={npcap_ok}); Archive mode unaffected",
        )

    # Linux / macOS raw packet capture probe
    try:
        from scapy.all import conf  # noqa: F401

        sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0003))
        sock.close()
        return "PASS", f"Live capture ready ({sysname} raw packet capture permitted)"
    except AttributeError:
        is_root = hasattr(os, "geteuid") and os.geteuid() == 0
        if is_root:
            return "PASS", f"Live capture ready ({sysname} root BPF access)"
        level = "FAIL" if require_live else "WARN"
        return level, f"Live capture requires elevated BPF privileges on {sysname}; Archive mode ready"
    except PermissionError as exc:
        level = "FAIL" if require_live else "WARN"
        return (
            level,
            f"Live capture requires CAP_NET_RAW or sudo ({exc}); Archive mode ready",
        )
    except Exception as exc:
        level = "FAIL" if require_live else "WARN"
        return level, f"Live capture unavailable ({exc}); Archive mode ready"


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify WIREDESK runtime and presentation prerequisites.")
    parser.add_argument(
        "--require-live",
        action="store_true",
        help="Fail if raw Live wire packet capture privileges are missing.",
    )
    args = parser.parse_args()

    use_color = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
    fonts_status, d3_status = _check_assets()

    checks: list[tuple[str, tuple[str, str]]] = [
        ("Python", _check_python()),
        ("Artefacts", _check_artefacts()),
        ("Fonts", fonts_status),
        ("D3", d3_status),
        ("Port 8000", _check_port_free()),
        ("Scoring latency", _check_latency()),
        ("Live wire (stretch)", _check_live_readiness(args.require_live)),
    ]

    print("WIREDESK Preflight Checklist")
    print("=" * 30)
    failures = 0
    for label, (level, detail) in checks:
        print(f"{_badge(level, use_color)} {label:<20} {detail}")
        if level == "FAIL":
            failures += 1

    print()
    if failures:
        print(f"Preflight finished with {failures} failure(s).")
        return 1
    print("Preflight ready (all required Archive checks passed).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
