"""Unit tests for Phase 7 live packet-to-flow builder using hand-built Scapy packets."""

from __future__ import annotations

import pytest
from scapy.layers.inet import IP, TCP, UDP

from backend.app.live.flows import FlowBuilder
from ml.features import LCFS_COLUMNS


def test_tcp_three_way_handshake_features() -> None:
    """3-packet TCP handshake produces exact counts, bytes, synack, ackdat, tcprtt, and dur."""
    fb = FlowBuilder()
    t0 = 1000.0

    p1 = IP(src="192.168.0.10", dst="192.168.0.20", ttl=64) / TCP(
        sport=51000, dport=80, flags="S", window=64240
    )
    p2 = IP(src="192.168.0.20", dst="192.168.0.10", ttl=58) / TCP(
        sport=80, dport=51000, flags="SA", window=29200
    )
    p3 = IP(src="192.168.0.10", dst="192.168.0.20", ttl=64) / TCP(
        sport=51000, dport=80, flags="A", window=64240
    )

    assert fb.ingest_scapy_packet(p1, ts=t0) == []
    assert fb.ingest_scapy_packet(p2, ts=t0 + 0.025) == []
    assert fb.ingest_scapy_packet(p3, ts=t0 + 0.040) == []

    flows = fb.flush_all()
    assert len(flows) == 1
    f = flows[0]

    assert f["proto"] == "tcp"
    assert f["service"] == "http"
    assert f["spkts"] == 2
    assert f["dpkts"] == 1
    assert f["sbytes"] == len(bytes(p1)) + len(bytes(p3))
    assert f["dbytes"] == len(bytes(p2))
    assert f["sttl"] == 64 and f["dttl"] == 58
    assert f["swin"] == 64240 and f["dwin"] == 29200
    assert f["synack"] == pytest.approx(0.025, abs=1e-6)
    assert f["ackdat"] == pytest.approx(0.015, abs=1e-6)
    assert f["tcprtt"] == pytest.approx(0.040, abs=1e-6)
    assert f["dur"] == pytest.approx(0.040, abs=1e-6)
    assert f["sinpkt"] == pytest.approx(40.0, abs=1e-4)  # ms
    for col in LCFS_COLUMNS:
        assert col in f


def test_udp_request_response_zero_tcprtt() -> None:
    """UDP request/response sets tcprtt, synack, ackdat, swin, dwin to 0."""
    fb = FlowBuilder()
    t0 = 2000.0
    q = IP(src="10.0.0.5", dst="10.0.0.1", ttl=64) / UDP(sport=42000, dport=53) / b"dnsq"
    r = IP(src="10.0.0.1", dst="10.0.0.5", ttl=64) / UDP(sport=53, dport=42000) / b"dnsresp"

    fb.ingest_scapy_packet(q, ts=t0)
    fb.ingest_scapy_packet(r, ts=t0 + 0.010)
    flows = fb.expire_flows(t0 + 6.0)

    assert len(flows) == 1
    f = flows[0]
    assert f["proto"] == "udp"
    assert f["service"] == "dns"
    assert f["spkts"] == 1 and f["dpkts"] == 1
    assert f["tcprtt"] == 0.0
    assert f["synack"] == 0.0
    assert f["ackdat"] == 0.0
    assert f["swin"] == 0 and f["dwin"] == 0


def test_ten_flows_ct_counters_increase_as_expected() -> None:
    """Ten flows from one source to ten distinct ports increment ct_dst_src_ltm and ct_dst_ltm 1..10."""
    fb = FlowBuilder()
    emitted = []
    for idx in range(10):
        t = 3000.0 + idx * 10.0
        pkt = IP(src="192.168.1.50", dst="192.168.1.100") / TCP(
            sport=40000 + idx, dport=1000 + idx, flags="S"
        )
        fb.ingest_scapy_packet(pkt, ts=t)
        emitted.extend(fb.expire_flows(t + 6.0))

    assert len(emitted) == 10
    assert [f["ct_dst_src_ltm"] for f in emitted] == list(range(1, 11))
    assert [f["ct_dst_ltm"] for f in emitted] == list(range(1, 11))
    assert [f["ct_src_dport_ltm"] for f in emitted] == [1] * 10

    # Ten flows to the same port increment ct_src_dport_ltm as well.
    fb_same = FlowBuilder()
    emitted_same = []
    for idx in range(10):
        t = 4000.0 + idx * 10.0
        pkt = IP(src="192.168.1.50", dst="192.168.1.100") / TCP(
            sport=41000 + idx, dport=8080, flags="S"
        )
        fb_same.ingest_scapy_packet(pkt, ts=t)
        emitted_same.extend(fb_same.expire_flows(t + 6.0))
    assert [f["ct_src_dport_ltm"] for f in emitted_same] == list(range(1, 11))
