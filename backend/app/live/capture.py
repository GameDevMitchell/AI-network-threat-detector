"""Scapy AsyncSniffer live capture manager with non-blocking worker queue.

Why this exists: Packet callbacks in Scapy run on the sniffer thread, so we push
only lightweight IPv4 PacketEvents onto a thread-safe SimpleQueue and aggregate
flows in a separate worker thread before handing emitted flows to asyncio via
`loop.call_soon_threadsafe`.
"""

from __future__ import annotations

import asyncio
import ipaddress
import queue
import threading
import time
from typing import Any, Callable

from scapy.all import AsyncSniffer, conf, get_if_addr, get_if_list

from backend.app.live.flows import FlowBuilder, PacketEvent, extract_packet_event


def _default_route_iface() -> str:
    """Return the interface carrying the default IPv4 route, or a private fallback."""
    try:
        route_iface = str(conf.route.route("0.0.0.0")[0])
        if route_iface:
            return route_iface
    except Exception:
        pass
    for iface in get_if_list():
        try:
            ip_str = get_if_addr(iface)
            ip_obj = ipaddress.IPv4Address(ip_str)
            if ip_obj.is_private and not ip_obj.is_loopback:
                return iface
        except Exception:
            continue
    return str(conf.iface)


def list_interfaces() -> list[dict[str, Any]]:
    """List usable network interfaces with friendly names, IPv4 addresses, and default flag."""
    default_iface = _default_route_iface()
    out: list[dict[str, Any]] = []
    seen: set[str] = set()

    for iface in get_if_list():
        if iface in seen:
            continue
        seen.add(iface)
        try:
            ipv4 = str(get_if_addr(iface))
        except Exception:
            ipv4 = "0.0.0.0"

        if ipv4 == "0.0.0.0" and iface != default_iface:
            continue

        friendly = iface
        try:
            if_obj = conf.ifaces.get(iface)
            if if_obj is not None:
                desc = getattr(if_obj, "description", "") or getattr(if_obj, "name", "")
                if desc and desc != iface:
                    friendly = f"{iface} ({desc})"
        except Exception:
            pass

        out.append(
            {
                "name": iface,
                "friendly": friendly,
                "ipv4": ipv4,
                "is_default": iface == default_iface,
            }
        )

    out.sort(key=lambda item: (not item["is_default"], item["name"] == "lo", item["name"]))
    return out


class LiveCaptureManager:
    """Manages Scapy AsyncSniffer, packet filtering, and FlowBuilder worker thread."""

    def __init__(self, dashboard_port: int = 8000) -> None:
        self.dashboard_port = int(dashboard_port)
        self.iface: str = _default_route_iface()
        self.running: bool = False
        self.last_error: str | None = None

        self._queue: queue.SimpleQueue[PacketEvent] = queue.SimpleQueue()
        self._sniffer: AsyncSniffer | None = None
        self._worker: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._builder = FlowBuilder()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._on_flows: Callable[[list[dict[str, Any]]], None] | None = None
        self._local_ips: set[str] = {"127.0.0.1"}

    def _refresh_local_ips(self) -> None:
        ips = {"127.0.0.1"}
        try:
            if self.iface:
                ips.add(str(get_if_addr(self.iface)))
        except Exception:
            pass
        self._local_ips = ips

    def _should_ignore(self, ev: PacketEvent) -> bool:
        try:
            dst_ip = ipaddress.IPv4Address(ev.dst_ip)
            src_ip = ipaddress.IPv4Address(ev.src_ip)
        except Exception:
            return True

        if dst_ip.is_multicast or dst_ip.is_unspecified or src_ip.is_unspecified:
            return True
        if ev.dst_ip == "255.255.255.255" or ev.dst_ip.endswith(".255"):
            return True

        # Ignore the dashboard's own HTTP/WebSocket traffic.
        if ev.sport == self.dashboard_port or ev.dport == self.dashboard_port:
            if ev.src_ip in self._local_ips or ev.dst_ip in self._local_ips:
                return True
        return False

    def _on_packet(self, pkt: Any) -> None:
        ev = extract_packet_event(pkt, ts=time.time())
        if ev is None or self._should_ignore(ev):
            return
        self._queue.put(ev)

    def _worker_loop(self) -> None:
        last_expire = time.monotonic()
        while not self._stop_event.is_set():
            if self._sniffer is not None:
                sniffer_exc = getattr(self._sniffer, "exception", None)
                if sniffer_exc is not None:
                    reason = str(sniffer_exc) or type(sniffer_exc).__name__
                    self.last_error = f"Live wire unavailable: {reason}. Switch to Archive."
                    self.running = False
                    break

            emitted: list[dict[str, Any]] = []
            processed = 0
            while processed < 512:
                try:
                    ev = self._queue.get_nowait()
                except queue.Empty:
                    break
                emitted.extend(self._builder.ingest_packet(ev))
                processed += 1

            now_mono = time.monotonic()
            if now_mono - last_expire >= 1.0:
                last_expire = now_mono
                emitted.extend(self._builder.expire_flows(time.time()))

            if emitted and self._loop is not None and self._on_flows is not None:
                try:
                    self._loop.call_soon_threadsafe(self._on_flows, emitted)
                except RuntimeError:
                    break

            if processed == 0:
                time.sleep(0.05)

        remaining = self._builder.flush_all()
        if remaining and self._loop is not None and self._on_flows is not None:
            try:
                self._loop.call_soon_threadsafe(self._on_flows, remaining)
            except RuntimeError:
                pass

    def start(
        self,
        loop: asyncio.AbstractEventLoop,
        on_flows: Callable[[list[dict[str, Any]]], None],
        iface: str | None = None,
    ) -> tuple[bool, str | None]:
        """Start AsyncSniffer and flow worker; return (ok, error_message)."""
        self.stop()
        self.iface = iface or _default_route_iface()
        self._refresh_local_ips()
        self._builder = FlowBuilder()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

        self._loop = loop
        self._on_flows = on_flows
        self._stop_event.clear()

        try:
            sniffer = AsyncSniffer(
                iface=self.iface,
                store=False,
                filter="ip",
                prn=self._on_packet,
            )
            sniffer.start()
            # Scapy opens the raw socket inside the background sniffer thread;
            # wait briefly so immediate PermissionError / interface failures surface here.
            deadline = time.monotonic() + 0.25
            while time.monotonic() < deadline:
                exc = getattr(sniffer, "exception", None)
                if exc is not None:
                    raise exc
                thread = getattr(sniffer, "thread", None)
                if thread is not None and not thread.is_alive():
                    break
                time.sleep(0.03)
            exc = getattr(sniffer, "exception", None)
            if exc is not None:
                raise exc
        except Exception as exc:
            self.running = False
            self._sniffer = None
            reason = str(exc) or type(exc).__name__
            self.last_error = f"Live wire unavailable: {reason}. Switch to Archive."
            return False, self.last_error

        self._sniffer = sniffer
        self._worker = threading.Thread(target=self._worker_loop, name="wiredesk-live-flows", daemon=True)
        self._worker.start()
        self.running = True
        self.last_error = None
        return True, None

    def stop(self) -> None:
        """Stop sniffer and worker thread cleanly."""
        self.running = False
        if self._sniffer is not None:
            try:
                self._sniffer.stop()
            except Exception:
                pass
            self._sniffer = None
        self._stop_event.set()
        if self._worker is not None and self._worker.is_alive():
            self._worker.join(timeout=2.0)
        self._worker = None
