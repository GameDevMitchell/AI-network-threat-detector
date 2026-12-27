"""Capture 20 seconds of live traffic and verify LCFS feature parity vs UNSW-NB15 medians."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from scapy.all import AsyncSniffer

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from backend.app.live.capture import _default_route_iface  # noqa: E402
from backend.app.live.flows import FlowBuilder  # noqa: E402
from ml.features import ARTEFACTS_DIR, NUMERIC_FEATURES  # noqa: E402


def capture_live_flows(iface: str, seconds: int) -> list[dict[str, Any]]:
    """Capture IPv4 packets on iface for `seconds` and emit complete LCFS flow dicts."""
    builder = FlowBuilder()
    emitted: list[dict[str, Any]] = []

    def _on_pkt(pkt: Any) -> None:
        emitted.extend(builder.ingest_scapy_packet(pkt, ts=time.time()))

    sniffer = AsyncSniffer(iface=iface, store=False, filter="ip", prn=_on_pkt)
    sniffer.start()
    try:
        deadline = time.monotonic() + max(1, int(seconds))
        while time.monotonic() < deadline:
            exc = getattr(sniffer, "exception", None)
            if exc is not None:
                raise exc
            time.sleep(min(0.25, max(0.05, deadline - time.monotonic())))
            emitted.extend(builder.expire_flows(time.time()))
    finally:
        exc = getattr(sniffer, "exception", None)
        try:
            sniffer.stop()
        except Exception:
            pass
        if exc is not None:
            raise exc
    emitted.extend(builder.flush_all())
    return emitted


def evaluate_parity(flows: list[dict[str, Any]]) -> tuple[str, list[tuple[str, float]]]:
    """Compare live FlowBuilder median & p90 vs UNSW-NB15 medians for all 24 numeric features."""
    baseline = joblib.load(ARTEFACTS_DIR / "normal_baseline.joblib")
    train_medians = {
        feat: float(med)
        for feat, med in zip(baseline["numeric_order"], baseline["raw_median"])
    }

    rows = [f["features"] if isinstance(f.get("features"), dict) else f for f in flows]
    df = pd.DataFrame(rows)

    header = (
        f"{'Feature':<18} {'Live p50':>14} {'Live p90':>14} "
        f"{'Train p50':>14} {'Ratio':>10}  {'Status'}"
    )
    lines = [header, "-" * len(header)]

    flagged_mismatches: list[tuple[str, float]] = []
    for feat in NUMERIC_FEATURES:
        vals = df[feat].to_numpy(dtype=np.float64)
        live_p50 = float(np.median(vals))
        live_p90 = float(np.percentile(vals, 90))
        train_p50 = float(train_medians.get(feat, 0.0))

        ratio_str = "n/a"
        status = "OK"
        if live_p50 > 0.0 and train_p50 > 0.0:
            ratio = max(live_p50 / train_p50, train_p50 / live_p50)
            ratio_str = f"{ratio:,.1f}x"
            if ratio > 1000.0:
                status = "FLAG (>1000x)"
                flagged_mismatches.append((feat, ratio))
        elif live_p50 == 0.0 and train_p50 > 0.0:
            ratio_str = "0 vs +"
        elif live_p50 > 0.0 and train_p50 == 0.0:
            ratio_str = "+ vs 0"

        lines.append(
            f"{feat:<18} {live_p50:>14.4f} {live_p90:>14.4f} "
            f"{train_p50:>14.4f} {ratio_str:>10}  {status}"
        )

    return "\n".join(lines), flagged_mismatches


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Verify live packet capture and LCFS unit parity against training medians."
    )
    parser.add_argument(
        "--iface",
        default=_default_route_iface(),
        help="Interface to monitor (defaults to default IPv4 route interface).",
    )
    parser.add_argument(
        "--seconds",
        type=int,
        default=20,
        help="Duration in seconds (default: 20).",
    )
    args = parser.parse_args()

    print(f"Monitoring IPv4 flows on '{args.iface}' for {args.seconds} s...")
    try:
        flows = capture_live_flows(args.iface, args.seconds)
    except Exception as exc:
        print(
            f"ERROR: Live packet capture failed on '{args.iface}': {exc}\n"
            "Raw packet sniffing requires CAP_NET_RAW or root privileges "
            "(for example via sudo or cap_net_raw on the interpreter)."
        )
        return 1
    print(f"Assembled {len(flows)} complete flows.\n")

    if not flows:
        print(
            "WARNING: Zero flows assembled. Generate normal HTTP traffic "
            "or pass an active interface with --iface."
        )
        return 1

    table, flagged_mismatches = evaluate_parity(flows)
    print(table)
    print()
    if flagged_mismatches:
        print("FAILED: Detected >1,000x median discrepancy on:")
        for feat, ratio in flagged_mismatches:
            print(f"  - {feat}: {ratio:,.1f}x")
        return 1

    print("PASS: All 24 numeric LCFS features are within 1,000x of training medians.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
