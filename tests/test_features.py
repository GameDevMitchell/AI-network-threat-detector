"""Unit tests for the live-compatible feature set (LCFS) and preprocessing."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ml.features import (
    NUMERIC_FEATURES,
    PREPROCESSOR_PATH,
    flows_to_matrix,
    leakage_audit,
    load_preprocessor,
    port_to_service,
    prepare_lcfs_frame,
)


def _sample_five_flows() -> pd.DataFrame:
    """Create 5 realistic flows including unknown categories and extra leakage cols."""
    rows = []
    for i in range(5):
        row = {col: float(i * 10 + 1) for col in NUMERIC_FEATURES}
        row["proto"] = ["TCP", "udp", "icmp", "ospf", None][i]
        row["service"] = ["http", "DNS", "custom-app", "-", None][i]
        # Deliberately include columns that must be ignored by flows_to_matrix.
        row["id"] = 999 + i
        row["label"] = i % 2
        row["attack_cat"] = "Reconnaissance"
        row["state"] = "FIN"
        row["stcpb"] = 123456
        row["dtcpb"] = 654321
        rows.append(row)
    return pd.DataFrame(rows)


def test_flows_to_matrix_five_rows_finite_and_matching_width() -> None:
    """flows_to_matrix on 5 rows returns finite values matching the trained width."""
    assert PREPROCESSOR_PATH.exists(), "Run `python -m ml.features` before running tests."
    preprocessor = load_preprocessor()
    expected_width = len(preprocessor.get_feature_names_out())

    df = _sample_five_flows()
    matrix = flows_to_matrix(df, preprocessor=preprocessor)

    assert matrix.shape == (5, expected_width)
    assert np.all(np.isfinite(matrix))


def test_vocabulary_collapsing_and_leakage_audit() -> None:
    """Categorical vocabularies collapse unknown values and audit finds zero leaks."""
    df = _sample_five_flows()
    clean = prepare_lcfs_frame(df)

    assert list(clean["proto"]) == ["tcp", "udp", "icmp", "other", "other"]
    assert list(clean["service"]) == ["http", "dns", "-", "-", "-"]
    assert port_to_service(443) == "ssl"
    assert port_to_service(9999) == "-"

    audit = leakage_audit(load_preprocessor())
    assert audit["passed"] is True
    assert audit["input_leaks"] == []
    assert audit["output_leaks"] == []
