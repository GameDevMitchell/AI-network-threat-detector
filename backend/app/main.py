"""FastAPI application for WIREDESK REST controls, WebSocket stream, and static UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import json

from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.app.cloud_demo import CloudDemoLibrary, CloudDemoScorer, is_cloud_demo_mode
from backend.app.replay import ReplayEngine
from backend.app.state import WireState

REPO_ROOT = Path(__file__).resolve().parents[2]
FRONTEND_DIR = REPO_ROOT / "frontend"


class ControlRequest(BaseModel):
    """Schema for POST /api/control requests."""

    action: str
    value: Any = None


class InterfaceRequest(BaseModel):
    """Schema for POST /api/live/interface requests."""

    iface: str


class CalibrateRequest(BaseModel):
    """Schema for POST /api/live/calibrate requests."""

    seconds: int = 90
    min_flows: int = 300


def _read_requirements_versions() -> list[dict[str, str]]:
    """Parse pinned dependency versions from requirements.txt for the Methods page."""
    req_path = REPO_ROOT / "requirements.txt"
    if not req_path.exists():
        return []
    entries: list[dict[str, str]] = []
    for raw_line in req_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("# PyTorch CPU"):
            # Extract e.g. torch==2.16.0
            for token in line.split():
                if token.startswith("torch=="):
                    entries.append({"package": "torch (CPU)", "version": token.split("==", 1)[1]})
            continue
        if line.startswith("#"):
            continue
        if "==" in line:
            pkg, ver = line.split("==", 1)
            entries.append({"package": pkg.strip(), "version": ver.strip()})
    return entries


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load ML artefacts (or Cloud Demo bundle) and start the replay loop on boot."""
    cloud_demo = is_cloud_demo_mode()
    if cloud_demo:
        scorer = CloudDemoScorer()
        library = CloudDemoLibrary()
    else:
        from backend.app.scenarios import ScenarioLibrary
        from backend.app.scoring import ModelScorer

        scorer = ModelScorer()
        library = ScenarioLibrary()

    state = WireState(k=3)
    engine = ReplayEngine(scorer=scorer, library=library, state=state, cloud_demo=cloud_demo)
    app.state.scorer = scorer
    app.state.library = library
    app.state.wire_state = state
    app.state.engine = engine
    engine.start_loop()
    try:
        yield
    finally:
        await engine.stop_loop()


app = FastAPI(title="WIREDESK", version="1.0.0", lifespan=lifespan)

for sub in ("css", "js", "fonts", "vendor"):
    sub_dir = FRONTEND_DIR / sub
    if sub_dir.exists():
        app.mount(f"/{sub}", StaticFiles(directory=sub_dir), name=sub)


@app.get("/")
def index() -> FileResponse:
    """Serve the single-page front-end entry point without a build step."""
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    """Return empty 204 so browsers do not log a 404 favicon error."""
    return Response(status_code=204)


@app.get("/api/health")
def health() -> dict[str, bool]:
    """Lightweight readiness probe used during startup and preflight checks."""
    return {"ok": True}


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    """Return full in-memory snapshot of counters, series, incidents, and settings."""
    engine: ReplayEngine = app.state.engine
    payload = engine.snapshot_payload()
    payload["dependencies"] = _read_requirements_versions()
    return payload


@app.get("/api/results")
def get_results() -> dict[str, Any]:
    """Return the verified evaluation benchmark JSON from ml/artefacts/results.json."""
    return app.state.scorer.results


@app.get("/api/scenarios")
def get_scenarios() -> list[dict[str, Any]]:
    """List available Archive replay scenarios."""
    return app.state.library.list_scenarios()


@app.get("/api/interfaces")
def get_interfaces() -> dict[str, Any]:
    """List usable network interfaces and the currently selected Live interface."""
    engine: ReplayEngine = app.state.engine
    if engine.cloud_demo:
        return {"interfaces": [], "current": "", "cloud_demo": True}
    from backend.app.live.capture import list_interfaces

    return {"interfaces": list_interfaces(), "current": engine.live_iface, "cloud_demo": False}


@app.post("/api/live/interface")
async def post_live_interface(req: InterfaceRequest) -> dict[str, Any]:
    """Select the network interface for Live wire capture."""
    engine: ReplayEngine = app.state.engine
    try:
        return await engine.apply_control("set_interface", req.iface)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/live/calibrate")
async def post_live_calibrate(req: CalibrateRequest | None = None) -> dict[str, Any]:
    """Start local baseline learning window for Live wire mode."""
    engine: ReplayEngine = app.state.engine
    payload = req.model_dump() if req is not None else {"seconds": 90, "min_flows": 300}
    try:
        return await engine.apply_control("calibrate", payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/control")
async def post_control(req: ControlRequest) -> dict[str, Any]:
    """Mutate replay state (start, pause, resume, reset, speed, scenario, k, mode)."""
    engine: ReplayEngine = app.state.engine
    try:
        return await engine.apply_control(req.action, req.value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket) -> None:
    """Push hello, flow batches, 1-s ticks, incident updates, and status over WebSocket."""
    engine: ReplayEngine = app.state.engine
    await ws.accept()
    engine.clients.add(ws)
    try:
        await ws.send_json(engine.snapshot_payload())
        await ws.send_json(engine.status_payload())
        while True:
            raw_text = await ws.receive_text()
            try:
                msg = json.loads(raw_text)
            except Exception:
                continue
            if isinstance(msg, dict) and msg.get("type") == "control" and msg.get("action"):
                try:
                    await engine.apply_control(str(msg["action"]), msg.get("value"))
                except ValueError as exc:
                    await ws.send_json({"type": "error", "detail": str(exc)})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        engine.clients.discard(ws)
