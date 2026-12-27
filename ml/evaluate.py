"""Evaluation helpers and results.json schema validator for WIREDESK."""

from __future__ import annotations

from typing import Any

import numpy as np
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
    roc_curve,
)

ATTACK_CATEGORIES: list[str] = [
    "Generic",
    "Exploits",
    "Fuzzers",
    "DoS",
    "Reconnaissance",
    "Analysis",
    "Backdoor",
    "Shellcode",
    "Worms",
]

EXPECTED_MODEL_IDS: list[str] = ["lr", "rf", "hgb", "mlp", "iforest", "ae"]


def pick_threshold_at_fpr(
    val_scores: np.ndarray,
    val_labels: np.ndarray,
    target_fpr: float = 0.05,
) -> float:
    """Choose the validation threshold yielding ~target_fpr on validation-normal flows.

    Why this exists: Calibrating every detector to the same 5% false-positive rate
    on held-out validation-normal traffic ensures a fair comparison without
    ever touching the testing split.
    """
    normal_scores = np.asarray(val_scores[val_labels == 0], dtype=np.float64)
    if len(normal_scores) == 0:
        raise ValueError("Validation split contains no normal flows.")
    return float(np.quantile(normal_scores, 1.0 - target_fpr))


def _downsample_pair(x: np.ndarray, y: np.ndarray, max_points: int = 200) -> tuple[list[float], list[float]]:
    """Downsample curve coordinate arrays to at most max_points while keeping endpoints."""
    n = len(x)
    if n <= max_points:
        return [round(float(v), 6) for v in x], [round(float(v), 6) for v in y]
    idx = np.unique(np.round(np.linspace(0, n - 1, max_points)).astype(int))
    return [round(float(x[i]), 6) for i in idx], [round(float(y[i]), 6) for i in idx]


def compute_binary_metrics(
    y_true: np.ndarray,
    scores: np.ndarray,
    threshold: float,
) -> dict[str, Any]:
    """Compute scalar metrics, confusion matrix, and downsampled ROC/PR curves."""
    y_true = np.asarray(y_true, dtype=int)
    scores = np.asarray(scores, dtype=np.float64)
    preds = (scores >= threshold).astype(int)

    tn, fp, fn, tp = confusion_matrix(y_true, preds, labels=[0, 1]).ravel()
    fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0

    roc_fpr, roc_tpr, _ = roc_curve(y_true, scores)
    pr_prec, pr_rec, _ = precision_recall_curve(y_true, scores)
    # precision_recall_curve returns recall descending from 1 -> 0; reverse so charts plot left -> right.
    pr_rec = pr_rec[::-1]
    pr_prec = pr_prec[::-1]

    roc_fpr_ds, roc_tpr_ds = _downsample_pair(roc_fpr, roc_tpr, max_points=200)
    pr_rec_ds, pr_prec_ds = _downsample_pair(pr_rec, pr_prec, max_points=200)

    return {
        "metrics": {
            "accuracy": round(float(accuracy_score(y_true, preds)), 6),
            "precision": round(float(precision_score(y_true, preds, zero_division=0)), 6),
            "recall": round(float(recall_score(y_true, preds, zero_division=0)), 6),
            "f1": round(float(f1_score(y_true, preds, zero_division=0)), 6),
            "fpr": round(fpr, 6),
            "roc_auc": round(float(roc_auc_score(y_true, scores)), 6),
            "pr_auc": round(float(average_precision_score(y_true, scores)), 6),
        },
        "confusion": {
            "tn": int(tn),
            "fp": int(fp),
            "fn": int(fn),
            "tp": int(tp),
        },
        "roc": {"fpr": roc_fpr_ds, "tpr": roc_tpr_ds},
        "pr": {"recall": pr_rec_ds, "precision": pr_prec_ds},
    }


def compute_per_category_recall(
    attack_cats: np.ndarray | list[str],
    preds: np.ndarray,
) -> dict[str, float]:
    """Compute detection rate (recall) per UNSW-NB15 attack category."""
    cats = np.asarray(attack_cats, dtype=str)
    out: dict[str, float] = {}
    for cat in ATTACK_CATEGORIES:
        mask = cats == cat
        if np.any(mask):
            out[cat] = round(float(np.mean(preds[mask] == 1)), 6)
        else:
            out[cat] = 0.0
    return out


def compute_ensemble_metrics(
    y_true: np.ndarray,
    votes_matrix: np.ndarray,
) -> list[dict[str, Any]]:
    """Evaluate k-of-6 voting thresholds for k = 1..6."""
    y_true = np.asarray(y_true, dtype=int)
    vote_counts = np.sum(votes_matrix, axis=1)
    rows: list[dict[str, Any]] = []
    for k in range(1, votes_matrix.shape[1] + 1):
        preds = (vote_counts >= k).astype(int)
        tn, fp, _, _ = confusion_matrix(y_true, preds, labels=[0, 1]).ravel()
        fpr = float(fp / (fp + tn)) if (fp + tn) > 0 else 0.0
        rows.append(
            {
                "k": int(k),
                "precision": round(float(precision_score(y_true, preds, zero_division=0)), 6),
                "recall": round(float(recall_score(y_true, preds, zero_division=0)), 6),
                "f1": round(float(f1_score(y_true, preds, zero_division=0)), 6),
                "fpr": round(fpr, 6),
            }
        )
    return rows


def validate_results_schema(results: dict[str, Any]) -> None:
    """Assert results.json matches the exact frontend/backend contract in PLAN.md."""
    required_top = {"generated_at", "dataset", "models", "ensemble", "category_model"}
    missing_top = required_top - set(results.keys())
    if missing_top:
        raise ValueError(f"results.json missing top-level keys: {sorted(missing_top)}")

    ds = results["dataset"]
    for key in ("name", "train_rows", "test_rows", "features_numeric", "features_categorical"):
        if key not in ds:
            raise ValueError(f"dataset missing key: {key}")
    if len(ds["features_numeric"]) != 24:
        raise ValueError(f"Expected 24 numeric features, got {len(ds['features_numeric'])}")
    if len(ds["features_categorical"]) != 2:
        raise ValueError(f"Expected 2 categorical features, got {len(ds['features_categorical'])}")

    models = results["models"]
    if len(models) != 6:
        raise ValueError(f"Expected 6 models, got {len(models)}")
    seen_ids = [m["id"] for m in models]
    if set(seen_ids) != set(EXPECTED_MODEL_IDS):
        raise ValueError(f"Unexpected model ids: {seen_ids}")

    required_model_keys = {
        "id",
        "name",
        "family",
        "supervised",
        "threshold",
        "metrics",
        "confusion",
        "roc",
        "pr",
        "per_category_recall",
        "train_seconds",
        "infer_ms_per_1k",
        "size_kb",
    }
    required_metrics = {"accuracy", "precision", "recall", "f1", "fpr", "roc_auc", "pr_auc"}
    required_confusion = {"tn", "fp", "fn", "tp"}

    for m in models:
        missing_m = required_model_keys - set(m.keys())
        if missing_m:
            raise ValueError(f"Model {m.get('id')} missing keys: {sorted(missing_m)}")
        if set(m["metrics"].keys()) != required_metrics:
            raise ValueError(f"Model {m['id']} metrics keys mismatch: {m['metrics'].keys()}")
        if set(m["confusion"].keys()) != required_confusion:
            raise ValueError(f"Model {m['id']} confusion keys mismatch: {m['confusion'].keys()}")
        if not (1 <= len(m["roc"]["fpr"]) <= 200) or len(m["roc"]["fpr"]) != len(m["roc"]["tpr"]):
            raise ValueError(f"Model {m['id']} ROC curve invalid length")
        if not (1 <= len(m["pr"]["recall"]) <= 200) or len(m["pr"]["recall"]) != len(m["pr"]["precision"]):
            raise ValueError(f"Model {m['id']} PR curve invalid length")
        if set(m["per_category_recall"].keys()) != set(ATTACK_CATEGORIES):
            raise ValueError(f"Model {m['id']} per_category_recall keys mismatch")

    ensemble = results["ensemble"]
    if [e["k"] for e in ensemble] != [1, 2, 3, 4, 5, 6]:
        raise ValueError(f"Ensemble k values invalid: {[e.get('k') for e in ensemble]}")
    for e in ensemble:
        for key in ("k", "precision", "recall", "f1", "fpr"):
            if key not in e:
                raise ValueError(f"Ensemble entry missing {key}")

    cat_model = results["category_model"]
    if "accuracy" not in cat_model or "classes" not in cat_model or len(cat_model["classes"]) < 2:
        raise ValueError("category_model invalid")
