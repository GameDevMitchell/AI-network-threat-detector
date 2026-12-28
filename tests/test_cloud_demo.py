"""Verify Cloud Demo replay parity with real ModelScorer and graceful cloud controls."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from backend.app.cloud_demo import CLOUD_LIVE_UNAVAILABLE_MSG, CloudDemoLibrary, CloudDemoScorer
from backend.app.main import app
from backend.app.scenarios import ScenarioLibrary
from backend.app.scoring import ModelScorer


def test_cloud_demo_matches_real_model_outputs() -> None:
    real_scorer = ModelScorer()
    real_lib = ScenarioLibrary()
    demo_scorer = CloudDemoScorer()
    demo_lib = CloudDemoLibrary()

    assert demo_lib.list_scenarios() == real_lib.list_scenarios()

    for scenario in ("scanner", "flood", "everything"):
        real_df = real_lib.get_playlist(scenario).iloc[:40]
        demo_rows = demo_lib.get_playlist(scenario)[:40]

        for k in (1, 3, 6):
            real_out = real_scorer.score_batch(real_df, k=k, now_t=1234.0)
            demo_out = demo_scorer.score_batch(demo_rows, k=k, now_t=1234.0)
            assert len(demo_out) == len(real_out)
            for d_item, r_item in zip(demo_out, real_out):
                assert d_item["votes"] == r_item["votes"]
                assert d_item["vote_count"] == r_item["vote_count"]
                assert d_item["flagged"] == r_item["flagged"]
                assert d_item["category"] == r_item["category"]
                assert d_item["scores"] == r_item["scores"]
                assert d_item["why"] == r_item["why"]
                assert d_item["truth_label"] == r_item["truth_label"]
                assert d_item["truth_category"] == r_item["truth_category"]


def test_cloud_demo_api_and_live_fallback(monkeypatch) -> None:
    monkeypatch.setenv("WIREDESK_CLOUD_DEMO", "1")

    with TestClient(app) as client:
        assert app.state.engine.cloud_demo is True
        assert client.get("/api/health").json() == {"ok": True}

        ifaces = client.get("/api/interfaces").json()
        assert ifaces["cloud_demo"] is True
        assert ifaces["interfaces"] == []

        scenarios = client.get("/api/scenarios").json()
        assert [s["id"] for s in scenarios] == ["quiet", "scanner", "flood", "everything"]

        # Switching scenario and stepping populates real flows and incidents.
        client.post("/api/control", json={"action": "set_scenario", "value": "scanner"})
        client.post("/api/control", json={"action": "set_speed", "value": 16})
        for _ in range(12):
            asyncio.run(app.state.engine.step_once())

        snap = client.get("/api/state").json()
        assert snap["counters"]["flows"] > 0
        assert snap["settings"]["mode"] == "archive"

        # Requesting Live wire stays safely on Archive and reports a clear explanation.
        res = client.post("/api/control", json={"action": "set_mode", "value": "live"})
        assert res.status_code == 200
        status = res.json()
        assert status["mode"] == "archive"
        assert status["errors"] == [CLOUD_LIVE_UNAVAILABLE_MSG]

        # Clearing notice on subsequent Archive action.
        res2 = client.post("/api/control", json={"action": "set_k", "value": 4})
        assert res2.status_code == 200
        assert res2.json()["errors"] == []
        assert res2.json()["k"] == 4
