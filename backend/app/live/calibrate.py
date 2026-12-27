"""Local baseline calibration and live scoring for WIREDESK Live wire mode.

Why this exists: Models trained on 2015 UNSW-NB15 lab traffic face strong
distribution shift on modern networks (QUIC, TLS 1.3, streaming). In Live mode
we learn two baseline models (Isolation Forest + Autoencoder) on the presenter's
own network during a quiet window, calibrate them at the 99th percentile of a
held-out 20% tail, and show the six lab models as advisory votes only.
"""

from __future__ import annotations

import time
from collections import deque
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.ensemble import IsolationForest
from threadpoolctl import threadpool_limits
from torch.utils.data import DataLoader, TensorDataset

from backend.app.scoring import MODEL_ORDER, ModelScorer
from ml.features import (
    RANDOM_SEED,
    SCALED_NUMERIC_ORDER,
    build_preprocessor,
    flows_to_matrix,
    prepare_lcfs_frame,
)
from ml.models import AutoencoderNet

BASELINE_MODELS_META: list[dict[str, Any]] = [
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


class LocalBaselineCalibrator:
    """Collects normal local traffic and fits local IsolationForest + Autoencoder baselines."""

    def __init__(self, preprocessor: Any) -> None:
        self.preprocessor = preprocessor
        self.local_preprocessor: Any = None
        self.local_raw_median: np.ndarray | None = None
        self.local_scaled_median: np.ndarray | None = None

        self.phase: str = "uncalibrated"  # "uncalibrated" | "calibrating" | "calibrated"
        self.target_seconds: int = 90
        self.min_flows: int = 300
        self.started_at: float = 0.0
        self.buffer: list[dict[str, Any]] = []

        self.local_if: IsolationForest | None = None
        self.local_ae: AutoencoderNet | None = None
        self.thresholds: dict[str, float] = {"local_if": 0.0, "local_ae": 0.0}

        # Recent 10s window of emitted live flows for rule-based category labelling.
        self._recent_live: deque[dict[str, Any]] = deque(maxlen=2000)

    def reset(self) -> None:
        """Reset calibration models and collected buffer."""
        self.phase = "uncalibrated"
        self.buffer = []
        self.local_preprocessor = None
        self.local_raw_median = None
        self.local_scaled_median = None
        self.local_if = None
        self.local_ae = None
        self.thresholds = {"local_if": 0.0, "local_ae": 0.0}
        self._recent_live.clear()

    def start_calibration(self, seconds: int = 90, min_flows: int = 300) -> dict[str, Any]:
        """Begin a live baseline learning window."""
        self.reset()
        self.phase = "calibrating"
        self.target_seconds = max(5, int(seconds))
        self.min_flows = max(20, int(min_flows))
        self.started_at = time.time()
        return self.status_dict()

    def status_dict(self) -> dict[str, Any]:
        """Return calibration progress and threshold snapshot for REST/WebSocket."""
        elapsed = int(max(0.0, time.time() - self.started_at)) if self.phase == "calibrating" else 0
        return {
            "phase": self.phase,
            "collected_flows": len(self.buffer),
            "min_flows": self.min_flows,
            "target_seconds": self.target_seconds,
            "elapsed_seconds": elapsed,
            "thresholds": dict(self.thresholds),
            "baseline_models": [
                {**m, "threshold": round(self.thresholds[m["id"]], 6)}
                for m in BASELINE_MODELS_META
            ],
        }

    def ingest_calibration_flows(self, flow_dicts: list[dict[str, Any]]) -> bool:
        """Collect calibration flows; return True if calibration completed on this batch."""
        if self.phase != "calibrating":
            return False
        self.buffer.extend(flow_dicts)
        elapsed = time.time() - self.started_at
        if elapsed >= self.target_seconds and len(self.buffer) >= self.min_flows:
            self.fit_from_buffer()
            return True
        return False

    def fit_from_buffer(self) -> None:
        """Fit local LCFS scaler, IsolationForest(200), and 20-epoch AE on 80%; calibrate on tail 20%."""
        df = pd.DataFrame(self.buffer)
        split = max(1, int(len(df) * 0.8))
        train_df = df.iloc[:split].reset_index(drop=True)
        holdout_df = (df.iloc[split:] if split < len(df) else df).reset_index(drop=True)

        local_prep = build_preprocessor()
        clean_train = prepare_lcfs_frame(train_df)
        local_prep.fit(clean_train)

        # If a plain integer feature (TTL / TCP window) had zero variance during calibration,
        # avoid scale_=1.0 letting tiny differences dominate MSE by orders of magnitude.
        plain_scaler = local_prep.named_transformers_["plain_num"].named_steps["scaler"]
        if hasattr(plain_scaler, "var_") and hasattr(plain_scaler, "scale_"):
            floors = np.array([16.0, 16.0, 1024.0, 1024.0], dtype=np.float64)
            plain_scaler.scale_ = np.where(plain_scaler.var_ < 1e-12, floors, plain_scaler.scale_)

        train_X = flows_to_matrix(train_df, preprocessor=local_prep)
        holdout_X = flows_to_matrix(holdout_df, preprocessor=local_prep)

        n_num = len(SCALED_NUMERIC_ORDER)
        raw_med = np.median(clean_train[SCALED_NUMERIC_ORDER].to_numpy(dtype=np.float64), axis=0)
        scaled_med = np.median(train_X[:, :n_num], axis=0).astype(np.float32)

        torch.manual_seed(RANDOM_SEED)
        np.random.seed(RANDOM_SEED)

        with threadpool_limits(limits=1):
            local_if = IsolationForest(n_estimators=200, random_state=RANDOM_SEED, n_jobs=1)
            local_if.fit(train_X)
            hold_if_scores = -local_if.score_samples(holdout_X)
            thresh_if = float(np.quantile(hold_if_scores, 0.99))

            ae = AutoencoderNet(train_X.shape[1])
            ds = TensorDataset(torch.from_numpy(train_X.astype(np.float32)))
            gen = torch.Generator().manual_seed(RANDOM_SEED)
            loader = DataLoader(ds, batch_size=min(128, max(16, len(train_X))), shuffle=True, generator=gen)
            optim = torch.optim.Adam(ae.parameters(), lr=1e-3)
            loss_fn = nn.MSELoss()

            ae.train()
            for _ in range(20):
                for (xb,) in loader:
                    optim.zero_grad()
                    recon = ae(xb)
                    loss = loss_fn(recon, xb)
                    loss.backward()
                    optim.step()
            ae.eval()
            with torch.no_grad():
                ht = torch.from_numpy(holdout_X.astype(np.float32))
                hold_ae_scores = torch.mean((ae(ht) - ht) ** 2, dim=1).cpu().numpy()
            thresh_ae = float(np.quantile(hold_ae_scores, 0.99))

        self.local_preprocessor = local_prep
        self.local_raw_median = raw_med
        self.local_scaled_median = scaled_med
        self.local_if = local_if
        self.local_ae = ae
        self.thresholds = {"local_if": thresh_if, "local_ae": thresh_ae}
        self.phase = "calibrated"

    def _classify_live_category(self, src: str, dst: str, now_t: float) -> str:
        """Rule-based live attack labelling over the trailing 10-second flow window."""
        cutoff = now_t - 10.0
        src_ports: set[int] = set()
        dst_flows = 0
        for item in reversed(self._recent_live):
            if item["t"] < cutoff:
                break
            if item["src"] == src:
                src_ports.add(int(item["dport"]))
            if item["dst"] == dst:
                dst_flows += 1
        if len(src_ports) >= 20:
            return "Possible scan"
        if dst_flows >= 100:
            return "Possible flood"
        return "Unusual traffic"

    def score_live_batch(
        self,
        flow_dicts: list[dict[str, Any]],
        lab_scorer: ModelScorer,
        k: int = 3,
    ) -> list[dict[str, Any]]:
        """Score emitted live flows with local baselines (authoritative) + 6 lab models (advisory)."""
        if not flow_dicts:
            return []

        df = pd.DataFrame(flow_dicts)
        for f in flow_dicts:
            self._recent_live.append({"t": float(f["t"]), "src": f["src"], "dst": f["dst"], "dport": int(f["dport"])})

        # Compute advisory lab model scores using the UNSW-NB15 preprocessor.
        advisory_verdicts = lab_scorer.score_batch(df, k=k)

        if (
            self.phase != "calibrated"
            or self.local_if is None
            or self.local_ae is None
            or self.local_preprocessor is None
        ):
            for item in advisory_verdicts:
                item["advisory_votes"] = dict(item["votes"])
                item["advisory_vote_count"] = int(item["vote_count"])
                item["scores"]["local_if"] = 0.0
                item["scores"]["local_ae"] = 0.0
                item["votes"]["local_if"] = 0
                item["votes"]["local_ae"] = 0
                item["flagged"] = False
                item["vote_count"] = 0
                item["category"] = "Normal"
                item["why"] = []
            return advisory_verdicts

        local_X = flows_to_matrix(df, preprocessor=self.local_preprocessor)

        with threadpool_limits(limits=1):
            scores_if = -self.local_if.score_samples(local_X)
            with torch.no_grad():
                xt = torch.from_numpy(local_X)
                recon = self.local_ae(xt)
                scores_ae = torch.mean((recon - xt) ** 2, dim=1).cpu().numpy()

        # Recompute top-3 deviations relative to the local baseline distribution.
        n_num = len(SCALED_NUMERIC_ORDER)
        base_scaled_med = (
            self.local_scaled_median
            if self.local_scaled_median is not None
            else np.zeros(n_num, dtype=np.float32)
        )
        base_raw_med = (
            self.local_raw_median
            if self.local_raw_median is not None
            else np.zeros(n_num, dtype=np.float64)
        )
        z_matrix = local_X[:, :n_num] - base_scaled_med[None, :]
        raw_num_matrix = prepare_lcfs_frame(df)[SCALED_NUMERIC_ORDER].to_numpy(dtype=np.float64)

        for i, item in enumerate(advisory_verdicts):
            s_if = float(scores_if[i])
            s_ae = float(scores_ae[i])
            v_if = int(s_if >= self.thresholds["local_if"])
            v_ae = int(s_ae >= self.thresholds["local_ae"])

            item["advisory_votes"] = {mid: item["votes"][mid] for mid in MODEL_ORDER}
            item["advisory_vote_count"] = int(item["vote_count"])

            item["scores"]["local_if"] = round(s_if, 6)
            item["scores"]["local_ae"] = round(s_ae, 6)
            item["votes"]["local_if"] = v_if
            item["votes"]["local_ae"] = v_ae

            is_flagged = bool(v_if == 1 and v_ae == 1)
            item["flagged"] = is_flagged
            # Keep vote_count representing advisory lab agreement for UI escalation & severity.
            item["vote_count"] = int(item["advisory_vote_count"])
            item["baseline_agree"] = v_if + v_ae

            if is_flagged:
                item["category"] = self._classify_live_category(
                    item["src"], item["dst"], float(item["t"])
                )
                z_row = z_matrix[i]
                top3 = np.argsort(np.abs(z_row))[::-1][:3]
                item["why"] = [
                    {
                        "feature": SCALED_NUMERIC_ORDER[int(idx)],
                        "value": round(float(raw_num_matrix[i, int(idx)]), 4),
                        "normal_median": round(float(base_raw_med[int(idx)]), 4),
                        "z": round(float(z_row[int(idx)]), 3),
                    }
                    for idx in top3
                ]
            else:
                item["category"] = "Normal"
                item["why"] = []

        return advisory_verdicts
