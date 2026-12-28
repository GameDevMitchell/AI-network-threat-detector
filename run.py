"""Single-command WIREDESK launcher: checks artefacts, starts Uvicorn on 127.0.0.1:8000, opens browser."""

from __future__ import annotations

import argparse
import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

import uvicorn

REPO_ROOT = Path(__file__).resolve().parent
ARTEFACTS_DIR = REPO_ROOT / "ml" / "artefacts"
HOST = os.environ.get("HOST") or ("0.0.0.0" if os.environ.get("K_SERVICE") else "127.0.0.1")
PORT = int(os.environ.get("PORT", "8000"))
URL = f"http://{HOST}:{PORT}"

REQUIRED_ARTEFACTS: tuple[str, ...] = (
    "results.json",
    "preprocessor.joblib",
    "normal_baseline.joblib",
    "lr.joblib",
    "rf.joblib",
    "hgb.joblib",
    "iforest.joblib",
    "rf_category.joblib",
    "mlp.pt",
    "ae.pt",
)


def check_artefacts() -> tuple[bool, list[str]]:
    """Verify every trained model artefact required by ModelScorer exists."""
    missing = [
        name
        for name in REQUIRED_ARTEFACTS
        if not (ARTEFACTS_DIR / name).is_file() or (ARTEFACTS_DIR / name).stat().st_size == 0
    ]
    return len(missing) == 0, missing


def _open_browser_when_ready(url: str) -> None:
    deadline = time.monotonic() + 20.0
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=1.0) as resp:
                if resp.status == 200:
                    webbrowser.open(url)
                    return
        except Exception:
            time.sleep(0.25)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start WIREDESK locally on http://127.0.0.1:8000 and open the Front Page."
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Start the server without attempting to launch a desktop browser.",
    )
    args = parser.parse_args()

    ok, missing = check_artefacts()
    if not ok:
        print(f"Missing trained model artefacts in {ARTEFACTS_DIR}:")
        for name in missing:
            print(f"  - {name}")
        print("\nRun `python -m ml.train` first, then run `python run.py` again.")
        return 1

    print(
        f"Artefacts OK: all {len(REQUIRED_ARTEFACTS)} files present in {ARTEFACTS_DIR.relative_to(REPO_ROOT)}/"
    )
    print(f"Starting WIREDESK on {URL} (Ctrl+C to stop)...")

    if not args.no_browser:
        opener = threading.Thread(
            target=_open_browser_when_ready,
            args=(URL,),
            name="wiredesk-browser-open",
            daemon=True,
        )
        opener.start()

    uvicorn.run("backend.app.main:app", host=HOST, port=PORT, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
