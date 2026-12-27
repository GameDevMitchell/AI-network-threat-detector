"""Minimal FastAPI entry point for WIREDESK (Phase 0 skeleton)."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

# Resolve paths relative to repository root so uvicorn works from any working directory.
REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"

app = FastAPI(title="WIREDESK", version="0.1.0")


@app.get("/")
def index() -> FileResponse:
    """Serve the single-page front-end entry point without a build step."""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health() -> dict[str, bool]:
    """Lightweight readiness probe used during startup and preflight checks."""
    return {"ok": True}
