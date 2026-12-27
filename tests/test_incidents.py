"""Unit tests for Phase 4 incident grouping, scoring latency, and API controls."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.scenarios import ScenarioLibrary
from backend.app.scoring import MODEL_ORDER, ModelScorer
from backend.app.state import WireState


def _make_flagged_flow(src: str, t: float, dport: int = 80, cat: str = "Reconnaissance") -> dict:
    return {
        "t": t,
        "src": src,
        "dst": "10.20.0.204",
        "sport": 50000,
        "dport": dport,
        "proto": "tcp",
        "service": "-",
        "features": {"dur": 0.01},
        "scores": {mid: 0.9 for mid in MODEL_ORDER},
        "votes": {mid: 1 for mid in MODEL_ORDER},
        "vote_count": 6,
        "flagged": True,
        "category": cat,
        "why": [{"feature": "ct_dst_sport_ltm", "value": 12.0, "normal_median": 1.0, "z": 3.5}],
    }


def test_incident_grouping_single_source_vs_two_sources() -> None:
    """30 flagged flows from one source within 10s produce 1 incident; two sources produce 2."""
    state_one = WireState(k=3)
    t0 = 1_700_000_000.0
    flows_one = [_make_flagged_flow("203.0.113.17", t0 + i * 0.2, dport=100 + i) for i in range(30)]
    state_one.ingest_flows(flows_one, now_t=t0 + 6.0)
    assert len(state_one.incidents) == 1
    assert state_one.incidents[0]["flow_count"] == 30
    assert len(state_one.incidents[0]["_dst_ports"]) == 30

    state_two = WireState(k=3)
    flows_two = (
        [_make_flagged_flow("203.0.113.17", t0 + i * 0.2, dport=200 + i) for i in range(15)]
        + [_make_flagged_flow("203.0.113.88", t0 + i * 0.2, dport=300 + i) for i in range(15)]
    )
    state_two.ingest_flows(flows_two, now_t=t0 + 3.0)
    assert len(state_two.incidents) == 2

    # A gap > 10s from the same source opens a new incident.
    state_one.ingest_flows([_make_flagged_flow("203.0.113.17", t0 + 25.0, dport=999)], now_t=t0 + 25.0)
    assert len(state_one.incidents) == 2


def test_batch_scoring_under_100ms_and_api_contract() -> None:
    """50-flow batch scoring stays well under 100 ms and REST/WS endpoints respond cleanly."""
    scorer = ModelScorer()
    lib = ScenarioLibrary()
    batch = lib.get_playlist("scanner").iloc[160:210].copy()
    # Warm up once (including rf_category path on flagged rows)
    scorer.score_batch(batch, k=3)
    t0 = time.perf_counter()
    verdicts = scorer.score_batch(batch, k=3)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert len(verdicts) == 50
    assert elapsed_ms < 100.0

    with TestClient(app) as client:
        assert client.get("/api/health").json() == {"ok": True}
        assert len(client.get("/api/scenarios").json()) == 4
        assert len(client.get("/api/results").json()["models"]) == 6
        ctrl = client.post("/api/control", json={"action": "set_k", "value": 4})
        assert ctrl.status_code == 200 and ctrl.json()["k"] == 4
        state = client.get("/api/state").json()
        assert state["settings"]["k"] == 4
