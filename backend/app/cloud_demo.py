"""Lightweight pre-scored Archive dataset loader and scorer for Cloud Run Starter Tier."""

from __future__ import annotations

import gzip
import json
import os
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
ARTEFACTS_DIR = REPO_ROOT / "ml" / "artefacts"
DEFAULT_CLOUD_DEMO_PATH = ARTEFACTS_DIR / "cloud_demo_playlists.json.gz"
DEFAULT_RESULTS_PATH = ARTEFACTS_DIR / "results.json"

CLOUD_LIVE_UNAVAILABLE_MSG = (
    "Live wire captures packets from a local network adapter and is unavailable in the online demo. "
    "Archive replay runs live here; run python run.py locally with Npcap or libpcap for Live wire."
)

CLOUD_BASELINE_MODELS_META: list[dict[str, Any]] = [
    {
        "id": "local_if",
        "name": "Local Isolation Forest",
        "family": "classical",
        "supervised": False,
        "role": "baseline",
    },
    {
        "id": "local_ae",
        "name": "Local Autoencoder",
        "family": "deep",
        "supervised": False,
        "role": "baseline",
    },
]


def is_cloud_demo_mode() -> bool:
    """Return True when WIREDESK should stream pre-scored Archive scenarios without PyTorch/Scapy."""
    explicit = os.environ.get("WIREDESK_CLOUD_DEMO", "").strip().lower()
    if explicit in ("1", "true", "yes"):
        return True
    if explicit in ("0", "false", "no"):
        return False
    return bool(os.environ.get("K_SERVICE"))


def _load_bundle(
    demo_path: Path = DEFAULT_CLOUD_DEMO_PATH,
    results_path: Path = DEFAULT_RESULTS_PATH,
) -> tuple[dict[str, Any], dict[str, Any]]:
    if not demo_path.is_file():
        raise FileNotFoundError(f"Missing cloud demo bundle: {demo_path}")
    if not results_path.is_file():
        raise FileNotFoundError(f"Missing verified evaluation results: {results_path}")

    with gzip.open(demo_path, "rb") as fh:
        demo_data = json.loads(fh.read().decode("utf-8"))
    results_data = json.loads(results_path.read_text(encoding="utf-8"))
    return demo_data, results_data


class CloudDemoLibrary:
    """Serves pre-scored Archive playlists in memory without loading pandas or raw CSVs."""

    def __init__(self, demo_path: Path = DEFAULT_CLOUD_DEMO_PATH) -> None:
        if not demo_path.is_file():
            raise FileNotFoundError(f"Missing cloud demo bundle: {demo_path}")
        with gzip.open(demo_path, "rb") as fh:
            demo_data = json.loads(fh.read().decode("utf-8"))
        self._scenarios: list[dict[str, Any]] = list(demo_data["scenarios"])
        self._playlists: dict[str, list[dict[str, Any]]] = dict(demo_data["playlists"])

    def list_scenarios(self) -> list[dict[str, Any]]:
        """Return scenario metadata matching GET /api/scenarios."""
        return [dict(item) for item in self._scenarios]

    def get_playlist(self, scenario_id: str) -> list[dict[str, Any]]:
        """Return the deterministic pre-scored playlist list for a scenario id."""
        if scenario_id not in self._playlists:
            raise ValueError(f"Unknown scenario id: {scenario_id}")
        return self._playlists[scenario_id]


class CloudDemoScorer:
    """Applies runtime k-of-6 voting over real pre-scored model outputs."""

    def __init__(
        self,
        demo_path: Path = DEFAULT_CLOUD_DEMO_PATH,
        results_path: Path = DEFAULT_RESULTS_PATH,
    ) -> None:
        demo_data, results_data = _load_bundle(demo_path=demo_path, results_path=results_path)
        self.results: dict[str, Any] = results_data
        self.models_meta: list[dict[str, Any]] = list(demo_data["models"])
        self.thresholds: dict[str, float] = {
            str(k): float(v) for k, v in dict(demo_data["thresholds"]).items()
        }
        self.mean_latency_ms: float = float(demo_data["mean_latency_ms"])
        self.preprocessor = None

    def score_batch(
        self,
        rows: list[dict[str, Any]],
        k: int = 3,
        now_t: float | None = None,
    ) -> list[dict[str, Any]]:
        """Project a slice of pre-scored rows at active voting threshold k."""
        ref_t = float(now_t if now_t is not None else time.time())
        k_val = int(k)
        verdicts: list[dict[str, Any]] = []

        for idx, row in enumerate(rows):
            votes = {str(mid): int(v) for mid, v in row["votes"].items()}
            vote_count = int(row["vote_count"])
            flagged = vote_count >= k_val
            verdicts.append(
                {
                    "id": idx,
                    "t": ref_t,
                    "src": row["src"],
                    "dst": row["dst"],
                    "sport": int(row["sport"]),
                    "dport": int(row["dport"]),
                    "proto": row["proto"],
                    "service": row["service"],
                    "features": dict(row["features"]),
                    "scores": dict(row["scores"]),
                    "votes": votes,
                    "vote_count": vote_count,
                    "flagged": flagged,
                    "category": row["category"] if flagged else "Normal",
                    "why": list(row["why"]) if flagged else [],
                    "truth_label": int(row["truth_label"]),
                    "truth_category": row["truth_category"],
                }
            )
        return verdicts
