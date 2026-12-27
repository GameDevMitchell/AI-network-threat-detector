"""Schema and sanity checks for trained results.json artefacts."""

from __future__ import annotations

import json

from ml.evaluate import validate_results_schema
from ml.train import RESULTS_PATH


def test_results_json_matches_schema_and_sanity_checks() -> None:
    """Confirm results.json exists, matches the exact schema, and has sane metrics."""
    assert RESULTS_PATH.exists(), "Run `python -m ml.train` before running tests."
    results = json.loads(RESULTS_PATH.read_text(encoding="utf-8"))
    validate_results_schema(results)

    for model in results["models"]:
        if model["supervised"]:
            assert 0.70 <= model["metrics"]["accuracy"] < 0.99, (
                f"Suspicious supervised accuracy for {model['id']}: {model['metrics']['accuracy']}"
            )
