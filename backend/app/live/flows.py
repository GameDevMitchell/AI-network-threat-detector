"""Live packet-to-flow builder computing the exact 26 LCFS features.

Why this exists: Live mode must emit the exact same feature semantics and units
as the UNSW-NB15 dataset (Phase 2.2) so `flows_to_matrix()` behaves identically
for calibration, local baselines, and advisory lab models.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

from ml.features import collapse_proto, port_to_service


@dataclass(frozen=True)
class PacketEvent:
    """Lightweight IPv4 packet summary pushed from the sniffer thread."""

    ts: float
    proto: str
    src_ip: str
    dst_ip: str
    sport: int
    dport: int
    ip_len: int
    ttl: int
    win: int
    tcp_flags: str = ""


@dataclass
class ActiveFlow:
    """Mutable bidirectional conversation state between two (ip, port) endpoints."""

    key: tuple[Any, ...]
    proto: str
    src: str
    dst: str
    sport: int
    dport: int
    first_ts: float
    last_ts: float

    spkts: int = 0
    dpkts: int = 0
    sbytes: int = 0
    dbytes: int = 0
    sttl: int = 0
    dttl: int = 0
    swin: int = 0
    dwin: int = 0

    s_last_ts: float | None = None
    d_last_ts: float | None = None
    s_iat_sum_ms: float = 0.0
    d_iat_sum_ms: float = 0.0
    s_iat_cnt: int = 0
    d_iat_cnt: int = 0

    syn_ts: float | None = None
    synack_ts: float | None = None
    ack_ts: float | None = None

    fin_s: bool = False
    fin_d: bool = False
    rst_s: bool = False
    rst_d: bool = False
    closed_at: float | None = None

    # Extra counters needed when rolling active flows at 15 s
    _window_set_s: bool = False
    _window_set_d: bool = False
    history_meta: dict[str, Any] = field(default_factory=dict)


def extract_packet_event(pkt: Any, ts: float | None = None) -> PacketEvent | None:
    """Convert a Scapy packet into a PacketEvent (or None if non-IPv4)."""
    from scapy.layers.inet import ICMP, IP, TCP, UDP

    if not pkt.haslayer(IP):
        return None
    ip = pkt[IP]
    pkt_ts = float(ts if ts is not None else getattr(pkt, "time", 0.0))
    ip_len = int(getattr(ip, "len", None) or len(bytes(ip)))
    ttl = int(getattr(ip, "ttl", 0) or 0)

    if pkt.haslayer(TCP):
        tcp = pkt[TCP]
        return PacketEvent(
            ts=pkt_ts,
            proto="tcp",
            src_ip=str(ip.src),
            dst_ip=str(ip.dst),
            sport=int(tcp.sport),
            dport=int(tcp.dport),
            ip_len=ip_len,
            ttl=ttl,
            win=int(getattr(tcp, "window", 0) or 0),
            tcp_flags=str(tcp.flags),
        )
    if pkt.haslayer(UDP):
        udp = pkt[UDP]
        return PacketEvent(
            ts=pkt_ts,
            proto="udp",
            src_ip=str(ip.src),
            dst_ip=str(ip.dst),
            sport=int(udp.sport),
            dport=int(udp.dport),
            ip_len=ip_len,
            ttl=ttl,
            win=0,
            tcp_flags="",
        )
    if pkt.haslayer(ICMP):
        return PacketEvent(
            ts=pkt_ts,
            proto="icmp",
            src_ip=str(ip.src),
            dst_ip=str(ip.dst),
            sport=0,
            dport=0,
            ip_len=ip_len,
            ttl=ttl,
            win=0,
            tcp_flags="",
        )
    return PacketEvent(
        ts=pkt_ts,
        proto="other",
        src_ip=str(ip.src),
        dst_ip=str(ip.dst),
        sport=0,
        dport=0,
        ip_len=ip_len,
        ttl=ttl,
        win=0,
        tcp_flags="",
    )


class FlowBuilder:
    """Aggregates raw packets into bidirectional flows and computes LCFS features."""

    def __init__(
        self,
        idle_timeout_s: float = 5.0,
        active_timeout_s: float = 15.0,
        close_linger_s: float = 1.0,
    ) -> None:
        self.idle_timeout_s = idle_timeout_s
        self.active_timeout_s = active_timeout_s
        self.close_linger_s = close_linger_s
        self.active: dict[tuple[Any, ...], ActiveFlow] = {}
        # Last 100 emitted flows (used to compute the five ct_* features at emission time).
        self.recent_history: deque[dict[str, Any]] = deque(maxlen=100)

    @staticmethod
    def make_key(proto: str, src_ip: str, sport: int, dst_ip: str, dport: int) -> tuple[Any, ...]:
        """Order-independent bidirectional flow key."""
        ep_a = (src_ip, int(sport))
        ep_b = (dst_ip, int(dport))
        if ep_a <= ep_b:
            return (collapse_proto(proto), ep_a, ep_b)
        return (collapse_proto(proto), ep_b, ep_a)

    def ingest_packet(self, ev: PacketEvent) -> list[dict[str, Any]]:
        """Update active flows with one packet and return any flows ready for emission."""
        emitted: list[dict[str, Any]] = []
        key = self.make_key(ev.proto, ev.src_ip, ev.sport, ev.dst_ip, ev.dport)
        flow = self.active.get(key)

        # If an existing flow already crossed the 15s active window, emit it and start fresh.
        if flow is not None and (ev.ts - flow.first_ts) >= self.active_timeout_s:
            emitted.append(self._emit_flow(key, flow))
            flow = None

        if flow is None:
            flow = ActiveFlow(
                key=key,
                proto=collapse_proto(ev.proto),
                src=ev.src_ip,
                dst=ev.dst_ip,
                sport=int(ev.sport),
                dport=int(ev.dport),
                first_ts=ev.ts,
                last_ts=ev.ts,
            )
            self.active[key] = flow

        flow.last_ts = max(flow.last_ts, ev.ts)
        is_forward = ev.src_ip == flow.src and int(ev.sport) == flow.sport

        if is_forward:
            if flow.spkts == 0:
                flow.sttl = int(ev.ttl)
            if flow.proto == "tcp" and not flow._window_set_s:
                flow.swin = int(ev.win)
                flow._window_set_s = True
            if flow.s_last_ts is not None:
                flow.s_iat_sum_ms += max(0.0, (ev.ts - flow.s_last_ts) * 1000.0)
                flow.s_iat_cnt += 1
            flow.s_last_ts = ev.ts
            flow.spkts += 1
            flow.sbytes += int(ev.ip_len)
        else:
            if flow.dpkts == 0:
                flow.dttl = int(ev.ttl)
            if flow.proto == "tcp" and not flow._window_set_d:
                flow.dwin = int(ev.win)
                flow._window_set_d = True
            if flow.d_last_ts is not None:
                flow.d_iat_sum_ms += max(0.0, (ev.ts - flow.d_last_ts) * 1000.0)
                flow.d_iat_cnt += 1
            flow.d_last_ts = ev.ts
            flow.dpkts += 1
            flow.dbytes += int(ev.ip_len)

        if flow.proto == "tcp" and ev.tcp_flags:
            flags = ev.tcp_flags
            has_s = "S" in flags
            has_a = "A" in flags
            has_f = "F" in flags
            has_r = "R" in flags

            if is_forward and has_s and not has_a and flow.syn_ts is None:
                flow.syn_ts = ev.ts
            elif (not is_forward) and has_s and has_a and flow.syn_ts is not None and flow.synack_ts is None:
                flow.synack_ts = ev.ts
            elif is_forward and has_a and not has_s and flow.synack_ts is not None and flow.ack_ts is None:
                flow.ack_ts = ev.ts

            if has_f:
                if is_forward:
                    flow.fin_s = True
                else:
                    flow.fin_d = True
            if has_r:
                if is_forward:
                    flow.rst_s = True
                else:
                    flow.rst_d = True

            both_closed = (flow.fin_s or flow.rst_s) and (flow.fin_d or flow.rst_d)
            if both_closed and flow.closed_at is None:
                flow.closed_at = ev.ts

        return emitted

    def ingest_scapy_packet(self, pkt: Any, ts: float | None = None) -> list[dict[str, Any]]:
        """Extract PacketEvent from a Scapy packet and ingest it."""
        ev = extract_packet_event(pkt, ts=ts)
        if ev is None:
            return []
        return self.ingest_packet(ev)

    def expire_flows(self, now_ts: float) -> list[dict[str, Any]]:
        """Emit flows that exceeded idle, active, or post-close linger timeouts."""
        to_emit: list[tuple[Any, ...]] = []
        for key, flow in self.active.items():
            if (now_ts - flow.last_ts) >= self.idle_timeout_s:
                to_emit.append(key)
            elif (now_ts - flow.first_ts) >= self.active_timeout_s:
                to_emit.append(key)
            elif flow.closed_at is not None and (now_ts - flow.closed_at) >= self.close_linger_s:
                to_emit.append(key)
        return [self._emit_flow(key, self.active[key]) for key in to_emit]

    def flush_all(self) -> list[dict[str, Any]]:
        """Emit every remaining active flow (used on shutdown or test teardown)."""
        keys = list(self.active.keys())
        return [self._emit_flow(key, self.active[key]) for key in keys]

    def _emit_flow(self, key: tuple[Any, ...], flow: ActiveFlow) -> dict[str, Any]:
        self.active.pop(key, None)

        dur = max(0.0, float(flow.last_ts - flow.first_ts))
        total_pkts = flow.spkts + flow.dpkts
        rate = float(total_pkts - 1) / dur if dur > 0.0 and total_pkts > 1 else 0.0
        sload = float(flow.sbytes * 8.0) / dur if dur > 0.0 else 0.0
        dload = float(flow.dbytes * 8.0) / dur if dur > 0.0 else 0.0
        sinpkt = float(flow.s_iat_sum_ms / flow.s_iat_cnt) if flow.s_iat_cnt > 0 else 0.0
        dinpkt = float(flow.d_iat_sum_ms / flow.d_iat_cnt) if flow.d_iat_cnt > 0 else 0.0
        smean = float(flow.sbytes / flow.spkts) if flow.spkts > 0 else 0.0
        dmean = float(flow.dbytes / flow.dpkts) if flow.dpkts > 0 else 0.0

        if flow.proto == "tcp" and flow.syn_ts is not None and flow.synack_ts is not None and flow.ack_ts is not None:
            synack = max(0.0, float(flow.synack_ts - flow.syn_ts))
            ackdat = max(0.0, float(flow.ack_ts - flow.synack_ts))
            tcprtt = synack + ackdat
        else:
            synack = 0.0
            ackdat = 0.0
            tcprtt = 0.0

        service = port_to_service(flow.dport) if flow.proto in ("tcp", "udp") else "-"
        meta = {
            "src": flow.src,
            "dst": flow.dst,
            "sport": flow.sport,
            "dport": flow.dport,
            "service": service,
        }
        self.recent_history.append(meta)

        ct_srv_src = sum(1 for h in self.recent_history if h["service"] == service and h["src"] == flow.src)
        ct_dst_ltm = sum(1 for h in self.recent_history if h["dst"] == flow.dst)
        ct_src_dport_ltm = sum(1 for h in self.recent_history if h["src"] == flow.src and h["dport"] == flow.dport)
        ct_dst_sport_ltm = sum(1 for h in self.recent_history if h["dst"] == flow.dst and h["sport"] == flow.sport)
        ct_dst_src_ltm = sum(1 for h in self.recent_history if h["src"] == flow.src and h["dst"] == flow.dst)

        return {
            "t": float(flow.last_ts),
            "src": flow.src,
            "dst": flow.dst,
            "sport": int(flow.sport),
            "dport": int(flow.dport),
            "proto": flow.proto,
            "service": service,
            "dur": dur,
            "spkts": int(flow.spkts),
            "dpkts": int(flow.dpkts),
            "sbytes": int(flow.sbytes),
            "dbytes": int(flow.dbytes),
            "rate": rate,
            "sttl": int(flow.sttl),
            "dttl": int(flow.dttl),
            "sload": sload,
            "dload": dload,
            "sinpkt": sinpkt,
            "dinpkt": dinpkt,
            "swin": int(flow.swin),
            "dwin": int(flow.dwin),
            "tcprtt": tcprtt,
            "synack": synack,
            "ackdat": ackdat,
            "smean": smean,
            "dmean": dmean,
            "ct_srv_src": int(ct_srv_src),
            "ct_dst_ltm": int(ct_dst_ltm),
            "ct_src_dport_ltm": int(ct_src_dport_ltm),
            "ct_dst_sport_ltm": int(ct_dst_sport_ltm),
            "ct_dst_src_ltm": int(ct_dst_src_ltm),
        }
