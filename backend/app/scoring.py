"""Batch vectorised scoring across all six WIREDESK models plus explanations.

Why this exists: Every 250 ms replay tick (or live flow batch) must be scored
through the exact same LCFS preprocessor used during training, producing per-model
scores, thresholded votes, ensemble verdicts, attack categories, and top-3
standardised feature deviations ("why flagged") in well under 100 ms.
"""

from __future__ import annotations

import json
import time
from collections import deque
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
import torch
from threadpoolctl import threadpool_limits

from ml.features import (
    ARTEFACTS_DIR,
    NUMERIC_FEATURES,
    PREPROCESSOR_PATH,
    SCALED_NUMERIC_ORDER,
    flows_to_matrix,
    prepare_lcfs_frame,
)
from ml.models import AutoencoderNet, MLPNet

MODEL_ORDER: list[str] = ["lr", "rf", "hgb", "mlp", "iforest", "ae"]


class ModelScorer:
    """Loads all trained artefacts once and scores flow DataFrames in batches."""

    def __init__(self, artefacts_dir: Path = ARTEFACTS_DIR) -> None:
        self.artefacts_dir = artefacts_dir
        self.results: dict[str, Any] = json.loads(
            (artefacts_dir / "results.json").read_text(encoding="utf-8")
        )
        self.preprocessor = joblib.load(PREPROCESSOR_PATH if artefacts_dir == ARTEFACTS_DIR else artefacts_dir / "preprocessor.joblib")

        baseline = joblib.load(artefacts_dir / "normal_baseline.joblib")
        self.numeric_order: list[str] = list(baseline["numeric_order"])
        self.scaled_median: np.ndarray = np.asarray(baseline["scaled_median"], dtype=np.float32)
        self.raw_median: np.ndarray = np.asarray(baseline["raw_median"], dtype=np.float64)

        self.thresholds: dict[str, float] = {
            m["id"]: float(m["threshold"]) for m in self.results["models"]
        }
        self.models_meta: list[dict[str, Any]] = [
            {
                "id": m["id"],
                "name": m["name"],
                "family": m["family"],
                "supervised": m["supervised"],
                "threshold": float(m["threshold"]),
            }
            for m in self.results["models"]
        ]

        # Load classical models and ensure single-thread batch inference for low latency.
        self.lr = joblib.load(artefacts_dir / "lr.joblib")
        self.rf = joblib.load(artefacts_dir / "rf.joblib")
        self.hgb = joblib.load(artefacts_dir / "hgb.joblib")
        self.iforest = joblib.load(artefacts_dir / "iforest.joblib")
        self.rf_category = joblib.load(artefacts_dir / "rf_category.joblib")
        for tree_model in (self.rf, self.iforest, self.rf_category):
            if hasattr(tree_model, "n_jobs"):
                tree_model.n_jobs = 1

        # Load PyTorch CPU models cleanly from state_dict checkpoints.
        mlp_ckpt = torch.load(artefacts_dir / "mlp.pt", map_location="cpu", weights_only=True)
        self.mlp = MLPNet(int(mlp_ckpt["input_dim"]))
        self.mlp.load_state_dict(mlp_ckpt["state_dict"])
        self.mlp.eval()

        ae_ckpt = torch.load(artefacts_dir / "ae.pt", map_location="cpu", weights_only=True)
        self.ae = AutoencoderNet(int(ae_ckpt["input_dim"]))
        self.ae.load_state_dict(ae_ckpt["state_dict"])
        self.ae.eval()

        self.cat_classes = np.asarray(self.rf_category.classes_, dtype=str)
        self.attack_class_indices = np.where(self.cat_classes != "Normal")[0]

        # Avoid OpenMP/BLAS spinlock contention across PyTorch and sklearn on small batches.
        if torch.get_num_threads() != 1:
            torch.set_num_threads(1)

        self.recent_latency_ms: deque[float] = deque(maxlen=50)
        self.last_batch_ms: float = 0.0

    def score_batch(
        self,
        df: pd.DataFrame,
        k: int = 3,
        now_t: float | None = None,
    ) -> list[dict[str, Any]]:
        """Score a DataFrame of flows in one vectorised pass across all six detectors."""
        if df.empty:
            return []

        t0 = time.perf_counter()
        lcfs_clean = prepare_lcfs_frame(df)
        X = np.asarray(self.preprocessor.transform(lcfs_clean), dtype=np.float32)

        with threadpool_limits(limits=1):
            # Vectorised scores across all 6 detectors.
            scores_lr = self.lr.predict_proba(X)[:, 1]
            scores_rf = self.rf.predict_proba(X)[:, 1]
            scores_hgb = self.hgb.predict_proba(X)[:, 1]
            scores_if = -self.iforest.score_samples(X)

            with torch.no_grad():
                x_t = torch.from_numpy(X)
                scores_mlp = torch.sigmoid(self.mlp(x_t)).cpu().numpy()
                recon = self.ae(x_t)
                scores_ae = torch.mean((recon - x_t) ** 2, dim=1).cpu().numpy()

            all_scores = {
                "lr": scores_lr,
                "rf": scores_rf,
                "hgb": scores_hgb,
                "mlp": scores_mlp,
                "iforest": scores_if,
                "ae": scores_ae,
            }

            votes_by_model = {
                mid: (arr >= self.thresholds[mid]).astype(int)
                for mid, arr in all_scores.items()
            }
            vote_counts = sum(votes_by_model.values())
            flagged_mask = vote_counts >= int(k)

            # Only run multi-class rf_category on flagged rows to keep normal ticks fast.
            categories = np.full(len(df), "Normal", dtype=object)
            if np.any(flagged_mask):
                probs = self.rf_category.predict_proba(X[flagged_mask])
                top_idx = np.argmax(probs, axis=1)
                predicted = self.cat_classes[top_idx]
                normal_override = predicted == "Normal"
                if np.any(normal_override) and len(self.attack_class_indices) > 0:
                    sub_probs = probs[normal_override][:, self.attack_class_indices]
                    best_attack_idx = self.attack_class_indices[np.argmax(sub_probs, axis=1)]
                    predicted[normal_override] = self.cat_classes[best_attack_idx]
                categories[flagged_mask] = predicted

        # Precompute z-deviations and rounded numeric feature arrays in vectorised C steps.
        n_num = len(self.numeric_order)
        z_matrix = X[:, :n_num] - self.scaled_median[None, :]
        raw_num_matrix = lcfs_clean[self.numeric_order].to_numpy(dtype=np.float64)
        rounded_num_rows = np.round(
            lcfs_clean[NUMERIC_FEATURES].to_numpy(dtype=np.float64), 4
        ).tolist()
        proto_list = lcfs_clean["proto"].tolist()
        service_list = lcfs_clean["service"].tolist()

        n_rows = len(df)
        base_t = float(now_t if now_t is not None else time.time())
        t_arr = df["t"].to_numpy() if "t" in df.columns else None
        id_arr = df["id"].to_numpy() if "id" in df.columns else None
        src_arr = df["src"].to_numpy() if "src" in df.columns else None
        dst_arr = df["dst"].to_numpy() if "dst" in df.columns else None
        sport_arr = df["sport"].to_numpy() if "sport" in df.columns else None
        dport_arr = df["dport"].to_numpy() if "dport" in df.columns else None
        truth_label_arr = df["truth_label"].to_numpy() if "truth_label" in df.columns else None
        truth_cat_arr = df["truth_category"].to_numpy() if "truth_category" in df.columns else None

        verdicts: list[dict[str, Any]] = []
        for i in range(n_rows):
            is_flagged = bool(flagged_mask[i])
            why: list[dict[str, Any]] = []
            if is_flagged:
                z_row = z_matrix[i]
                top3 = np.argsort(np.abs(z_row))[::-1][:3]
                for idx in top3:
                    why.append(
                        {
                            "feature": self.numeric_order[int(idx)],
                            "value": round(float(raw_num_matrix[i, int(idx)]), 4),
                            "normal_median": round(float(self.raw_median[int(idx)]), 4),
                            "z": round(float(z_row[int(idx)]), 3),
                        }
                    )

            feats_clean = dict(zip(NUMERIC_FEATURES, rounded_num_rows[i]))
            proto_val = str(proto_list[i])
            svc_val = str(service_list[i])
            feats_clean["proto"] = proto_val
            feats_clean["service"] = svc_val

            item: dict[str, Any] = {
                "id": int(id_arr[i]) if id_arr is not None else i,
                "t": float(t_arr[i]) if t_arr is not None else base_t,
                "src": str(src_arr[i]) if src_arr is not None else "10.20.0.10",
                "dst": str(dst_arr[i]) if dst_arr is not None else "10.20.0.200",
                "sport": int(sport_arr[i]) if sport_arr is not None else 50000,
                "dport": int(dport_arr[i]) if dport_arr is not None else 80,
                "proto": proto_val,
                "service": svc_val,
                "features": feats_clean,
                "scores": {mid: round(float(all_scores[mid][i]), 6) for mid in MODEL_ORDER},
                "votes": {mid: int(votes_by_model[mid][i]) for mid in MODEL_ORDER},
                "vote_count": int(vote_counts[i]),
                "flagged": is_flagged,
                "category": str(categories[i]),
                "why": why,
            }
            if truth_label_arr is not None:
                item["truth_label"] = int(truth_label_arr[i])
            if truth_cat_arr is not None:
                item["truth_category"] = str(truth_cat_arr[i])
            verdicts.append(item)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.last_batch_ms = round(float(elapsed_ms), 2)
        self.recent_latency_ms.append(elapsed_ms)
        return verdicts

    @property
    def mean_latency_ms(self) -> float:
        """Mean scoring batch latency in ms over recent batches."""
        if not self.recent_latency_ms:
            return 0.0
        return round(float(np.mean(self.recent_latency_ms)), 2)
