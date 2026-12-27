# WIREDESK — Build Progress Log

## Phase 0 — Project skeleton and environment (2026-12-27)
- Initialized Git repository (`main`) in `wiredesk/`, copied `PLAN.md`, created `.gitignore` (ignoring `.venv/`, `__pycache__/`, `data/raw/`, keeping `ml/artefacts/` tracked), and scaffolded the full repository layout.
- Created `.venv` (Python 3.12.16), installed FastAPI, Uvicorn (`[standard]`), pandas, numpy, scikit-learn, joblib, scipy, huggingface_hub, requests, scapy, pytest, httpx, websockets, and CPU PyTorch (`2.16.0+cpu`), and pinned package versions in `requirements.txt`.
- Implemented minimal `backend/app/main.py` serving placeholder `frontend/index.html` at `/` and `{"ok": true}` at `/api/health`.
- Implemented `scripts/fetch_assets.py`, downloading offline `d3@7.9.0` (`279,706` B) and variable WOFF2 fonts (`fraunces-latin-full-normal.woff2`, `newsreader-latin-opsz-normal.woff2`, `newsreader-latin-opsz-italic.woff2`, `jetbrains-mono-latin-wght-normal.woff2`), all passing `>10 KB` and `wOF2` header checks.
- **VERIFY 0:** `sklearn` + `torch` import check passed (`ok`); `uvicorn backend.app.main:app --host 127.0.0.1 --port 8000` started cleanly and returned `{"ok":true}` on `/api/health` and HTTP `200` on `/`.
