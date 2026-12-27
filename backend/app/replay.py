"""Async replay loop and WebSocket broadcaster for Archive mode."""

from __future__ import annotations

import asyncio
import contextlib
import time
from typing import Any

import pandas as pd
from fastapi import WebSocket

from backend.app.scenarios import ScenarioLibrary
from backend.app.scoring import ModelScorer
from backend.app.state import WireState

BASE_FLOWS_PER_SEC = 8
TICK_INTERVAL_S = 0.25
MAX_FLOWS_PER_WS_MSG = 100


class ReplayEngine:
    """Streams deterministic test-set scenarios through ModelScorer to WebSocket clients."""

    def __init__(
        self,
        scorer: ModelScorer,
        library: ScenarioLibrary,
        state: WireState,
    ) -> None:
        self.scorer = scorer
        self.library = library
        self.state = state

        self.mode: str = "archive"
        self.running: bool = True
        self.scenario: str = "quiet"
        self.speed: int = 1
        self.k: int = 3
        self.edition: int = 1
        self.errors: list[str] = []

        self.cursor: int = 0
        self.clients: set[WebSocket] = set()
        self._task: asyncio.Task[None] | None = None
        self._tick_counter: int = 0

    def start_loop(self) -> None:
        """Start the background asyncio replay loop."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop())

    async def stop_loop(self) -> None:
        """Cancel the background replay loop cleanly on server shutdown."""
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None

    def status_payload(self) -> dict[str, Any]:
        """Build the WebSocket/REST status snapshot."""
        return {
            "type": "status",
            "mode": self.mode,
            "running": self.running,
            "scenario": self.scenario,
            "speed": self.speed,
            "k": self.k,
            "edition": self.edition,
            "errors": list(self.errors),
        }

    def snapshot_payload(self) -> dict[str, Any]:
        """Build full snapshot for GET /api/state and WebSocket hello."""
        now_t = time.time()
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
            },
            "mode": self.mode,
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

    def _next_slice(self, count: int) -> tuple[pd.DataFrame, bool]:
        """Take `count` rows from the current scenario playlist, looping at end."""
        playlist = self.library.get_playlist(self.scenario)
        total = len(playlist)
        end = self.cursor + count
        if end <= total:
            chunk = playlist.iloc[self.cursor : end].copy()
            self.cursor = end if end < total else 0
            return chunk, (end == total)

        # Wrap across boundary and increment edition.
        first_part = playlist.iloc[self.cursor :]
        rem = count - len(first_part)
        second_part = playlist.iloc[:rem]
        self.cursor = rem % total
        return pd.concat([first_part, second_part], ignore_index=True), True

    async def step_once(self) -> None:
        """Advance one 250 ms replay tick: score due flows and broadcast updates."""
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

        self._tick_counter += 1
        if self._tick_counter >= 4:
            self._tick_counter = 0
            tick = self.state.tick_payload(now_t=now_t)
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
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
        if action in ("start", "resume"):
            self.running = True
        elif action == "pause":
            self.running = False
        elif action == "reset":
            self.cursor = 0
            self.edition += 1
            self.state.reset(edition=self.edition)
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            await self.broadcast(tick)
        elif action == "set_speed":
            spd = int(value)
            if spd not in (1, 4, 16):
                raise ValueError("Speed must be 1, 4, or 16")
            self.speed = spd
        elif action == "set_scenario":
            scen = str(value)
            self.library.get_playlist(scen)  # validate scenario name
            self.scenario = scen
            self.cursor = 0
            self.edition = 1
            self.state.reset(edition=1)
            tick = self.state.tick_payload(now_t=time.time())
            tick["mean_latency_ms"] = self.scorer.mean_latency_ms
            tick["edition"] = self.edition
            await self.broadcast(tick)
        elif action == "set_k":
            k_val = int(value)
            if not (1 <= k_val <= 6):
                raise ValueError("k must be between 1 and 6")
            self.k = k_val
            self.state.k = k_val
        elif action == "set_mode":
            mode_val = str(value)
            if mode_val not in ("archive", "live"):
                raise ValueError("mode must be 'archive' or 'live'")
            self.mode = mode_val
            if mode_val == "live":
                self.running = False
                self.errors = [
                    "Live wire capture is not enabled in Archive release. Switch to Archive."
                ]
            else:
                self.errors = []
        else:
            raise ValueError(f"Unknown control action: {action}")

        status = self.status_payload()
        await self.broadcast(status)
        return status
