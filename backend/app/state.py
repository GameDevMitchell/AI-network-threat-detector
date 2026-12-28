"""In-memory ring buffers, counters, and source-grouped incident ledger.

Why this exists: WIREDESK runs without a database on a single laptop. Bounded
collections (5,000 recent flows, 900 one-second buckets for 15 minutes, capped
incident ledger) keep memory flat during extended runs and soak tests.
"""

from __future__ import annotations

import time
from collections import Counter, deque
from typing import Any

from backend.app.headlines import annotation, headline

MODEL_ORDER: tuple[str, ...] = ("lr", "rf", "hgb", "mlp", "iforest", "ae")
BASELINE_MODEL_IDS: tuple[str, ...] = ("local_if", "local_ae")
ALL_MODEL_IDS: tuple[str, ...] = MODEL_ORDER + BASELINE_MODEL_IDS


class WireState:
    """Thread-safe / single-loop in-memory store for flows, counters, and incidents."""

    def __init__(self, k: int = 3) -> None:
        self.k: int = int(k)
        self.edition: int = 1
        self.mode: str = "archive"
        self.live_phase: str = "uncalibrated"
        self.calibration_collected: int = 0
        self.calibration_min_flows: int = 300
        self.reset(edition=1)

    def reset(self, edition: int | None = None) -> None:
        """Clear ring buffers and start a fresh edition."""
        if edition is not None:
            self.edition = int(edition)
        self.recent_flows: deque[dict[str, Any]] = deque(maxlen=5000)
        self.second_buckets: dict[int, dict[str, int]] = {}
        self.second_keys: deque[int] = deque(maxlen=900)
        self.totals: dict[str, int] = {"flows": 0, "flagged": 0, "incidents": 0}
        self.per_model_votes: dict[str, int] = {mid: 0 for mid in ALL_MODEL_IDS}
        self.category_counts: Counter[str] = Counter()
        self.flagged_src_counts: Counter[str] = Counter()

        self.incidents: list[dict[str, Any]] = []
        self._active_by_src: dict[str, dict[str, Any]] = {}
        self._next_incident_id: int = 1
        self.next_flow_seq: int = 1

    def _record_second(self, sec: int, flagged: bool) -> None:
        if sec not in self.second_buckets:
            if len(self.second_keys) == self.second_keys.maxlen and self.second_keys:
                oldest = self.second_keys.popleft()
                self.second_buckets.pop(oldest, None)
            self.second_keys.append(sec)
            self.second_buckets[sec] = {"t": sec, "flows": 0, "flagged": 0}
        self.second_buckets[sec]["flows"] += 1
        if flagged:
            self.second_buckets[sec]["flagged"] += 1

    def _severity_for(
        self,
        peak_vote_count: int,
        flow_count: int,
        *,
        is_live: bool = False,
        adv_agree_span: float = 0.0,
    ) -> str:
        if is_live:
            if flow_count >= 50 or (peak_vote_count >= self.k and adv_agree_span >= 20.0):
                return "frontpage"
            if peak_vote_count >= self.k:
                return "warning"
            return "notice"
        if peak_vote_count >= 6 or flow_count >= 50:
            return "frontpage"
        if peak_vote_count >= self.k + 1:
            return "warning"
        return "notice"

    def _serialize_incident(self, inc: dict[str, Any], now_t: float) -> dict[str, Any]:
        top_features: list[dict[str, Any]] = []
        feat_counts: Counter[str] = inc["_why_counts"]
        for feat, _cnt in feat_counts.most_common(3):
            vals = inc["_why_values"][feat]
            Zs = inc["_why_zs"][feat]
            norm_med = inc["_why_medians"][feat]
            top_features.append(
                {
                    "feature": feat,
                    "value": round(sum(vals) / len(vals), 4),
                    "normal_median": round(norm_med, 4),
                    "z": round(sum(Zs) / len(Zs), 3),
                }
            )

        is_live = bool(inc.get("_live", False))
        if is_live:
            if "Possible scan" in inc["_cat_counts"] or len(inc["_dst_ports"]) >= 20:
                majority_cat = "Possible scan"
            elif "Possible flood" in inc["_cat_counts"]:
                majority_cat = "Possible flood"
            else:
                majority_cat = (
                    inc["_cat_counts"].most_common(1)[0][0]
                    if inc["_cat_counts"]
                    else "Unusual traffic"
                )
        else:
            majority_cat = (
                inc["_cat_counts"].most_common(1)[0][0]
                if inc["_cat_counts"]
                else "Generic"
            )
        dst_primary = (
            inc["_dst_counts"].most_common(1)[0][0]
            if inc["_dst_counts"]
            else ""
        )
        adv_span = 0.0
        if inc.get("_adv_agree_start") is not None and inc.get("_adv_agree_end") is not None:
            adv_span = float(inc["_adv_agree_end"]) - float(inc["_adv_agree_start"])
        severity = self._severity_for(
            inc["peak_vote_count"],
            inc["flow_count"],
            is_live=is_live,
            adv_agree_span=adv_span,
        )

        truth_summary = None
        if not is_live and inc["_truth_total"] > 0:
            actual_cat = (
                inc["_truth_cats"].most_common(1)[0][0]
                if inc["_truth_cats"]
                else "Normal"
            )
            truth_summary = {
                "actual_category": actual_cat,
                "correct_count": inc["_truth_correct"],
                "total_count": inc["_truth_total"],
            }

        out: dict[str, Any] = {
            "id": inc["id"],
            "start": inc["start"],
            "end": inc["end"],
            "src": inc["src"],
            "dst_primary": dst_primary,
            "flow_count": inc["flow_count"],
            "distinct_dst_ports": len(inc["_dst_ports"]),
            "category": majority_cat,
            "peak_vote_count": inc["peak_vote_count"],
            "severity": severity,
            "sample_flows": list(inc["sample_flows"]),
            "why": top_features,
            "votes": {mid: 1 if inc["_model_votes"].get(mid, 0) > 0 else 0 for mid in ALL_MODEL_IDS},
            "model_vote_counts": dict(inc["_model_votes"]),
            "latest_scores": dict(inc["_latest_scores"]),
            "active": (now_t - inc["end"]) <= 10.0,
        }
        if truth_summary is not None:
            out["truth_summary"] = truth_summary
        out["annotation"] = annotation(out)
        return out

    def ingest_flows(self, flows: list[dict[str, Any]], now_t: float | None = None) -> list[dict[str, Any]]:
        """Update counters, ring buffers, and source-grouped incidents; return touched incidents."""
        touched_ids: dict[int, dict[str, Any]] = {}
        ref_t = float(now_t if now_t is not None else time.time())

        for flow in flows:
            flow["id"] = self.next_flow_seq
            self.next_flow_seq += 1

            t_val = float(flow.get("t", ref_t))
            sec = int(t_val)
            flagged = bool(flow.get("flagged", False))

            self.recent_flows.append(flow)
            self._record_second(sec, flagged)
            self.totals["flows"] += 1
            if flagged:
                self.totals["flagged"] += 1
                self.flagged_src_counts[str(flow["src"])] += 1
                self.category_counts[str(flow["category"])] += 1

            for mid, voted in flow.get("votes", {}).items():
                if voted:
                    self.per_model_votes[mid] = self.per_model_votes.get(mid, 0) + 1

            if not flagged:
                continue

            src = str(flow["src"])
            existing = self._active_by_src.get(src)
            if existing is not None and (t_val - existing["end"]) <= 10.0:
                inc = existing
                inc["end"] = max(inc["end"], t_val)
            else:
                inc = {
                    "id": self._next_incident_id,
                    "start": t_val,
                    "end": t_val,
                    "src": src,
                    "flow_count": 0,
                    "peak_vote_count": 0,
                    "sample_flows": [],
                    "_dst_counts": Counter(),
                    "_dst_ports": set(),
                    "_cat_counts": Counter(),
                    "_why_counts": Counter(),
                    "_why_values": {},
                    "_why_zs": {},
                    "_why_medians": {},
                    "_model_votes": {mid: 0 for mid in ALL_MODEL_IDS},
                    "_latest_scores": {mid: 0.0 for mid in ALL_MODEL_IDS},
                    "_truth_correct": 0,
                    "_truth_total": 0,
                    "_truth_cats": Counter(),
                    "_live": self.mode == "live",
                    "_adv_agree_start": None,
                    "_adv_agree_end": None,
                }
                self._next_incident_id += 1
                self.totals["incidents"] += 1
                self._active_by_src[src] = inc
                self.incidents.append(inc)
                if len(self.incidents) > 500:
                    dropped = self.incidents.pop(0)
                    if self._active_by_src.get(dropped["src"]) is dropped:
                        self._active_by_src.pop(dropped["src"], None)

            inc["flow_count"] += 1
            inc["peak_vote_count"] = max(inc["peak_vote_count"], int(flow["vote_count"]))
            if self.mode == "live" or inc.get("_live", False):
                inc["_live"] = True
                adv_cnt = int(flow.get("advisory_vote_count", flow.get("vote_count", 0)))
                if adv_cnt >= self.k:
                    if inc["_adv_agree_start"] is None:
                        inc["_adv_agree_start"] = t_val
                    else:
                        inc["_adv_agree_start"] = min(inc["_adv_agree_start"], t_val)
                    if inc["_adv_agree_end"] is None:
                        inc["_adv_agree_end"] = t_val
                    else:
                        inc["_adv_agree_end"] = max(inc["_adv_agree_end"], t_val)
            inc["_dst_counts"][str(flow["dst"])] += 1
            inc["_dst_ports"].add(int(flow["dport"]))
            inc["_cat_counts"][str(flow["category"])] += 1

            if len(inc["sample_flows"]) < 5:
                inc["sample_flows"].append(flow)

            for mid in ALL_MODEL_IDS:
                if flow["votes"].get(mid, 0):
                    inc["_model_votes"][mid] += 1
                if mid in flow.get("scores", {}):
                    inc["_latest_scores"][mid] = float(flow["scores"][mid])

            for w in flow.get("why", []):
                feat = str(w["feature"])
                inc["_why_counts"][feat] += 1
                inc["_why_values"].setdefault(feat, []).append(float(w["value"]))
                inc["_why_zs"].setdefault(feat, []).append(float(w["z"]))
                inc["_why_medians"][feat] = float(w["normal_median"])

            if "truth_label" in flow:
                inc["_truth_total"] += 1
                if int(flow["truth_label"]) == 1:
                    inc["_truth_correct"] += 1
                inc["_truth_cats"][str(flow.get("truth_category", "Normal"))] += 1

            touched_ids[inc["id"]] = inc

        return [
            self._serialize_incident(inc, ref_t)
            for inc in touched_ids.values()
        ]

    def series(self, seconds: int = 900, now_t: float | None = None) -> list[dict[str, int]]:
        """Return dense per-second series for up to the last 15 minutes (900 s)."""
        end_sec = int(now_t if now_t is not None else time.time())
        start_sec = end_sec - seconds + 1
        out: list[dict[str, int]] = []
        for s in range(start_sec, end_sec + 1):
            bucket = self.second_buckets.get(s)
            if bucket is None:
                out.append({"t": s, "flows": 0, "flagged": 0})
            else:
                out.append({"t": s, "flows": bucket["flows"], "flagged": bucket["flagged"]})
        return out

    def recent_incidents(self, window_s: float = 60.0, now_t: float | None = None) -> list[dict[str, Any]]:
        """Return incidents whose last activity falls within window_s of now_t."""
        ref_t = float(now_t if now_t is not None else time.time())
        cutoff = ref_t - window_s
        return [
            self._serialize_incident(inc, ref_t)
            for inc in self.incidents
            if inc["end"] >= cutoff
        ]

    def all_incidents(self, now_t: float | None = None) -> list[dict[str, Any]]:
        """Return serialized incidents newest-first."""
        ref_t = float(now_t if now_t is not None else time.time())
        return [
            self._serialize_incident(inc, ref_t)
            for inc in reversed(self.incidents[-100:])
        ]

    def tick_payload(self, now_t: float | None = None) -> dict[str, Any]:
        """Build the 1-second WebSocket tick payload."""
        ref_t = float(now_t if now_t is not None else time.time())
        sec_now = int(ref_t)
        cur = self.second_buckets.get(sec_now, {"flows": 0, "flagged": 0})
        last_60 = self.series(seconds=60, now_t=ref_t)
        flows_60 = sum(b["flows"] for b in last_60)
        flagged_60 = sum(b["flagged"] for b in last_60)
        flagged_pct_60 = (flagged_60 / flows_60) * 100.0 if flows_60 > 0 else 0.0

        if flagged_pct_60 < 2.0:
            conditions = "FAIR"
        elif flagged_pct_60 <= 10.0:
            conditions = "UNSETTLED"
        else:
            conditions = "STORMY"

        recent_inc = self.recent_incidents(window_s=60.0, now_t=ref_t)
        hl = headline(
            flows_last_60s=flows_60,
            flagged_last_60s=flagged_60,
            recent_incidents=recent_inc,
            now_t=ref_t,
            mode=self.mode,
            live_phase=self.live_phase,
            calibration_collected=self.calibration_collected,
            calibration_min_flows=self.calibration_min_flows,
        )
        return {
            "type": "tick",
            "t": ref_t,
            "flows_per_s": cur["flows"],
            "flagged_per_s": cur["flagged"],
            "totals": dict(self.totals),
            "per_model_votes": dict(self.per_model_votes),
            "category_counts": dict(self.category_counts.most_common()),
            "top_talkers": [
                {"src": src, "count": cnt}
                for src, cnt in self.flagged_src_counts.most_common(5)
            ],
            "conditions": conditions,
            "flagged_pct_60s": round(flagged_pct_60, 2),
            "headline": hl["headline"],
            "deck": hl["deck"],
        }
