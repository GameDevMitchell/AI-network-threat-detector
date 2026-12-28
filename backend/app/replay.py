"""Async replay loop, live capture orchestrator, and WebSocket broadcaster."""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import TYPE_CHECKING, Any

from fastapi import WebSocket

from backend.app.cloud_demo import CLOUD_BASELINE_MODELS_META, CLOUD_LIVE_UNAVAILABLE_MSG
from backend.app.state import WireState

if TYPE_CHECKING:
    from backend.app.scenarios import ScenarioLibrary
    from backend.app.scoring import ModelScorer

BASE_FLOWS_PER_SEC = 8
TICK_INTERVAL_S = 0.25
MAX_FLOWS_PER_WS_MSG = 100


class ReplayEngine:
    """Streams deterministic Archive scenarios or Live wire flows to WebSocket clients."""

    def __init__(
        self,
        scorer: Any,
        library: Any,
        state: WireState,
        cloud_demo: bool = False,
    ) -> None:
        self.scorer = scorer
        self.library = library
        self.state = state
        self.cloud_demo: bool = bool(cloud_demo)

        self.mode: str = "archive"
        self.running: bool = True
        self.scenario: str = "quiet"
        self.speed: int = 1
        self.k: int = 3
        self.edition: int = 1
        self.errors: list[str] = []

        if self.cloud_demo:
            self.capture = None
            self.calibrator = None
            self.live_iface: str = ""
        else:
            from backend.app.live.calibrate import LocalBaselineCalibrator
            from backend.app.live.capture import LiveCaptureManager

            self.capture = LiveCaptureManager(dashboard_port=8000)
            self.calibrator = LocalBaselineCalibrator(preprocessor=self.scorer.preprocessor)
            self.live_iface = self.capture.iface
        self._live_pending: list[dict[str, Any]] = []

        self.cursor: int = 0
        self.clients: set[WebSocket] = set()
        self._task: asyncio.Task[None] | None = None
        self._tick_counter: int = 0

    def _on_live_flows(self, flows: list[dict[str, Any]]) -> None:
        """Event-loop callback receiving emitted FlowBuilder dicts from LiveCaptureManager."""
        if self.mode == "live" and self.running and flows:
            self._live_pending.extend(flows)

    def _sync_live_state(self) -> dict[str, Any]:
        """Synchronize WireState live calibration flags with LocalBaselineCalibrator."""
        if self.cloud_demo or self.calibrator is None or self.capture is None:
            self.state.mode = self.mode
            self.state.live_phase = "uncalibrated"
            self.state.calibration_collected = 0
            self.state.calibration_min_flows = 300
            return {
                "phase": "uncalibrated",
                "collected_flows": 0,
                "min_flows": 300,
                "target_seconds": 90,
                "elapsed_seconds": 0,
                "thresholds": {"local_if": 0.0, "local_ae": 0.0},
                "baseline_models": list(CLOUD_BASELINE_MODELS_META),
                "iface": "",
                "capturing": False,
                "available": False,
                "cloud_demo": True,
            }

        live_status = self.calibrator.status_dict()
        live_status["iface"] = self.live_iface
        live_status["capturing"] = self.capture.running
        live_status["available"] = True
        live_status["cloud_demo"] = False
        self.state.mode = self.mode
        self.state.live_phase = str(live_status["phase"])
        self.state.calibration_collected = int(live_status["collected_flows"])
        self.state.calibration_min_flows = int(live_status["min_flows"])
        return live_status

    def start_loop(self) -> None:
        """Start the background asyncio replay loop."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop())

    async def stop_loop(self) -> None:
        """Stop live capture and cancel the background replay loop cleanly on shutdown."""
        if self.capture is not None:
            self.capture.stop()
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None

    def status_payload(self) -> dict[str, Any]:
        """Build the WebSocket/REST status snapshot."""
        live_status = self._sync_live_state()
        return {
            "type": "status",
            "mode": self.mode,
            "running": self.running,
            "scenario": self.scenario,
            "speed": self.speed,
            "k": self.k,
            "edition": self.edition,
            "errors": list(self.errors),
            "live": live_status,
        }

    def snapshot_payload(self) -> dict[str, Any]:
        """Build full snapshot for GET /api/state and WebSocket hello."""
        now_t = time.time()
        live_status = self._sync_live_state()
        tick = self.state.tick_payload(now_t=now_t)
        return {
            "type": "hello",
            "settings": {
                "mode": self.mode,
                "running": self.running,
                "scenario": self.scenario,
                "speed": self.speed,
                "k": self.k,
                "edition": self.edition,
                "errors": list(self.errors),
                "live": live_status,
            },
            "mode": self.mode,
            "live": live_status,
            "baseline_models": live_status["baseline_models"],
            "models": self.scorer.models_meta,
            "thresholds": self.scorer.thresholds,
            "counters": tick["totals"],
            "totals": tick["totals"],
            "per_model_votes": tick["per_model_votes"],
            "category_counts": tick["category_counts"],
            "top_talkers": tick["top_talkers"],
            "headline": tick["headline"],
            "deck": tick["deck"],
            "conditions": tick["conditions"],
            "flagged_pct_60s": tick["flagged_pct_60s"],
            "mean_latency_ms": self.scorer.mean_latency_ms,
            "series_60s": self.state.series(seconds=60, now_t=now_t),
            "series_15m": self.state.series(seconds=900, now_t=now_t),
            "active_incidents": self.state.recent_incidents(window_s=60.0, now_t=now_t),
            "incidents": self.state.all_incidents(now_t=now_t),
            "recent_flows": list(self.state.recent_flows)[-100:],
        }

    async def broadcast(self, message: dict[str, Any]) -> None:
        """Push a JSON message to all connected WebSocket clients."""
        if not self.clients:
            return
        dead: list[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def _next_slice(self, count: int) -> tuple[Any, bool]:
        """Take `count` rows from the current scenario playlist, looping at end."""
        playlist = self.library.get_playlist(self.scenario)
        total = len(playlist)
        end = self.cursor + count

        if isinstance(playlist, list):
            if end <= total:
                chunk = playlist[self.cursor : end]
                self.cursor = end if end < total else 0
                return chunk, (end == total)

            first_part = playlist[self.cursor :]
            rem = count - len(first_part)
            second_part = playlist[:rem]
            self.cursor = rem % total
            return list(first_part) + list(second_part), True

        if end <= total:
            chunk = playlist.iloc[self.cursor : end].copy()
            self.cursor = end if end < total else 0
            return chunk, (end == total)

        import pandas as pd

        # Wrap across boundary and increment edition.
        first_part = playlist.iloc[self.cursor :]
        rem = count - len(first_part)
        second_part = playlist.iloc[:rem]
        self.cursor = rem % total
        return pd.concat([first_part, second_part], ignore_index=True), True

    async def step_once(self) -> None:
        """Advance one 250 ms replay or live-wire tick: score due flows and broadcast updates."""
        now_t = time.time()
        if self.running and self.mode == "archive":
            batch_size = max(1, int(round(BASE_FLOWS_PER_SEC * TICK_INTERVAL_S * self.speed)))
            batch_df, looped = self._next_slice(batch_size)
            if looped:
                self.edition += 1
                self.state.edition = self.edition
                await self.broadcast(self.status_payload())

            verdicts = self.scorer.score_batch(batch_df, k=self.k, now_t=now_t)
            touched_incidents = self.state.ingest_flows(verdicts, now_t=now_t)

            # Cap WebSocket flows messages at 100 items, prioritising flagged flows.
            if len(verdicts) > MAX_FLOWS_PER_WS_MSG:
                flagged = [v for v in verdicts if v["flagged"]]
                normal = [v for v in verdicts if not v["flagged"]]
                emit_flows = (flagged + normal)[:MAX_FLOWS_PER_WS_MSG]
            else:
                emit_flows = verdicts

            await self.broadcast({"type": "flows", "flows": emit_flows})
            for inc in touched_incidents:
                await self.broadcast({"type": "incident", "incident": inc})
        elif self.mode == "live" and self.capture is not None and self.calibrator is not None:
            if self.running and not self.capture.running and self.capture.last_error:
                self.running = False
                self.errors = [self.capture.last_error]
                await self.broadcast(self.status_payload())
            raw_flows = self._live_pending
            self._live_pending = []
            if self.running:
                was_calibrating = self.calibrator.phase == "calibrating"
                verdicts: list[dict[str, Any]] = []
                if was_calibrating:
                    if raw_flows:
                        verdicts = self.calibrator.score_live_batch(
                            raw_flows, self.scorer, k=self.k
                        )
                    just_finished = self.calibrator.ingest_calibration_flows(raw_flows)
                    self._sync_live_state()
                    if just_finished:
                        await self.broadcast(self.status_payload())
                else:
                    if raw_flows:
                        verdicts = self.calibrator.score_live_batch(
                            raw_flows, self.scorer, k=self.k
                        )
                    self._sync_live_state()

                if verdicts:
                    touched_incidents = self.state.ingest_flows(verdicts, now_t=now_t)
                    if len(verdicts) > MAX_FLOWS_PER_WS_MSG:
                        flagged = [v for v in verdicts if v["flagged"]]
                        normal = [v for v in verdicts if not v["flagged"]]
                        emit_flows = (flagged + normal)[:MAX_FLOWS_PER_WS_MSG]
                    else:
                        emit_flows = verdicts
                    await self.broadcast({"type": "flows", "flows": emit_flows})
                    for inc in touched_incidents:
                        await self.broadcast({"type": "incident", "incident": inc})

        self._tick_counter += 1
        if self._tick_counter >= 4:
            self._tick_counter = 0
            live_status = self._sync_live_state()
            tick = self.state.tick_payload(now_t=now_t)
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            tick["live"] = live_status
            await self.broadcast(tick)

    async def _run_loop(self) -> None:
        while True:
            t0 = time.monotonic()
            try:
                await self.step_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.errors = [f"Replay error: {exc}"]
                await self.broadcast(self.status_payload())
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.02, TICK_INTERVAL_S - elapsed))

    async def apply_control(self, action: str, value: Any = None) -> dict[str, Any]:
        """Apply a REST /api/control command and broadcast updated status."""
        if self.cloud_demo and (
            action in ("set_interface", "calibrate")
            or (action == "set_mode" and str(value) == "live")
        ):
            self.mode = "archive"
            self.state.mode = "archive"
            self.errors = [CLOUD_LIVE_UNAVAILABLE_MSG]
            status = self.status_payload()
            await self.broadcast(status)
            return status

        if action in ("start", "resume"):
            self.running = True
            if self.cloud_demo:
                self.errors = []
            elif self.mode == "live" and self.capture is not None and not self.capture.running:
                loop = asyncio.get_running_loop()
                ok, err = self.capture.start(loop, self._on_live_flows, iface=self.live_iface)
                if not ok:
                    self.running = False
                    self.errors = [err or "Live wire unavailable. Switch to Archive."]
                else:
                    self.errors = []
        elif action == "pause":
            self.running = False
            if self.cloud_demo:
                self.errors = []
        elif action == "reset":
            self.cursor = 0
            self._live_pending.clear()
            self.edition += 1
            if self.cloud_demo:
                self.errors = []
            self.state.reset(edition=self.edition)
            live_status = self._sync_live_state()
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            tick["live"] = live_status
            await self.broadcast(tick)
        elif action == "set_speed":
            spd = int(value)
            if spd not in (1, 4, 16):
                raise ValueError("Speed must be 1, 4, or 16")
            self.speed = spd
            if self.cloud_demo:
                self.errors = []
        elif action == "set_scenario":
            scen = str(value)
            self.library.get_playlist(scen)  # validate scenario name
            self.scenario = scen
            self.cursor = 0
            self.edition = 1
            if self.cloud_demo:
                self.errors = []
            self.state.reset(edition=1)
            live_status = self._sync_live_state()
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            tick["live"] = live_status
            await self.broadcast(tick)
        elif action == "set_k":
            k_val = int(value)
            if not (1 <= k_val <= 6):
                raise ValueError("k must be between 1 and 6")
            self.k = k_val
            self.state.k = k_val
            if self.cloud_demo:
                self.errors = []
        elif action == "set_mode":
            mode_val = str(value)
            if mode_val not in ("archive", "live"):
                raise ValueError("mode must be 'archive' or 'live'")
            if mode_val == self.mode and mode_val == "live" and self.capture is not None and self.capture.running:
                status = self.status_payload()
                await self.broadcast(status)
                return status
            self.mode = mode_val
            self._live_pending.clear()
            self.edition += 1
            self.state.mode = mode_val
            self.state.reset(edition=self.edition)
            if mode_val == "live" and self.capture is not None:
                loop = asyncio.get_running_loop()
                ok, err = self.capture.start(loop, self._on_live_flows, iface=self.live_iface)
                if ok:
                    self.running = True
                    self.errors = []
                else:
                    self.running = False
                    self.errors = [err or "Live wire unavailable. Switch to Archive."]
            else:
                if self.capture is not None:
                    self.capture.stop()
                self.errors = []
                self.running = True
            live_status = self._sync_live_state()
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            tick["live"] = live_status
            await self.broadcast(tick)
        elif action == "set_interface":
            from backend.app.live.capture import list_interfaces

            iface_val = str(value or "").strip()
            known = {item["name"] for item in list_interfaces()}
            if not iface_val or iface_val not in known:
                raise ValueError(f"Unknown network interface: {iface_val}")
            self.live_iface = iface_val
            self._live_pending.clear()
            if self.calibrator is not None:
                self.calibrator.reset()
            self.edition += 1
            self.state.reset(edition=self.edition)
            if self.mode == "live" and self.capture is not None:
                loop = asyncio.get_running_loop()
                ok, err = self.capture.start(loop, self._on_live_flows, iface=self.live_iface)
                if ok:
                    self.running = True
                    self.errors = []
                else:
                    self.running = False
                    self.errors = [err or "Live wire unavailable. Switch to Archive."]
            live_status = self._sync_live_state()
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            tick["live"] = live_status
            await self.broadcast(tick)
        elif action == "calibrate":
            seconds = 90
            min_flows = 300
            if isinstance(value, dict):
                seconds = int(value.get("seconds", 90))
                min_flows = int(value.get("min_flows", 300))
            elif value is not None:
                seconds = int(value)
            if seconds < 5 or seconds > 600:
                raise ValueError("Calibration seconds must be between 5 and 600")
            if min_flows < 20 or min_flows > 10000:
                raise ValueError("min_flows must be between 20 and 10000")

            if self.mode != "live":
                self.mode = "live"
                self.state.mode = "live"
            if self.capture is not None and not self.capture.running:
                loop = asyncio.get_running_loop()
                ok, err = self.capture.start(loop, self._on_live_flows, iface=self.live_iface)
                if not ok:
                    self.running = False
                    self.errors = [err or "Live wire unavailable. Switch to Archive."]
                    status = self.status_payload()
                    await self.broadcast(status)
                    return status
                self.errors = []
            self.running = True
            self._live_pending.clear()
            self.edition += 1
            self.state.reset(edition=self.edition)
            if self.calibrator is not None:
                self.calibrator.start_calibration(seconds=seconds, min_flows=min_flows)
            live_status = self._sync_live_state()
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            tick["live"] = live_status
            await self.broadcast(tick)
        else:
            raise ValueError(f"Unknown control action: {action}")

        status = self.status_payload()
        await self.broadcast(status)
        return status
