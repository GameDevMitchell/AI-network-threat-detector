"""Authorized RFC1918 connectivity check for verifying WIREDESK multi-port telemetry."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import ipaddress
import socket
import time


def validate_rfc1918_ipv4(raw_target: str) -> str:
    """Ensure target is an explicit RFC1918 IPv4 address (no hostnames or public/loopback IPs)."""
    try:
        addr = ipaddress.IPv4Address(raw_target.strip())
    except ValueError as exc:
        raise SystemExit(
            f"Refused target '{raw_target}': provide an explicit RFC1918 IPv4 address (no hostnames)."
        ) from exc

    if addr.is_loopback or addr.is_multicast or addr.is_unspecified or addr.is_link_local:
        raise SystemExit(
            f"Refused target '{raw_target}': must be an RFC1918 private IPv4 address (10.x, 172.16-31.x, 192.168.x)."
        )

    b0, b1 = addr.packed[0], addr.packed[1]
    in_rfc1918 = b0 == 10 or (b0 == 172 and 16 <= b1 <= 31) or (b0 == 192 and b1 == 168)
    if not in_rfc1918:
        raise SystemExit(
            f"Refused target '{raw_target}': only RFC1918 private IPv4 addresses are permitted."
        )
    return str(addr)


def _check_port(ip: str, port: int, timeout_s: float = 0.08) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(timeout_s)
    try:
        return sock.connect_ex((ip, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate multi-port TCP connect telemetry (ports 1-1500) on a local RFC1918 test host."
    )
    parser.add_argument("target_ip", help="Explicit RFC1918 private IPv4 address (10.x, 172.16-31.x, 192.168.x).")
    args = parser.parse_args()

    target_ip = validate_rfc1918_ipv4(args.target_ip)
    print(
        f"WARNING: About to open sequential TCP connections to ports 1-1500 on private host {target_ip}.\n"
        "Run this diagnostic only on hardware and private networks you own or have explicit permission to test."
    )
    confirm = input("Type YES to proceed: ").strip()
    if confirm != "YES":
        print("Aborted.")
        return 1

    t0 = time.monotonic()
    ports = range(1, 1501)
    with ThreadPoolExecutor(max_workers=64) as pool:
        results = list(pool.map(lambda p: _check_port(target_ip, p), ports))
    elapsed = time.monotonic() - t0
    open_count = sum(1 for ok in results if ok)
    print(
        f"Checked 1,500 TCP ports on {target_ip} in {elapsed:.2f} s "
        f"({open_count} reachable, {1500 - open_count} closed/timed out)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
