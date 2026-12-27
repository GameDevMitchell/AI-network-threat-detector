"""Integration tests for Phase 7 Live wire calibration, scoring, severity, and API routes."""

from __future__ import annotations

import time
from typing import Any

from fastapi.testclient import TestClient
import pytest
import numpy as np
from scapy.layers.inet import IP, TCP, UDP

from backend.app.live.calibrate import LocalBaselineCalibrator
from backend.app.live.flows import FlowBuilder
from backend.app.main import app
from backend.app.scoring import MODEL_ORDER, ModelScorer
from backend.app.state import WireState
from scripts.simulate_burst import validate_rfc1918_ipv4 as validate_burst_ip
from scripts.simulate_scan import validate_rfc1918_ipv4 as validate_scan_ip


def _build_normal_flows(
    count: int,
    t0: float = 5000.0,
    fb: FlowBuilder | None = None,
    seed: int = 42,
) -> list[dict[str, Any]]:
    builder = fb if fb is not None else FlowBuilder()
    rng = np.random.RandomState(seed)
    dsts = ["192.168.1.1", "10.10.0.5", "10.10.0.8", "172.16.0.2"]
    out: list[dict[str, Any]] = []
    for i in range(count):
        ts = t0 + i * 0.2
        dst = dsts[i % len(dsts)]
        if i % 5 == 0:
            sport = 41000 + (i % 4000)
            p1 = (
                IP(src="192.168.1.50", dst="192.168.1.1", ttl=64)
                / UDP(sport=sport, dport=53)
                / (b"Q" * int(rng.randint(25, 60)))
            )
            p2 = (
                IP(src="192.168.1.1", dst="192.168.1.50", ttl=60)
                / UDP(sport=53, dport=sport)
                / (b"R" * int(rng.randint(60, 200)))
            )
            builder.ingest_scapy_packet(p1, ts=ts)
            out.extend(builder.ingest_scapy_packet(p2, ts=ts + float(rng.uniform(0.005, 0.025))))
        else:
            sport = 45000 + (i % 4000)
            dport = 443 if i % 3 else 80
            p1 = IP(src="192.168.1.50", dst=dst, ttl=64) / TCP(
                sport=sport, dport=dport, flags="S", window=64240
            )
            p2 = IP(src=dst, dst="192.168.1.50", ttl=60) / TCP(
                sport=dport, dport=sport, flags="SA", window=29200
            )
            p3 = (
                IP(src="192.168.1.50", dst=dst, ttl=64)
                / TCP(sport=sport, dport=dport, flags="PA", window=64240)
                / (b"A" * int(rng.randint(40, 300)))
            )
            p4 = (
                IP(src=dst, dst="192.168.1.50", ttl=60)
                / TCP(sport=dport, dport=sport, flags="FA", window=29200)
                / (b"B" * int(rng.randint(100, 900)))
            )
            p5 = IP(src="192.168.1.50", dst=dst, ttl=64) / TCP(
                sport=sport, dport=dport, flags="FA", window=64240
            )
            for pkt, dt in [(p1, 0.0), (p2, 0.01), (p3, 0.02), (p4, 0.04), (p5, 0.05)]:
                out.extend(builder.ingest_scapy_packet(pkt, ts=ts + dt))
        out.extend(builder.expire_flows(ts + 2.0))
    out.extend(builder.flush_all())
    return out


def _build_scan_flows(
    ports: int = 30,
    t0: float = 7000.0,
    fb: FlowBuilder | None = None,
) -> list[dict[str, Any]]:
    builder = fb if fb is not None else FlowBuilder()
    out: list[dict[str, Any]] = []
    for i in range(ports):
        ts = t0 + i * 0.02
        dport = 1000 + i
        p1 = IP(src="192.168.1.99", dst="192.168.1.10", ttl=64) / TCP(
            sport=55000 + i, dport=dport, flags="S", window=1024
        )
        p2 = IP(src="192.168.1.10", dst="192.168.1.99", ttl=64) / TCP(
            sport=dport, dport=55000 + i, flags="RA", window=0
        )
        builder.ingest_scapy_packet(p1, ts=ts)
        builder.ingest_scapy_packet(p2, ts=ts + 0.001)
    out.extend(builder.flush_all())
    return out


def test_precalibration_headline_and_extension_rule() -> None:
    """Uncalibrated Live mode stays unbriefed, raises zero flags, and waits for min_flows."""
    scorer = ModelScorer()
    cal = LocalBaselineCalibrator(preprocessor=scorer.preprocessor)
    state = WireState(k=3)
    state.mode = "live"
    state.live_phase = "uncalibrated"

    tick = state.tick_payload(now_t=1000.0)
    assert tick["headline"] == "Not yet briefed — learn this network first"

    cal.start_calibration(seconds=5, min_flows=300)
    cal.started_at = time.time() - 10.0  # past target time, but only 50 flows collected
    normal = _build_normal_flows(50)
    assert cal.ingest_calibration_flows(normal) is False
    assert cal.phase == "calibrating"

    pre_verdicts = cal.score_live_batch(normal[:10], scorer, k=3)
    assert all(not v["flagged"] for v in pre_verdicts)

    more_normal = _build_normal_flows(260, t0=5200.0, seed=43)
    assert cal.ingest_calibration_flows(more_normal) is True
    assert cal.phase == "calibrated"
    assert cal.local_if is not None and cal.local_ae is not None


def test_calibrated_baseline_detects_scan_and_quiet_stays_quiet() -> None:
    """Calibrated baseline ignores normal HTTP profile and catches a 30-port scan burst."""
    scorer = ModelScorer()
    cal = LocalBaselineCalibrator(preprocessor=scorer.preprocessor)
    fb = FlowBuilder()
    cal.start_calibration(seconds=5, min_flows=300)
    cal.started_at = time.time() - 10.0

    train_flows = _build_normal_flows(320, t0=5000.0, fb=fb, seed=42)
    assert cal.ingest_calibration_flows(train_flows) is True

    quiet_test = _build_normal_flows(40, t0=6000.0, fb=fb, seed=99)
    quiet_verdicts = cal.score_live_batch(quiet_test, scorer, k=3)
    assert sum(1 for v in quiet_verdicts if v["flagged"]) <= 2

    scan_test = _build_scan_flows(ports=30, t0=7000.0, fb=fb)
    scan_verdicts = cal.score_live_batch(scan_test, scorer, k=3)
    flagged = [v for v in scan_verdicts if v["flagged"]]
    assert len(flagged) >= 20
    assert any(v["category"] == "Possible scan" for v in flagged)

    state = WireState(k=3)
    state.mode = "live"
    state.live_phase = "calibrated"
    incidents = state.ingest_flows(scan_verdicts, now_t=7001.0)
    assert incidents
    assert incidents[-1]["category"] == "Possible scan"
    assert "truth_summary" not in incidents[-1]
    hl_tick = state.tick_payload(now_t=7002.0)
    assert hl_tick["headline"] == "Scan under way from 192.168.1.99"


def test_live_severity_escalation_rules() -> None:
    """Verify Live severity: notice -> warning (>= k lab) -> frontpage (50 flows or >= 20 s)."""
    state = WireState(k=3)
    state.mode = "live"
    state.live_phase = "calibrated"

    def _live_flow(src: str, dport: int, ts: float, adv_agree: int) -> dict[str, Any]:
        votes = {mid: (1 if idx < adv_agree else 0) for idx, mid in enumerate(MODEL_ORDER)}
        votes["local_if"] = 1
        votes["local_ae"] = 1
        scores = {mid: 0.9 if votes[mid] else 0.1 for mid in MODEL_ORDER}
        scores["local_if"] = 0.8
        scores["local_ae"] = 0.8
        return {
            "t": ts,
            "src": src,
            "dst": "192.168.1.10",
            "sport": 50000 + dport,
            "dport": dport,
            "proto": "tcp",
            "service": "http",
            "flagged": True,
            "vote_count": adv_agree,
            "advisory_vote_count": adv_agree,
            "votes": votes,
            "advisory_votes": dict(votes),
            "scores": scores,
            "category": "Unusual traffic",
            "why": [],
            "features": {"spkts": 2, "dpkts": 1, "sbytes": 120, "dbytes": 60, "dur": 0.01},
        }

    # Baselines agree only -> notice
    inc_notice = state.ingest_flows([_live_flow("10.0.0.1", 80, 1000.0, 2)], now_t=1000.0)
    assert inc_notice[0]["severity"] == "notice"

    # +3 lab models agree (<20s span) -> warning
    inc_warn = state.ingest_flows([_live_flow("10.0.0.1", 81, 1005.0, 3)], now_t=1005.0)
    assert inc_warn[0]["severity"] == "warning"

    # Keep advisory agreement active within 10s hops for >= 20s -> frontpage
    state.ingest_flows([_live_flow("10.0.0.1", 82, 1013.0, 3)], now_t=1013.0)
    state.ingest_flows([_live_flow("10.0.0.1", 83, 1020.0, 3)], now_t=1020.0)
    inc_fp = state.ingest_flows([_live_flow("10.0.0.1", 84, 1026.0, 4)], now_t=1026.0)
    assert inc_fp[0]["severity"] == "frontpage"


def test_live_api_routes_and_rfc1918_guardrails() -> None:
    """Test /api/interfaces, /api/live/interface, /api/live/calibrate, and IP guardrails."""
    for validator in (validate_scan_ip, validate_burst_ip):
        assert validator("10.1.2.3") == "10.1.2.3"
        assert validator("172.16.0.10") == "172.16.0.10"
        assert validator("192.168.1.55") == "192.168.1.55"
        for bad in ("example.com", "8.8.8.8", "127.0.0.1", "172.32.0.1", "224.0.0.1"):
            with pytest.raises(SystemExit):
                validator(bad)

    with TestClient(app) as client:
        resp = client.get("/api/interfaces")
        assert resp.status_code == 200
        data = resp.json()
        assert "interfaces" in data and isinstance(data["interfaces"], list)
        names = {item["name"] for item in data["interfaces"]}
        assert "lo" in names

        bad_resp = client.post("/api/live/interface", json={"iface": "nonexistent_eth99"})
        assert bad_resp.status_code == 400

        ok_iface = client.post("/api/live/interface", json={"iface": "lo"})
        assert ok_iface.status_code == 200
        assert ok_iface.json()["live"]["iface"] == "lo"

        # Without CAP_NET_RAW, entering Live mode gracefully reports unavailability instead of silent failure.
        live_resp = client.post("/api/control", json={"action": "set_mode", "value": "live"})
        assert live_resp.status_code == 200
        live_body = live_resp.json()
        assert live_body["mode"] == "live"
        if not live_body["live"]["capturing"]:
            assert live_body["running"] is False
            assert live_body["errors"]
            assert live_body["errors"][0].startswith("Live wire unavailable:")
            assert "Switch to Archive." in live_body["errors"][0]

        # Test full ReplayEngine Live calibration -> scan pipeline via REST + step_once()
        # by injecting a simulated live capture driver cleanly.
        engine = app.state.engine
        original_start = engine.capture.start

        def _fake_capture_start(loop, on_flows, iface=None):
            engine.capture.iface = iface or "lo"
            engine.capture.running = True
            engine.capture.last_error = None
            return True, None

        engine.capture.start = _fake_capture_start
        try:
            cal_resp = client.post("/api/live/calibrate", json={"seconds": 90})
            assert cal_resp.status_code == 200
            cal_body = cal_resp.json()
            assert cal_body["mode"] == "live"
            assert cal_body["live"]["phase"] == "calibrating"
            assert cal_body["live"]["target_seconds"] == 90

            fb = FlowBuilder()
            engine.calibrator.started_at = time.time() - 95.0
            engine._on_live_flows(_build_normal_flows(320, t0=time.time() - 60.0, fb=fb, seed=7))

            import asyncio
            asyncio.run(engine.step_once())
            assert engine.calibrator.phase == "calibrated"

            engine._on_live_flows(_build_scan_flows(ports=30, t0=time.time(), fb=fb))
            asyncio.run(engine.step_once())

            snap = client.get("/api/state").json()
            assert snap["mode"] == "live"
            assert snap["headline"] == "Scan under way from 192.168.1.99"
            assert snap["incidents"]
            assert snap["incidents"][0]["category"] == "Possible scan"
            assert "truth_summary" not in snap["incidents"][0]
        finally:
            engine.capture.start = original_start

        back = client.post("/api/control", json={"action": "set_mode", "value": "archive"})
        assert back.status_code == 200
        assert back.json()["mode"] == "archive"


def test_lcfs_24_feature_parity_vs_training_medians() -> None:
    """Ensure all 24 numeric FlowBuilder features align within 1,000x of UNSW-NB15 medians."""
    from scripts.check_capture import evaluate_parity

    fb = FlowBuilder()
    flows = _build_normal_flows(120, t0=10000.0, fb=fb, seed=42)
    table, mismatches = evaluate_parity(flows)
    assert "dur" in table and "ct_dst_src_ltm" in table
    assert mismatches == [], f"Unexpected unit mismatches: {mismatches}"

