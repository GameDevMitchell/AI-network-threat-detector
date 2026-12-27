"""Verification tests for Model Review headline consistency and API metadata."""

from __future__ import annotations

import json

from fastapi.testclient import TestClient

from backend.app.main import app
from ml.train import RESULTS_PATH


def test_best_f1_model_headline_matches_results_json() -> None:
    """Best-F1 model reported by /api/results matches the sorted max F1 in results.json."""
    disk_results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    best = max(disk_results["models"], key=lambda m: float(m["metrics"]["f1"]))
    assert best["id"] == "mlp"
    assert best["name"] == "MLP Neural Network"

    with TestClient(app) as client:
        api_results = client.get("/api/results").json()
        api_best = max(api_results["models"], key=lambda m: float(m["metrics"]["f1"]))
        assert api_best["id"] == best["id"]
        assert api_best["name"] == best["name"]
        assert api_best["metrics"]["f1"] == best["metrics"]["f1"]

        state = client.get("/api/state").json()
        dep_names = {d["package"] for d in state["dependencies"]}
        assert {"fastapi", "scikit-learn", "pandas", "numpy"}.issubset(dep_names)
