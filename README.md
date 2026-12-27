# WIREDESK

**An AI network-threat detector with a front page instead of a dashboard.**  
Graduation Project 1 · AI-Based Cybersecurity Threat Detection · Near East University

See [PLAN.md](PLAN.md) for the complete phased specification and [PROGRESS.md](PROGRESS.md) for phase-by-phase build logs.

## Setup (Phase 0)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install torch --index-url https://download.pytorch.org/whl/cpu
python scripts/fetch_assets.py
uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```
