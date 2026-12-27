"""Live-compatible feature set (LCFS) and preprocessing pipeline for WIREDESK.

Why this exists: The UNSW-NB15 CSV contains 45 columns, many of which cannot be
reconstructed faithfully from raw packets (Argus states, lab sequence numbers,
application-layer counters) or represent ground-truth labels. Training, Archive
replay, and Live wire capture all pass through `flows_to_matrix()` so the exact
same 24 numeric + 2 categorical features enter every model without train/serve skew.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Iterable

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from ml.download_data import TEST_PATH, TRAIN_PATH, load_and_normalise_columns

REPO_ROOT = Path(__file__).resolve().parents[1]
ARTEFACTS_DIR = REPO_ROOT / "ml" / "artefacts"
PREPROCESSOR_PATH = ARTEFACTS_DIR / "preprocessor.joblib"

RANDOM_SEED = 42

NUMERIC_FEATURES: list[str] = [
    "dur",
    "spkts",
    "dpkts",
    "sbytes",
    "dbytes",
    "rate",
    "sttl",
    "dttl",
    "sload",
    "dload",
    "sinpkt",
    "dinpkt",
    "swin",
    "dwin",
    "tcprtt",
    "synack",
    "ackdat",
    "smean",
    "dmean",
    "ct_srv_src",
    "ct_dst_ltm",
    "ct_src_dport_ltm",
    "ct_dst_sport_ltm",
    "ct_dst_src_ltm",
]

HEAVY_TAILED_NUMERIC: list[str] = [
    "dur",
    "spkts",
    "dpkts",
    "sbytes",
    "dbytes",
    "rate",
    "sload",
    "dload",
    "sinpkt",
    "dinpkt",
    "smean",
    "dmean",
    "tcprtt",
    "synack",
    "ackdat",
    "ct_srv_src",
    "ct_dst_ltm",
    "ct_src_dport_ltm",
    "ct_dst_sport_ltm",
    "ct_dst_src_ltm",
]

PLAIN_NUMERIC: list[str] = ["sttl", "dttl", "swin", "dwin"]

# Exact order in which scaled numeric columns appear at the front of flows_to_matrix().
SCALED_NUMERIC_ORDER: list[str] = HEAVY_TAILED_NUMERIC + PLAIN_NUMERIC

CATEGORICAL_FEATURES: list[str] = ["proto", "service"]

LCFS_COLUMNS: list[str] = NUMERIC_FEATURES + CATEGORICAL_FEATURES

PROTO_VOCAB: frozenset[str] = frozenset({"tcp", "udp", "icmp"})

SERVICE_BY_PORT: dict[int, str] = {
    80: "http",
    443: "ssl",
    53: "dns",
    22: "ssh",
    21: "ftp",
    20: "ftp-data",
    25: "smtp",
    110: "pop3",
    161: "snmp",
    67: "dhcp",
    68: "dhcp",
    6667: "irc",
    1812: "radius",
}

SERVICE_VOCAB: frozenset[str] = frozenset(SERVICE_BY_PORT.values())

EXCLUDED_AUDIT_COLUMNS: tuple[str, ...] = (
    "id",
    "attack_cat",
    "label",
    "state",
    "stcpb",
    "dtcpb",
    "sloss",
    "dloss",
    "sjit",
    "djit",
    "trans_depth",
    "response_body_len",
    "is_ftp_login",
    "ct_ftp_cmd",
    "ct_flw_http_mthd",
    "is_sm_ips_ports",
    "ct_state_ttl",
    "ct_src_ltm",
    "ct_srv_dst",
)


def safe_log1p(values: np.ndarray) -> np.ndarray:
    """Apply log1p safely by clamping negatives to zero before transformation."""
    arr = np.asarray(values, dtype=np.float64)
    return np.log1p(np.clip(arr, 0.0, None))


def collapse_proto(value: object) -> str:
    """Collapse raw protocol strings to tcp, udp, icmp, or other."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "other"
    norm = str(value).strip().lower()
    return norm if norm in PROTO_VOCAB else "other"


def collapse_service(value: object) -> str:
    """Collapse raw service strings to the canonical 12-service vocabulary or '-'."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "-"
    norm = str(value).strip().lower()
    return norm if norm in SERVICE_VOCAB else "-"


def port_to_service(dport: int | None) -> str:
    """Map a destination port number to the LCFS service vocabulary."""
    if dport is None:
        return "-"
    return SERVICE_BY_PORT.get(int(dport), "-")


def prepare_lcfs_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Select and normalise strictly the 26 LCFS columns from any input DataFrame.

    Any extra columns (including target/leakage columns such as label or attack_cat)
    are dropped before preprocessing so they can never enter the feature matrix.
    """
    missing = [col for col in LCFS_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"Input DataFrame missing required LCFS columns: {missing}")

    clean = pd.DataFrame(index=df.index)
    for col in NUMERIC_FEATURES:
        series = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=np.float64, copy=True)
        series = np.nan_to_num(series, nan=0.0, posinf=0.0, neginf=0.0)
        clean[col] = np.clip(series, 0.0, None)

    clean["proto"] = df["proto"].map(collapse_proto).astype(str)
    clean["service"] = df["service"].map(collapse_service).astype(str)
    return clean


def build_preprocessor() -> ColumnTransformer:
    """Build the unfitted LCFS ColumnTransformer (log1p + StandardScaler + OneHotEncoder)."""
    heavy_pipe = Pipeline(
        steps=[
            ("log1p", FunctionTransformer(np.log1p, feature_names_out="one-to-one")),
            ("scaler", StandardScaler()),
        ]
    )
    plain_pipe = Pipeline(steps=[("scaler", StandardScaler())])
    encoder = OneHotEncoder(handle_unknown="ignore", sparse_output=False)

    return ColumnTransformer(
        transformers=[
            ("heavy_num", heavy_pipe, HEAVY_TAILED_NUMERIC),
            ("plain_num", plain_pipe, PLAIN_NUMERIC),
            ("cat", encoder, CATEGORICAL_FEATURES),
        ],
        remainder="drop",
    )


def load_train_val_splits(
    train_csv_path: Path = TRAIN_PATH,
    val_fraction: float = 0.15,
    seed: int = RANDOM_SEED,
) -> tuple[pd.DataFrame, pd.DataFrame, np.ndarray, np.ndarray, pd.Series, pd.Series]:
    """Load training CSV and perform an 85/15 stratified train/validation split."""
    df = load_and_normalise_columns(train_csv_path)
    y = df["label"].astype(int).to_numpy()
    cats = df["attack_cat"].fillna("Normal").astype(str).str.strip()
    lcfs_df = prepare_lcfs_frame(df)

    idx = np.arange(len(df))
    train_idx, val_idx = train_test_split(
        idx,
        test_size=val_fraction,
        stratify=y,
        random_state=seed,
    )
    return (
        lcfs_df.iloc[train_idx].reset_index(drop=True),
        lcfs_df.iloc[val_idx].reset_index(drop=True),
        y[train_idx],
        y[val_idx],
        cats.iloc[train_idx].reset_index(drop=True),
        cats.iloc[val_idx].reset_index(drop=True),
    )


def fit_and_save_preprocessor(
    train_df: pd.DataFrame,
    output_path: Path = PREPROCESSOR_PATH,
) -> ColumnTransformer:
    """Fit the LCFS preprocessor strictly on the training split and persist it."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    preprocessor = build_preprocessor()
    preprocessor.fit(prepare_lcfs_frame(train_df))
    joblib.dump(preprocessor, output_path)
    load_preprocessor.cache_clear()
    return preprocessor


@lru_cache(maxsize=2)
def load_preprocessor(path: Path = PREPROCESSOR_PATH) -> ColumnTransformer:
    """Load and cache the fitted preprocessor from disk."""
    if not path.exists():
        raise FileNotFoundError(
            f"Fitted preprocessor not found at {path}. Run `python -m ml.features` first."
        )
    return joblib.load(path)


def flows_to_matrix(
    df: pd.DataFrame,
    preprocessor: ColumnTransformer | None = None,
) -> np.ndarray:
    """Convert raw flow records with LCFS columns into a finite float32 feature matrix.

    Training, Archive replay, and Live capture must all call this single function.
    """
    proc = preprocessor if preprocessor is not None else load_preprocessor()
    clean_df = prepare_lcfs_frame(df)
    matrix = proc.transform(clean_df)
    arr = np.asarray(matrix, dtype=np.float32)
    if not np.all(np.isfinite(arr)):
        raise ValueError("Non-finite values produced by flows_to_matrix()")
    return arr


def leakage_audit(
    preprocessor: ColumnTransformer,
    extra_forbidden: Iterable[str] = (),
) -> dict[str, object]:
    """Verify no identifier, target, or excluded raw column appears in model inputs."""
    forbidden = set(EXCLUDED_AUDIT_COLUMNS) | set(extra_forbidden)
    raw_inputs = list(getattr(preprocessor, "feature_names_in_", []))
    output_features = list(preprocessor.get_feature_names_out())

    in_leaks = sorted(col for col in raw_inputs if col in forbidden)
    out_leaks = sorted(
        feat
        for feat in output_features
        if any(feat.endswith(f"__{bad}") or bad == feat for bad in forbidden)
    )
    return {
        "passed": len(in_leaks) == 0 and len(out_leaks) == 0,
        "input_columns_count": len(raw_inputs),
        "output_dimensions": len(output_features),
        "input_leaks": in_leaks,
        "output_leaks": out_leaks,
        "checked_excluded": sorted(forbidden),
        "output_feature_names": output_features,
    }


def main() -> int:
    """Fit the preprocessor on the 85% training split and run VERIFY 2 checks."""
    train_df, val_df, y_train, y_val, _, _ = load_train_val_splits()
    preprocessor = fit_and_save_preprocessor(train_df)

    test_raw = load_and_normalise_columns(TEST_PATH)
    X_train = flows_to_matrix(train_df, preprocessor)
    X_val = flows_to_matrix(val_df, preprocessor)
    X_test = flows_to_matrix(test_raw, preprocessor)

    audit = leakage_audit(preprocessor)

    print("=== VERIFY 2: LCFS Matrix Shapes & Dimensions ===")
    print(f"X_train: {X_train.shape} (normal={(y_train == 0).sum():,}, attack={(y_train == 1).sum():,})")
    print(f"X_val:   {X_val.shape} (normal={(y_val == 0).sum():,}, attack={(y_val == 1).sum():,})")
    print(f"X_test:  {X_test.shape}")
    print(f"Input dimensions: {X_train.shape[1]} (24 numeric + {X_train.shape[1] - 24} one-hot categorical)")
    print(f"Saved preprocessor: {PREPROCESSOR_PATH.relative_to(REPO_ROOT)}")

    print("\n=== VERIFY 2: Leakage Audit ===")
    print(f"Passed: {audit['passed']}")
    print(f"Raw columns accepted by preprocessor ({audit['input_columns_count']}): {list(preprocessor.feature_names_in_)}")
    print(f"Forbidden columns checked ({len(audit['checked_excluded'])}): {audit['checked_excluded']}")
    print(f"Leaks found in inputs: {audit['input_leaks']} | outputs: {audit['output_leaks']}")
    print(f"All {audit['output_dimensions']} model input features:")
    for i, name in enumerate(audit["output_feature_names"]):
        print(f"  [{i:02d}] {name}")

    return 0 if audit["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
