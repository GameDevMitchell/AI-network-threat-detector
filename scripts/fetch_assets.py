"""Download and validate offline frontend vendor libraries and fonts.

Why this exists: WIREDESK must run completely offline during demonstrations.
This script fetches pinned D3 v7.9.0 and variable WOFF2 fonts from jsDelivr
into frontend/vendor/ and frontend/fonts/, checking file sizes and WOFF2 magic
headers so missing or corrupted downloads are caught immediately.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import NamedTuple

import requests

REPO_ROOT = Path(__file__).resolve().parents[1]
VENDOR_DIR = REPO_ROOT / "frontend" / "vendor"
FONTS_DIR = REPO_ROOT / "frontend" / "fonts"


class AssetSpec(NamedTuple):
    """Definition of a vendored frontend asset and its validation constraints."""

    dest: Path
    url: str
    kind: str  # "js" or "woff2"
    min_bytes: int


ASSETS: list[AssetSpec] = [
    AssetSpec(
        dest=VENDOR_DIR / "d3.min.js",
        url="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js",
        kind="js",
        min_bytes=100_000,
    ),
    AssetSpec(
        dest=FONTS_DIR / "fraunces-latin-full-normal.woff2",
        url="https://cdn.jsdelivr.net/fontsource/fonts/fraunces:vf@latest/latin-full-normal.woff2",
        kind="woff2",
        min_bytes=10_240,
    ),
    AssetSpec(
        dest=FONTS_DIR / "newsreader-latin-opsz-normal.woff2",
        url="https://cdn.jsdelivr.net/fontsource/fonts/newsreader:vf@latest/latin-opsz-normal.woff2",
        kind="woff2",
        min_bytes=10_240,
    ),
    AssetSpec(
        dest=FONTS_DIR / "newsreader-latin-opsz-italic.woff2",
        url="https://cdn.jsdelivr.net/fontsource/fonts/newsreader:vf@latest/latin-opsz-italic.woff2",
        kind="woff2",
        min_bytes=10_240,
    ),
    AssetSpec(
        dest=FONTS_DIR / "jetbrains-mono-latin-wght-normal.woff2",
        url="https://cdn.jsdelivr.net/fontsource/fonts/jetbrains-mono:vf@latest/latin-wght-normal.woff2",
        kind="woff2",
        min_bytes=10_240,
    ),
]


def validate_asset(asset: AssetSpec) -> tuple[bool, int, str]:
    """Return (is_ok, size_bytes, detail) for an already-downloaded asset."""
    if not asset.dest.exists():
        return False, 0, "missing"
    data = asset.dest.read_bytes()
    size = len(data)
    if size <= asset.min_bytes:
        return False, size, f"too small (<= {asset.min_bytes})"
    if asset.kind == "woff2":
        if data[:4] != b"wOF2":
            return False, size, f"bad magic {data[:4]!r}"
        return True, size, "wOF2"
    if asset.kind == "js":
        if b"7.9.0" not in data and b"d3" not in data:
            return False, size, "unexpected JS content"
        return True, size, "d3@7.9.0"
    return True, size, "ok"


def fetch_all() -> int:
    """Download all assets if absent or invalid, then print a verification table."""
    VENDOR_DIR.mkdir(parents=True, exist_ok=True)
    FONTS_DIR.mkdir(parents=True, exist_ok=True)

    rows: list[tuple[str, int, str, str]] = []
    all_ok = True

    for asset in ASSETS:
        rel = asset.dest.relative_to(REPO_ROOT).as_posix()
        ok, size, detail = validate_asset(asset)
        if not ok:
            try:
                resp = requests.get(asset.url, timeout=30)
                resp.raise_for_status()
                asset.dest.write_bytes(resp.content)
            except requests.RequestException as exc:
                all_ok = False
                rows.append((rel, 0, "fail", f"download error: {exc}"))
                continue
            ok, size, detail = validate_asset(asset)

        status = "ok" if ok else "fail"
        if not ok:
            all_ok = False
        rows.append((rel, size, status, detail))

    print(f"{'FILE':<52} {'SIZE (B)':>10}  {'STATUS':<6}  DETAIL")
    print("-" * 82)
    for rel, size, status, detail in rows:
        print(f"{rel:<52} {size:>10}  {status:<6}  {detail}")

    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(fetch_all())
