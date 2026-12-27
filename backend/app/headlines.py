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
        "Burst of {flow_count} flows to {ports} ports — reads like a scan.",
        "{flow_count} probes from {src} sweeping {ports} ports.",
        "Rapid port enumeration across {ports} targets in {secs} s.",
    ),
    "DoS": (
        "Sustained flood: {flow_count} flows aimed at {dst}.",
        "Heavy pressure on {dst} ({flow_count} flows in {secs} s).",
        "Repeated high-rate connections from {src} against {dst}.",
    ),
    "Exploits": (
        "{flow_count} suspect exploit attempts targeting {dst}.",
        "Payload anomaly flagged by {agree} of 6 models on {dst}.",
        "Unusual session profile from {src}; {flow_count} flows held.",
    ),
    "Fuzzers": (
        "Malformed input burst: {flow_count} fuzzer-like flows.",
        "Erratic packet cadence from {src} across {flow_count} flows.",
        "Noisy probing against {dst}; {agree} of 6 detectors concur.",
    ),
    "Generic": (
        "Automated attack pattern: {flow_count} flagged flows.",
        "High-confidence signature match ({agree}/6) from {src}.",
        "Sharp anomaly spike on {dst} ({flow_count} flows).",
    ),
}

DEFAULT_ANNOTATIONS: tuple[str, ...] = (
    "{flow_count} abnormal flows from {src}; {agree} of 6 models agree.",
    "Marked deviation from baseline on {dst} ({flow_count} flows).",
    "Unusual traffic from {src} held for review ({agree}/6 votes).",
)


def annotation(incident: dict[str, Any]) -> str:
    """Return one deterministic editor's margin note per incident."""
    cat = str(incident.get("category", "Generic"))
    templates = ANNOTATION_TEMPLATES.get(cat, DEFAULT_ANNOTATIONS)
    inc_id = int(incident.get("id", 1))
    tmpl = templates[inc_id % len(templates)]
    secs = max(1, int(round(float(incident.get("end", 0)) - float(incident.get("start", 0)))))
    return tmpl.format(
        flow_count=int(incident.get("flow_count", 0)),
        ports=int(incident.get("distinct_dst_ports", 1)),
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
) -> dict[str, str]:
    """Generate the Front Page lead headline and deck from the last 60 seconds."""
    if flagged_last_60s == 0 or not recent_incidents:
        idx = int(now_t // 15) % len(QUIET_HEADLINES)
        return {
            "headline": QUIET_HEADLINES[idx],
            "deck": f"{flows_last_60s:,} flows observed, none flagged.",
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

    if cat == "Reconnaissance" or ports >= 20:
        return {
            "headline": f"Scan under way from {src}",
            "deck": f"{count:,} probes across {ports} ports in {secs} seconds.",
        }

    if cat == "DoS" or (count >= 30 and ports <= 3):
        # Group recent DoS/flood incidents targeting the same destination in the last 60s.
        same_dst = [
            inc
            for inc in recent_incidents
            if str(inc.get("dst_primary", "")) == dst
            and (str(inc.get("category", "")) == "DoS" or int(inc.get("flow_count", 0)) >= 20)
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
        src_label = "1 source" if sources == 1 else f"{sources} sources"
        return {
            "headline": f"Flood building against {dst}",
            "deck": f"{total_flows:,} flows from {src_label} in {span} seconds.",
        }

    return {
        "headline": f"Unusual traffic from {src}",
        "deck": f"{count:,} flows flagged, {agree} of 6 models agree.",
    }
