"""Train and evaluate all six WIREDESK detectors plus the attack-category classifier.

Run with: `python -m ml.train`

All random seeds are fixed to 42, thresholds are calibrated solely on the 15%
validation split (~5% FPR on validation-normal flows), and the official testing
set is evaluated once at the end to populate `ml/artefacts/results.json`.
"""

from __future__ import annotations

import json
import random
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import joblib
import numpy as np
import torch
import torch.nn as nn
from sklearn.ensemble import HistGradientBoostingClassifier, IsolationForest, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score
from torch.utils.data import DataLoader, TensorDataset

from ml.download_data import TEST_PATH, TRAIN_PATH, load_and_normalise_columns
from ml.evaluate import (
    compute_binary_metrics,
    compute_ensemble_metrics,
    compute_per_category_recall,
    pick_threshold_at_fpr,
    validate_results_schema,
)
from ml.features import (
    ARTEFACTS_DIR,
    CATEGORICAL_FEATURES,
    NUMERIC_FEATURES,
    RANDOM_SEED,
    REPO_ROOT,
    SCALED_NUMERIC_ORDER,
    fit_and_save_preprocessor,
    flows_to_matrix,
    leakage_audit,
    load_train_val_splits,
    prepare_lcfs_frame,
)
from ml.models import AutoencoderNet, MLPNet

RESULTS_PATH = ARTEFACTS_DIR / "results.json"
BASELINE_PATH = ARTEFACTS_DIR / "normal_baseline.joblib"


def set_all_seeds(seed: int = RANDOM_SEED) -> None:
    """Fix Python, NumPy, and PyTorch CPU seeds for deterministic runs."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.use_deterministic_algorithms(True)


def measure_infer_ms_per_1k(predict_fn: Callable[[np.ndarray], np.ndarray], X_batch: np.ndarray) -> float:
    """Average model scoring latency over 5 passes scaled to 1,000 flows."""
    batch = X_batch[:1000]
    _ = predict_fn(batch)  # Warm up JIT/BLAS caches once so timing is realistic.
    elapsed: list[float] = []
    for _ in range(5):
        t0 = time.perf_counter()
        _ = predict_fn(batch)
        elapsed.append((time.perf_counter() - t0) * 1000.0)
    mean_ms = float(np.mean(elapsed))
    return round(mean_ms * (1000.0 / len(batch)), 4)


def train_mlp(X_train: np.ndarray, y_train: np.ndarray, seed: int = RANDOM_SEED) -> tuple[MLPNet, float]:
    """Train supervised MLP (input -> 64 -> 32 -> 1, ReLU, dropout 0.2, BCE, 15 epochs)."""
    set_all_seeds(seed)
    model = MLPNet(X_train.shape[1])
    dataset = TensorDataset(
        torch.from_numpy(X_train.astype(np.float32)),
        torch.from_numpy(y_train.astype(np.float32)),
    )
    gen = torch.Generator().manual_seed(seed)
    loader = DataLoader(dataset, batch_size=512, shuffle=True, generator=gen)
    criterion = nn.BCEWithLogitsLoss()
    optimiser = torch.optim.Adam(model.parameters(), lr=1e-3)

    t0 = time.perf_counter()
    model.train()
    for _epoch in range(15):
        for xb, yb in loader:
            optimiser.zero_grad()
            logits = model(xb)
            loss = criterion(logits, yb)
            loss.backward()
            optimiser.step()
    train_seconds = time.perf_counter() - t0
    model.eval()
    return model, train_seconds


def predict_mlp(model: MLPNet, X: np.ndarray) -> np.ndarray:
    """Return attack probabilities from the trained MLP."""
    model.eval()
    with torch.no_grad():
        logits = model(torch.from_numpy(X.astype(np.float32)))
        return torch.sigmoid(logits).cpu().numpy()


def train_autoencoder(X_train_normal: np.ndarray, seed: int = RANDOM_SEED) -> tuple[AutoencoderNet, float]:
    """Train unsupervised Autoencoder (input -> 32 -> 12 -> 32 -> input, MSE, 30 epochs) on normal rows."""
    set_all_seeds(seed)
    model = AutoencoderNet(X_train_normal.shape[1])
    x_tensor = torch.from_numpy(X_train_normal.astype(np.float32))
    dataset = TensorDataset(x_tensor)
    gen = torch.Generator().manual_seed(seed)
    loader = DataLoader(dataset, batch_size=512, shuffle=True, generator=gen)
    criterion = nn.MSELoss()
    optimiser = torch.optim.Adam(model.parameters(), lr=1e-3)

    t0 = time.perf_counter()
    model.train()
    for _epoch in range(30):
        for (xb,) in loader:
            optimiser.zero_grad()
            recon = model(xb)
            loss = criterion(recon, xb)
            loss.backward()
            optimiser.step()
    train_seconds = time.perf_counter() - t0
    model.eval()
    return model, train_seconds


def predict_autoencoder(model: AutoencoderNet, X: np.ndarray) -> np.ndarray:
    """Return per-flow mean squared reconstruction error."""
    model.eval()
    with torch.no_grad():
        x_t = torch.from_numpy(X.astype(np.float32))
        recon = model(x_t)
        return torch.mean((recon - x_t) ** 2, dim=1).cpu().numpy()


def main() -> int:
    """Run full training, validation calibration, test evaluation, and artefact export."""
    set_all_seeds(RANDOM_SEED)
    ARTEFACTS_DIR.mkdir(parents=True, exist_ok=True)

    print("[1/4] Loading splits and fitting LCFS preprocessor (train split only)...")
    train_df, val_df, y_train, y_val, cat_train, _ = load_train_val_splits(TRAIN_PATH)
    preprocessor = fit_and_save_preprocessor(train_df)
    audit = leakage_audit(preprocessor)
    if not audit["passed"]:
        raise RuntimeError(f"Leakage audit failed: {audit}")

    test_raw = load_and_normalise_columns(TEST_PATH)
    test_lcfs = prepare_lcfs_frame(test_raw)
    y_test = test_raw["label"].astype(int).to_numpy()
    cat_test = test_raw["attack_cat"].fillna("Normal").astype(str).str.strip().to_numpy()

    X_train = flows_to_matrix(train_df, preprocessor)
    X_val = flows_to_matrix(val_df, preprocessor)
    X_test = flows_to_matrix(test_lcfs, preprocessor)

    normal_mask = y_train == 0
    X_train_normal = X_train[normal_mask]

    # Persist training-normal medians in both scaled and raw space for Phase 4 "why flagged".
    normal_scaled_median = np.median(X_train_normal[:, : len(SCALED_NUMERIC_ORDER)], axis=0)
    normal_raw_median = np.median(
        train_df.loc[normal_mask, SCALED_NUMERIC_ORDER].to_numpy(dtype=np.float64),
        axis=0,
    )
    joblib.dump(
        {
            "numeric_order": SCALED_NUMERIC_ORDER,
            "scaled_median": normal_scaled_median.astype(np.float32),
            "raw_median": normal_raw_median.astype(np.float64),
        },
        BASELINE_PATH,
        compress=3,
    )

    print(
        f"    Train={X_train.shape} (normal={len(X_train_normal):,}), "
        f"Val={X_val.shape}, Test={X_test.shape}"
    )

    model_results: list[dict[str, Any]] = []
    test_votes: list[np.ndarray] = []

    def record_model(
        *,
        model_id: str,
        name: str,
        family: str,
        supervised: bool,
        artefact_path: Path,
        train_seconds: float,
        predict_fn: Callable[[np.ndarray], np.ndarray],
    ) -> None:
        val_scores = predict_fn(X_val)
        threshold = pick_threshold_at_fpr(val_scores, y_val, target_fpr=0.05)
        test_scores = predict_fn(X_test)
        eval_bundle = compute_binary_metrics(y_test, test_scores, threshold)
        preds = (test_scores >= threshold).astype(int)
        per_cat = compute_per_category_recall(cat_test, preds)
        infer_ms = measure_infer_ms_per_1k(predict_fn, X_test)
        size_kb = round(artefact_path.stat().st_size / 1024.0, 2)

        test_votes.append(preds)
        entry = {
            "id": model_id,
            "name": name,
            "family": family,
            "supervised": supervised,
            "threshold": round(float(threshold), 6),
            "metrics": eval_bundle["metrics"],
            "confusion": eval_bundle["confusion"],
            "roc": eval_bundle["roc"],
            "pr": eval_bundle["pr"],
            "per_category_recall": per_cat,
            "train_seconds": round(float(train_seconds), 3),
            "infer_ms_per_1k": infer_ms,
            "size_kb": size_kb,
        }
        model_results.append(entry)
        m = eval_bundle["metrics"]
        print(
            f"    -> {model_id:<8} acc={m['accuracy']:.4f} f1={m['f1']:.4f} "
            f"rec={m['recall']:.4f} fpr={m['fpr']:.4f} auc={m['roc_auc']:.4f} "
            f"train={entry['train_seconds']:.2f}s infer={infer_ms:.2f}ms/1k size={size_kb:.1f}KB"
        )

    print("[2/4] Training and calibrating the six binary detectors...")

    # 1. Logistic Regression
    t0 = time.perf_counter()
    lr = LogisticRegression(max_iter=1000, random_state=RANDOM_SEED)
    lr.fit(X_train, y_train)
    lr_sec = time.perf_counter() - t0
    lr_path = ARTEFACTS_DIR / "lr.joblib"
    joblib.dump(lr, lr_path, compress=3)
    record_model(
        model_id="lr",
        name="Logistic Regression",
        family="classical",
        supervised=True,
        artefact_path=lr_path,
        train_seconds=lr_sec,
        predict_fn=lambda x, m=lr: m.predict_proba(x)[:, 1],
    )

    # 2. Random Forest (300 trees, min_samples_leaf=2, n_jobs=-1)
    t0 = time.perf_counter()
    rf = RandomForestClassifier(
        n_estimators=300,
        min_samples_leaf=2,
        n_jobs=-1,
        random_state=RANDOM_SEED,
    )
    rf.fit(X_train, y_train)
    rf_sec = time.perf_counter() - t0
    rf.n_jobs = 1  # Avoid thread-pool dispatch overhead on 50-flow batches and non-deterministic reduction order.
    rf_path = ARTEFACTS_DIR / "rf.joblib"
    joblib.dump(rf, rf_path, compress=3)
    record_model(
        model_id="rf",
        name="Random Forest",
        family="classical",
        supervised=True,
        artefact_path=rf_path,
        train_seconds=rf_sec,
        predict_fn=lambda x, m=rf: m.predict_proba(x)[:, 1],
    )

    # 3. Histogram Gradient Boosting (max_iter=300)
    t0 = time.perf_counter()
    hgb = HistGradientBoostingClassifier(max_iter=300, random_state=RANDOM_SEED)
    hgb.fit(X_train, y_train)
    hgb_sec = time.perf_counter() - t0
    hgb_path = ARTEFACTS_DIR / "hgb.joblib"
    joblib.dump(hgb, hgb_path, compress=3)
    record_model(
        model_id="hgb",
        name="Histogram Gradient Boosting",
        family="classical",
        supervised=True,
        artefact_path=hgb_path,
        train_seconds=hgb_sec,
        predict_fn=lambda x, m=hgb: m.predict_proba(x)[:, 1],
    )

    # 4. MLP (PyTorch CPU)
    mlp, mlp_sec = train_mlp(X_train, y_train, seed=RANDOM_SEED)
    mlp_path = ARTEFACTS_DIR / "mlp.pt"
    torch.save({"input_dim": X_train.shape[1], "state_dict": mlp.state_dict()}, mlp_path)
    record_model(
        model_id="mlp",
        name="MLP Neural Network",
        family="deep",
        supervised=True,
        artefact_path=mlp_path,
        train_seconds=mlp_sec,
        predict_fn=lambda x, m=mlp: predict_mlp(m, x),
    )

    # 5. Isolation Forest (200 trees, trained on normal rows only)
    t0 = time.perf_counter()
    iforest = IsolationForest(
        n_estimators=200,
        random_state=RANDOM_SEED,
        n_jobs=-1,
    )
    iforest.fit(X_train_normal)
    if_sec = time.perf_counter() - t0
    iforest.n_jobs = 1
    if_path = ARTEFACTS_DIR / "iforest.joblib"
    joblib.dump(iforest, if_path, compress=3)
    record_model(
        model_id="iforest",
        name="Isolation Forest",
        family="classical",
        supervised=False,
        artefact_path=if_path,
        train_seconds=if_sec,
        predict_fn=lambda x, m=iforest: -m.score_samples(x),
    )

    # 6. Autoencoder (PyTorch CPU, trained on normal rows only)
    ae, ae_sec = train_autoencoder(X_train_normal, seed=RANDOM_SEED)
    ae_path = ARTEFACTS_DIR / "ae.pt"
    torch.save({"input_dim": X_train.shape[1], "state_dict": ae.state_dict()}, ae_path)
    record_model(
        model_id="ae",
        name="Autoencoder",
        family="deep",
        supervised=False,
        artefact_path=ae_path,
        train_seconds=ae_sec,
        predict_fn=lambda x, m=ae: predict_autoencoder(m, x),
    )

    print("[3/4] Training multi-class Random Forest for attack category naming...")
    t0 = time.perf_counter()
    rf_category = RandomForestClassifier(
        n_estimators=100,
        min_samples_leaf=2,
        n_jobs=-1,
        random_state=RANDOM_SEED,
    )
    rf_category.fit(X_train, cat_train.to_numpy())
    rf_cat_sec = time.perf_counter() - t0
    rf_category.n_jobs = 1
    rf_cat_path = ARTEFACTS_DIR / "rf_category.joblib"
    joblib.dump(rf_category, rf_cat_path, compress=3)
    cat_preds = rf_category.predict(X_test)
    cat_acc = round(float(accuracy_score(cat_test, cat_preds)), 6)
    print(
        f"    -> rf_category acc={cat_acc:.4f} across {len(rf_category.classes_)} classes "
        f"in {rf_cat_sec:.2f}s ({rf_cat_path.stat().st_size / 1024.0:.1f}KB)"
    )

    print("[4/4] Computing ensemble table and validating results.json...")
    votes_matrix = np.column_stack(test_votes)
    ensemble_rows = compute_ensemble_metrics(y_test, votes_matrix)

    results: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset": {
            "name": "UNSW-NB15",
            "train_rows": int(len(train_df) + len(val_df)),
            "test_rows": int(len(test_raw)),
            "features_numeric": NUMERIC_FEATURES,
            "features_categorical": CATEGORICAL_FEATURES,
        },
        "models": model_results,
        "ensemble": ensemble_rows,
        "category_model": {
            "accuracy": cat_acc,
            "classes": [str(c) for c in rf_category.classes_],
        },
    }

    validate_results_schema(results)
    RESULTS_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print("\n=== VERIFY 3: Model Comparison Table (Official Testing Set @ ~5% Val FPR) ===")
    header = (
        f"{'Model':<28} {'Acc':>7} {'Prec':>7} {'Rec':>7} {'F1':>7} "
        f"{'FPR':>7} {'AUC':>7} {'Train(s)':>9} {'ms/1k':>8}"
    )
    print(header)
    print("-" * len(header))
    for m in model_results:
        met = m["metrics"]
        print(
            f"{m['name']:<28} {met['accuracy']:>7.4f} {met['precision']:>7.4f} "
            f"{met['recall']:>7.4f} {met['f1']:>7.4f} {met['fpr']:>7.4f} "
            f"{met['roc_auc']:>7.4f} {m['train_seconds']:>9.2f} {m['infer_ms_per_1k']:>8.2f}"
        )

    print("\n=== k-of-6 Ensemble Summary ===")
    for e in ensemble_rows:
        print(
            f"  k={e['k']}: precision={e['precision']:.4f} recall={e['recall']:.4f} "
            f"f1={e['f1']:.4f} fpr={e['fpr']:.4f}"
        )
    print(f"\nSaved & schema-validated: {RESULTS_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
