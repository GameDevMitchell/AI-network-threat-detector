"""Export pre-scored Archive scenarios from the real trained models for lightweight cloud demo replay."""

from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Any

from backend.app.scenarios import SCENARIOS, ScenarioLibrary
from backend.app.scoring import ModelScorer

REPO_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_PATH = REPO_ROOT / "ml" / "artefacts" / "cloud_demo_playlists.json.gz"


def export_cloud_demo(output_path: Path = OUTPUT_PATH) -> Path:
    """Run the real ModelScorer across every deterministic scenario and save gzipped JSON."""
    scorer = ModelScorer()
    library = ScenarioLibrary()

    scenarios_meta: list[dict[str, Any]] = []
    playlists: dict[str, list[dict[str, Any]]] = {}

    for spec in SCENARIOS:
        df = library.get_playlist(spec.id)
        rows: list[dict[str, Any]] = []
        chunk_size = 500
        for start in range(0, len(df), chunk_size):
            batch_df = df.iloc[start : start + chunk_size]
            # Score with k=1 so predicted attack category and top-3 why features are computed
            # for every flow that triggers at least one detector; runtime k (1..6) filters cleanly.
            scored = scorer.score_batch(batch_df, k=1, now_t=0.0)
            for item in scored:
                rows.append(
                    {
                        "src": item["src"],
                        "dst": item["dst"],
                        "sport": item["sport"],
                        "dport": item["dport"],
                        "proto": item["proto"],
                        "service": item["service"],
                        "features": item["features"],
                        "scores": item["scores"],
                        "votes": item["votes"],
                        "vote_count": item["vote_count"],
                        "category": item["category"],
                        "why": item["why"],
                        "truth_label": item["truth_label"],
                        "truth_category": item["truth_category"],
                    }
                )
        playlists[spec.id] = rows
        scenarios_meta.append(
            {
                "id": spec.id,
                "name": spec.name,
                "description": spec.description,
                "flow_count": len(rows),
            }
        )

    payload = {
        "models": scorer.models_meta,
        "thresholds": scorer.thresholds,
        "mean_latency_ms": scorer.mean_latency_ms,
        "scenarios": scenarios_meta,
        "playlists": playlists,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = json.dumps(payload, separators=(",", ":"), allow_nan=False).encode("utf-8")
    with gzip.open(output_path, "wb", compresslevel=9) as fh:
        fh.write(raw_bytes)

    return output_path


def main() -> int:
    out = export_cloud_demo()
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f"Exported {out} ({out.stat().st_size:,} bytes / {size_mb:.2f} MiB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
