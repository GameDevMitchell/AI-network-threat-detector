"""Rule-based editorial headlines, decks, and marginalia for WIREDESK (no LLM)."""

from __future__ import annotations

from typing import Any

QUIET_HEADLINES: tuple[str, ...] = (
    "Quiet on the wire",
    "Nothing to report",
    "Calm seas",
    "The wire is quiet",
    "All quiet at the gate",
)

ANNOTATION_TEMPLATES: dict[str, tuple[str, ...]] = {
    "Reconnaissance": (
        "Burst of {flow_count} {flow_word} to {ports} {port_word} — reads like a scan.",
        "{flow_count} {probe_word} from {src} sweeping {ports} {port_word}.",
        "Rapid port enumeration across {ports} {target_word} in {secs} s.",
    ),
    "DoS": (
        "Sustained flood: {flow_count} {flow_word} aimed at {dst}.",
        "Heavy pressure on {dst} ({flow_count} {flow_word} in {secs} s).",
        "Repeated high-rate connections from {src} against {dst}.",
    ),
    "Exploits": (
        "{flow_count} suspect exploit {attempt_word} targeting {dst}.",
        "Payload anomaly flagged by {agree} of 6 models on {dst}.",
        "Unusual session profile from {src}; {flow_count} {flow_word} held.",
    ),
    "Fuzzers": (
        "Malformed input burst: {flow_count} fuzzer-like {flow_word}.",
        "Erratic packet cadence from {src} across {flow_count} {flow_word}.",
        "Noisy probing against {dst}; {agree} of 6 detectors concur.",
    ),
    "Generic": (
        "Automated attack pattern: {flow_count} flagged {flow_word}.",
        "High-confidence signature match ({agree}/6) from {src}.",
        "Sharp anomaly spike on {dst} ({flow_count} {flow_word}).",
    ),
    "Possible scan": (
        "Burst of {flow_count} {flow_word} to {ports} {port_word} — reads like a scan.",
        "{flow_count} {probe_word} from {src} sweeping {ports} {port_word}.",
        "Rapid port enumeration across {ports} {target_word} in {secs} s.",
    ),
    "Possible flood": (
        "Sustained flood: {flow_count} {flow_word} aimed at {dst}.",
        "Heavy pressure on {dst} ({flow_count} {flow_word} in {secs} s).",
        "Repeated high-rate connections from {src} against {dst}.",
    ),
    "Unusual traffic": (
        "{flow_count} abnormal {flow_word} from {src}; both local baselines agree.",
        "Marked deviation from local baseline on {dst} ({flow_count} {flow_word}).",
        "Unusual traffic from {src} held for review ({agree}/6 lab models also concur).",
    ),
}

DEFAULT_ANNOTATIONS: tuple[str, ...] = (
    "{flow_count} abnormal {flow_word} from {src}; {agree} of 6 models agree.",
    "Marked deviation from baseline on {dst} ({flow_count} {flow_word}).",
    "Unusual traffic from {src} held for review ({agree}/6 votes).",
)


def _plural(n: int, singular: str, plural: str | None = None) -> str:
    return singular if n == 1 else (plural or f"{singular}s")


def annotation(incident: dict[str, Any]) -> str:
    """Return one deterministic editor's margin note per incident."""
    cat = str(incident.get("category", "Generic"))
    templates = ANNOTATION_TEMPLATES.get(cat, DEFAULT_ANNOTATIONS)
    inc_id = int(incident.get("id", 1))
    tmpl = templates[inc_id % len(templates)]
    flow_count = int(incident.get("flow_count", 0))
    ports = int(incident.get("distinct_dst_ports", 1))
    secs = max(1, int(round(float(incident.get("end", 0)) - float(incident.get("start", 0)))))
    return tmpl.format(
        flow_count=flow_count,
        flow_word=_plural(flow_count, "flow"),
        probe_word=_plural(flow_count, "probe"),
        attempt_word=_plural(flow_count, "attempt"),
        ports=ports,
        port_word=_plural(ports, "port"),
        target_word=_plural(ports, "target"),
        src=incident.get("src", "unknown"),
        dst=incident.get("dst_primary", "unknown"),
        agree=int(incident.get("peak_vote_count", 0)),
        secs=secs,
    )


def headline(
    *,
    flows_last_60s: int,
    flagged_last_60s: int,
    recent_incidents: list[dict[str, Any]],
    now_t: float,
    mode: str = "archive",
    live_phase: str = "uncalibrated",
    calibration_collected: int = 0,
    calibration_min_flows: int = 300,
) -> dict[str, str]:
    """Generate the Front Page lead headline and deck from the last 60 seconds."""
    if mode == "live" and live_phase != "calibrated":
        if live_phase == "calibrating":
            deck = (
                f"Learning this network… {calibration_collected:,} / "
                f"{calibration_min_flows:,} flows observed."
            )
        else:
            deck = (
                "Select an interface and choose Learn this network in the Editor's Desk."
            )
        return {
            "headline": "Not yet briefed — learn this network first",
            "deck": deck,
        }

    if flagged_last_60s == 0 or not recent_incidents:
        idx = int(now_t // 15) % len(QUIET_HEADLINES)
        return {
            "headline": QUIET_HEADLINES[idx],
            "deck": f"{flows_last_60s:,} {_plural(flows_last_60s, 'flow')} observed, none flagged.",
        }

    severity_rank = {"frontpage": 3, "warning": 2, "notice": 1}
    lead = max(
        recent_incidents,
        key=lambda inc: (
            severity_rank.get(str(inc.get("severity", "notice")), 0),
            int(inc.get("flow_count", 0)),
            float(inc.get("end", 0.0)),
        ),
    )

    cat = str(lead.get("category", ""))
    ports = int(lead.get("distinct_dst_ports", 1))
    src = str(lead.get("src", ""))
    dst = str(lead.get("dst_primary", ""))
    count = int(lead.get("flow_count", 0))
    agree = int(lead.get("peak_vote_count", 0))
    secs = max(1, int(round(float(lead.get("end", 0.0)) - float(lead.get("start", 0.0)))))

    if cat in ("Reconnaissance", "Possible scan") or ports >= 20:
        return {
            "headline": f"Scan under way from {src}",
            "deck": (
                f"{count:,} {_plural(count, 'probe')} across {ports} "
                f"{_plural(ports, 'port')} in {secs} {_plural(secs, 'second')}."
            ),
        }

    if cat in ("DoS", "Possible flood") or (count >= 30 and ports <= 3):
        same_dst = [
            inc
            for inc in recent_incidents
            if str(inc.get("dst_primary", "")) == dst
            and (
                str(inc.get("category", "")) in ("DoS", "Possible flood")
                or int(inc.get("flow_count", 0)) >= 20
            )
        ]
        if not same_dst:
            same_dst = [lead]
        total_flows = sum(int(inc.get("flow_count", 0)) for inc in same_dst)
        sources = len({str(inc.get("src", "")) for inc in same_dst})
        span = max(
            1,
            int(
                round(
                    max(float(inc.get("end", 0.0)) for inc in same_dst)
                    - min(float(inc.get("start", 0.0)) for inc in same_dst)
                )
            ),
        )
        return {
            "headline": f"Flood building against {dst}",
            "deck": (
                f"{total_flows:,} {_plural(total_flows, 'flow')} from {sources} "
                f"{_plural(sources, 'source')} in {span} {_plural(span, 'second')}."
            ),
        }

    if mode == "live":
        return {
            "headline": f"Unusual traffic from {src}",
            "deck": (
                f"{count:,} {_plural(count, 'flow')} flagged by local baselines "
                f"({agree} of 6 lab models agree)."
            ),
        }

    return {
        "headline": f"Unusual traffic from {src}",
        "deck": f"{count:,} {_plural(count, 'flow')} flagged, {agree} of 6 models agree.",
    }

