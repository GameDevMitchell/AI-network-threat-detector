"""Download and validate the official UNSW-NB15 training and testing splits.

Why this exists: WIREDESK evaluates all models fairly on the official UNSW-NB15
partition (175,341 training flows, 82,332 testing flows). Mirrors sometimes use
different filenames or swap partitions, so every candidate file is validated
against exact row counts and required lowercase column names without modifying
the raw file on disk.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pandas as pd
from huggingface_hub import hf_hub_download, list_repo_files

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
TRAIN_PATH = RAW_DIR / "UNSW_NB15_training-set.csv"
TEST_PATH = RAW_DIR / "UNSW_NB15_testing-set.csv"

EXPECTED_TRAIN_ROWS = 175_341
EXPECTED_TEST_ROWS = 82_332

REQUIRED_COLUMNS = [
    "dur",
    "proto",
    "service",
    "state",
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
    "attack_cat",
    "label",
]

OFFICIAL_URL = "https://research.unsw.edu.au/projects/unsw-nb15-dataset"
HF_MIRRORS = [
    "Mouwiya/UNSW-NB15",
    "Mireu-Lab/UNSW-NB15",
]


def load_and_normalise_columns(csv_path: Path) -> pd.DataFrame:
    """Read a raw CSV without altering the file on disk and lowercase column names."""
    df = pd.read_csv(csv_path, low_memory=False)
    df.columns = [str(col).strip().lower() for col in df.columns]
    return df


def validate_split(csv_path: Path, expected_rows: int) -> tuple[bool, pd.DataFrame | None, str]:
    """Validate row count and required columns for a UNSW-NB15 CSV file."""
    if not csv_path.exists():
        return False, None, "file missing"
    df = load_and_normalise_columns(csv_path)
    missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
    if missing_cols:
        return False, None, f"missing columns: {missing_cols}"
    if len(df) != expected_rows:
        return False, None, f"row count {len(df)} != expected {expected_rows}"
    return True, df, "ok"


def _candidate_score(filename: str) -> int:
    """Prioritise obvious CSV partition files before auxiliary metadata files."""
    lower = filename.lower()
    if not lower.endswith(".csv"):
        return 99
    if "feature" in lower:
        return 90
    if "train" in lower or "test" in lower:
        return 0
    return 10


def download_from_mirrors() -> tuple[bool, list[str]]:
    """Attempt Hugging Face dataset mirrors in order until both official splits verify."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []

    have_train, _, _ = validate_split(TRAIN_PATH, EXPECTED_TRAIN_ROWS)
    have_test, _, _ = validate_split(TEST_PATH, EXPECTED_TEST_ROWS)
    if have_train and have_test:
        notes.append("Existing data/raw/ CSVs already pass validation.")
        return True, notes

    staging_dir = RAW_DIR / "_hf_staging"
    staging_dir.mkdir(parents=True, exist_ok=True)

    try:
        for repo_id in HF_MIRRORS:
            if have_train and have_test:
                break
            try:
                files = sorted(
                    list_repo_files(repo_id, repo_type="dataset"),
                    key=_candidate_score,
                )
            except Exception as exc:
                notes.append(f"{repo_id}: could not list files ({exc})")
                continue

            csv_files = [f for f in files if f.lower().endswith(".csv") and "feature" not in f.lower()]
            notes.append(f"{repo_id}: found CSVs {csv_files}")

            for filename in csv_files:
                if have_train and have_test:
                    break
                try:
                    downloaded = Path(
                        hf_hub_download(
                            repo_id=repo_id,
                            filename=filename,
                            repo_type="dataset",
                            local_dir=str(staging_dir),
                        )
                    )
                except Exception as exc:
                    notes.append(f"{repo_id}/{filename}: download failed ({exc})")
                    continue

                df = load_and_normalise_columns(downloaded)
                missing_cols = [col for col in REQUIRED_COLUMNS if col not in df.columns]
                if missing_cols:
                    notes.append(
                        f"{repo_id}/{filename}: rejected (missing columns {missing_cols[:5]})"
                    )
                    continue

                if not have_train and len(df) == EXPECTED_TRAIN_ROWS:
                    shutil.copyfile(downloaded, TRAIN_PATH)
                    have_train = True
                    notes.append(
                        f"{repo_id}/{filename}: verified as training set ({len(df):,} rows)"
                    )
                elif not have_test and len(df) == EXPECTED_TEST_ROWS:
                    shutil.copyfile(downloaded, TEST_PATH)
                    have_test = True
                    notes.append(
                        f"{repo_id}/{filename}: verified as testing set ({len(df):,} rows)"
                    )
                else:
                    notes.append(
                        f"{repo_id}/{filename}: rejected (row count {len(df):,} matches neither split)"
                    )
    finally:
        shutil.rmtree(staging_dir, ignore_errors=True)

    return (have_train and have_test), notes


def print_manual_instructions(notes: list[str]) -> None:
    """Print clear instructions for manual download when automated mirrors fail."""
    print("\nAutomated download did not yield both validated UNSW-NB15 splits.")
    for line in notes:
        print(f"  - {line}")
    print(
        "\nManual download instructions:\n"
        f"1. Visit the official dataset page: {OFFICIAL_URL}\n"
        "2. Download the official partitioned CSV files:\n"
        "   - UNSW_NB15_training-set.csv (175,341 rows)\n"
        "   - UNSW_NB15_testing-set.csv  (82,332 rows)\n"
        f"3. Place them in:\n"
        f"   - {TRAIN_PATH}\n"
        f"   - {TEST_PATH}\n"
        "4. Re-run: python -m ml.download_data\n"
    )


def print_split_summary(name: str, path: Path, df: pd.DataFrame) -> None:
    """Print VERIFY 1 statistics: row count, label balance, attack_cat counts, missing values."""
    total = len(df)
    label_counts = df["label"].value_counts().sort_index()
    normal_n = int(label_counts.get(0, 0))
    attack_n = int(label_counts.get(1, 0))
    normal_pct = (normal_n / total) * 100.0 if total else 0.0
    attack_pct = (attack_n / total) * 100.0 if total else 0.0
    missing_total = int(df.isna().sum().sum())
    missing_by_col = df.isna().sum()
    cols_with_na = {k: int(v) for k, v in missing_by_col[missing_by_col > 0].items()}

    print(f"\n=== {name} ({path.relative_to(REPO_ROOT)}) ===")
    print(f"Rows: {total:,} | Columns: {len(df.columns)}")
    print(
        f"Label balance: 0 (normal) = {normal_n:,} ({normal_pct:.2f}%), "
        f"1 (attack) = {attack_n:,} ({attack_pct:.2f}%)"
    )
    print(f"Missing values: {missing_total:,}" + (f" ({cols_with_na})" if cols_with_na else ""))
    print("attack_cat counts:")
    cat_series = df["attack_cat"].fillna("<NA>").astype(str).str.strip()
    for cat, cnt in cat_series.value_counts().items():
        print(f"  {cat:<18} {cnt:>8,}")


def main() -> int:
    """Download, validate, and report statistics for both UNSW-NB15 splits."""
    ok, notes = download_from_mirrors()
    for line in notes:
        print(f"[download] {line}")

    train_ok, train_df, train_msg = validate_split(TRAIN_PATH, EXPECTED_TRAIN_ROWS)
    test_ok, test_df, test_msg = validate_split(TEST_PATH, EXPECTED_TEST_ROWS)

    if not (ok and train_ok and test_ok and train_df is not None and test_df is not None):
        print(f"[verify] train={train_msg}, test={test_msg}")
        print_manual_instructions(notes)
        return 1

    print_split_summary("TRAINING SET", TRAIN_PATH, train_df)
    print_split_summary("TESTING SET", TEST_PATH, test_df)
    return 0


if __name__ == "__main__":
    sys.exit(main())
