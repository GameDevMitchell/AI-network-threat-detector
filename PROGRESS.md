# WIREDESK — Build Progress Log

## Phase 0 — Project skeleton and environment (2026-12-27)
- Initialized Git repository (`main`) in `wiredesk/`, copied `PLAN.md`, created `.gitignore` (ignoring `.venv/`, `__pycache__/`, `data/raw/`, keeping `ml/artefacts/` tracked), and scaffolded the full repository layout.
- Created `.venv` (Python 3.12.16), installed FastAPI, Uvicorn (`[standard]`), pandas, numpy, scikit-learn, joblib, scipy, huggingface_hub, requests, scapy, pytest, httpx, websockets, and CPU PyTorch (`2.16.0+cpu`), and pinned package versions in `requirements.txt`.
- Implemented minimal `backend/app/main.py` serving placeholder `frontend/index.html` at `/` and `{"ok": true}` at `/api/health`.
- Implemented `scripts/fetch_assets.py`, downloading offline `d3@7.9.0` (`279,706` B) and variable WOFF2 fonts (`fraunces-latin-full-normal.woff2`, `newsreader-latin-opsz-normal.woff2`, `newsreader-latin-opsz-italic.woff2`, `jetbrains-mono-latin-wght-normal.woff2`), all passing `>10 KB` and `wOF2` header checks.
- **VERIFY 0:** `sklearn` + `torch` import check passed (`ok`); `uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` started cleanly and returned `{"ok":true}` on `/api/health` and HTTP `200` on `/`.

## Phase 1 — Get the data (2026-12-27)
- Implemented `ml/download_data.py` to fetch UNSW-NB15 from Hugging Face mirrors (`Mouwiya/UNSW-NB15` and `Mireu-Lab/UNSW-NB15`), validate exact row counts and required columns, lowercase column names in memory without modifying raw files, and print manual UNSW fallback instructions if mirrors fail.
- Verified `Mouwiya/UNSW-NB15/UNSW_NB15_training-set.csv` (`175,341` rows) as training and `Mireu-Lab/UNSW-NB15/train.csv` (`82,332` rows) as testing (mirror `test.csv` had `175,341` rows and was rejected by validator).
- **VERIFY 1:** Training set `175,341` rows (`56,000` normal / `31.94%`, `119,341` attack / `68.06%`, `0` missing values); Testing set `82,332` rows (`37,000` normal / `44.94%`, `45,332` attack / `55.06%`, `0` missing values). All 10 `attack_cat` distributions match the official UNSW-NB15 partition.

## Phase 2 — Features and preprocessing (2026-12-27)
- Implemented `ml/features.py` defining the 26-column live-compatible feature set (24 numeric + 2 categorical `proto`/`service`), canonical vocabulary collapsing, `build_preprocessor()` (`np.log1p` on the 20 heavy-tailed numerics + `StandardScaler` on all 24 numerics + `OneHotEncoder(handle_unknown="ignore")`), 85/15 stratified train/validation split (seed `42`), `flows_to_matrix()`, and `leakage_audit()`.
- Fit and saved `ml/artefacts/preprocessor.joblib` (`5.2 KB`) strictly on the 85% training split (`149,039` rows).
- Added `pytest.ini` and `tests/test_features.py`.
- **VERIFY 2:** Matrix shapes `X_train=(149039, 41)`, `X_val=(26302, 41)`, `X_test=(82332, 41)` (`41` dimensions); leakage audit passed (`0` leaks across all `19` excluded columns); `pytest -v tests/test_features.py` passed (`2 passed`).

## Phase 3 — Train and compare the six models (2026-12-27)
- Implemented `ml/models.py` (`MLPNet`, `AutoencoderNet`), `ml/evaluate.py` (5% validation-FPR calibration, test metrics, ≤200-pt ROC/PR downsampling, per-category recall, k-of-6 ensemble, schema validation), `ml/train.py`, and `tests/test_results.py`.
- Trained all six detectors (`lr`, `rf`, `hgb`, `mlp`, `iforest`, `ae`), `rf_category` (10 classes, `77.12%` accuracy), and saved `normal_baseline.joblib` + `results.json`.
- **VERIFY 3:** `python -m ml.train` completed cleanly; best F1 on test set is `MLP Neural Network` (`F1=0.9293`, `Acc=0.9181`, `AUC=0.9868`), followed by `Histogram Gradient Boosting` (`F1=0.9181`), `Random Forest` (`F1=0.9178`), `Logistic Regression` (`F1=0.8971`), `Autoencoder` (`F1=0.8476`), and `Isolation Forest` (`F1=0.7370`). Re-running `python -m ml.train` produced 100% identical thresholds, metrics, confusion matrices, curves, per-category recall, and ensemble numbers; `pytest -v` passed (`3 passed`).

## Phase 4 — Backend: scoring, replay and the live stream (2026-12-27)
- Implemented `backend/app/scoring.py` (`ModelScorer` loading all six models, `rf_category`, thresholds, and `normal_baseline.joblib` to score batches vectorised and compute top-3 z-deviation "why flagged" explanations), `backend/app/scenarios.py` (deterministic seeded playlists from the test set only: `quiet`, `scanner`, `flood`, `everything`), `backend/app/state.py` (ring buffers + 10 s source-grouped incidents), `backend/app/headlines.py` (rule-based headlines and marginalia), `backend/app/replay.py` (250 ms async replay loop + WebSocket broadcaster capped at 100 flows/message), and `backend/app/main.py` (REST API + `/ws`).
- Added `scripts/ws_smoke.py` and `tests/test_incidents.py`.
- **VERIFY 4:** `pytest -v` passed (`5 passed`); measured 50-flow batch scoring latency `70.90 ms` (`< 100 ms`); 30 s `scripts/ws_smoke.py` (`scanner` @ `16×`) streamed `3,840` flows (`1,182` flagged, `70` incidents, peak `Dispatch No. 19: Reconnaissance 203.0.113.17 -> 10.20.0.204`, `198` flows across `198` ports) and transitioned headlines from `'Quiet on the wire'` to `'Scan under way from 203.0.113.17'`.
