"""Authorized RFC1918 HTTP throughput test for verifying WIREDESK rate telemetry."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import http.client
import ipaddress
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


def _single_get(ip: str, port: int) -> bool:
    conn = http.client.HTTPConnection(ip, port, timeout=1.0)
    try:
        conn.request("GET", "/", headers={"Connection": "close"})
        resp = conn.getresponse()
        resp.read()
        return True
    except OSError:
        return False
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Send 400 paced HTTP GET requests over 10 s to an RFC1918 test server."
    )
    parser.add_argument("target_ip", help="Explicit RFC1918 private IPv4 address (10.x, 172.16-31.x, 192.168.x).")
    parser.add_argument("port", type=int, help="Target TCP port (1-65535).")
    args = parser.parse_args()

    target_ip = validate_rfc1918_ipv4(args.target_ip)
    if not (1 <= args.port <= 65535):
        raise SystemExit("Port must be between 1 and 65535.")

    print(
        f"WARNING: About to send 400 HTTP GET requests over ~10 s to {target_ip}:{args.port}.\n"
        "Run this diagnostic only on hardware and private networks you own or have explicit permission to test."
    )
    confirm = input("Type YES to proceed: ").strip()
    if confirm != "YES":
        print("Aborted.")
        return 1

    total_requests = 400
    duration_s = 10.0
    interval = duration_s / total_requests

    t0 = time.monotonic()
    futures = []
    with ThreadPoolExecutor(max_workers=16) as pool:
        for idx in range(total_requests):
            target_t = t0 + idx * interval
            sleep_for = target_t - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)
            futures.append(pool.submit(_single_get, target_ip, args.port))
    ok_count = sum(1 for fut in futures if fut.result())
    elapsed = time.monotonic() - t0
    print(
        f"Sent {total_requests} HTTP GET requests to http://{target_ip}:{args.port}/ "
        f"in {elapsed:.2f} s ({ok_count} HTTP responses, {total_requests - ok_count} connection errors)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
