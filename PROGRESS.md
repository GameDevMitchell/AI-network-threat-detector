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
