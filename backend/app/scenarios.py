"""Deterministic Archive replay playlists built solely from the UNSW-NB15 testing split.

Why this exists: Replay traffic must never contain rows the models saw during
training or validation. Because the public CSV omits IP addresses and ports,
this module attaches plausible documentation-range addresses (10.20.0.x and
203.0.113.x) and service-matched ports while keeping ground-truth labels for
Archive evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from ml.download_data import TEST_PATH, load_and_normalise_columns
from ml.features import LCFS_COLUMNS, SERVICE_BY_PORT, collapse_proto, collapse_service

PORT_BY_SERVICE: dict[str, int] = {svc: port for port, svc in SERVICE_BY_PORT.items()}
PORT_BY_SERVICE["dhcp"] = 67

NORMAL_CLIENTS: list[str] = [f"10.20.0.{i}" for i in range(10, 61)]
NORMAL_SERVERS: list[str] = [f"10.20.0.{i}" for i in range(200, 211)]
ATTACKER_POOL: list[str] = [f"203.0.113.{i}" for i in range(10, 241)]


@dataclass(frozen=True)
class ScenarioSpec:
    """Metadata describing an Archive replay scenario."""

    id: str
    name: str
    description: str


SCENARIOS: list[ScenarioSpec] = [
    ScenarioSpec(
        id="quiet",
        name="Quiet Tuesday",
        description="97% normal background flows with 3% scattered attack probes.",
    ),
    ScenarioSpec(
        id="scanner",
        name="Scanner at the Gate",
        description="Normal traffic interrupted by a focused single-source port scan.",
    ),
    ScenarioSpec(
        id="flood",
        name="Flood on the Front Desk",
        description="Normal baseline followed by a three-source DoS surge against one server.",
    ),
    ScenarioSpec(
        id="everything",
        name="Everything at Once",
        description="All nine attack families in natural proportions arranged in bursts.",
    ),
]


def _pick_dport(service: str, rng: np.random.Generator) -> int:
    if service in PORT_BY_SERVICE:
        return PORT_BY_SERVICE[service]
    return int(rng.integers(1024, 65000))


def _attach_synthetic_endpoints(
    df: pd.DataFrame,
    rng: np.random.Generator,
    fixed_attacker_src: str | None = None,
    fixed_victim_dst: str | None = None,
    attacker_pool: list[str] | None = None,
    scan_ports: bool = False,
) -> pd.DataFrame:
    """Attach synthetic documentation-range IPs/ports and preserve LCFS + ground truth."""
    out = pd.DataFrame()
    for col in LCFS_COLUMNS:
        out[col] = df[col].values
    out["proto"] = df["proto"].map(collapse_proto).values
    out["service"] = df["service"].map(collapse_service).values
    out["truth_label"] = df["label"].astype(int).values
    out["truth_category"] = df["attack_cat"].fillna("Normal").astype(str).str.strip().values

    n = len(out)
    pool = attacker_pool or ATTACKER_POOL
    srcs: list[str] = []
    dsts: list[str] = []
    sports: list[int] = []
    dports: list[int] = []

    scan_port_cursor = 100
    for i in range(n):
        is_atk = int(out["truth_label"].iloc[i]) == 1
        svc = str(out["service"].iloc[i])
        if is_atk:
            srcs.append(fixed_attacker_src or pool[int(rng.integers(0, len(pool)))])
            dsts.append(fixed_victim_dst or NORMAL_SERVERS[int(rng.integers(0, len(NORMAL_SERVERS)))])
            if scan_ports:
                # Cycle across hundreds of distinct destination ports to reflect a true scan.
                dports.append(int(scan_port_cursor))
                scan_port_cursor = 100 + ((scan_port_cursor - 99) % 2400)
            else:
                dports.append(_pick_dport(svc, rng))
        else:
            srcs.append(NORMAL_CLIENTS[int(rng.integers(0, len(NORMAL_CLIENTS)))])
            dsts.append(NORMAL_SERVERS[int(rng.integers(0, len(NORMAL_SERVERS)))])
            dports.append(_pick_dport(svc, rng))
        sports.append(int(rng.integers(32768, 61000)))

    out["src"] = srcs
    out["dst"] = dsts
    out["sport"] = sports
    out["dport"] = dports
    return out.reset_index(drop=True)


class ScenarioLibrary:
    """Loads the UNSW-NB15 testing CSV once and materialises deterministic scenario playlists."""

    def __init__(self) -> None:
        raw_test = load_and_normalise_columns(TEST_PATH)
        self.normal_df = raw_test[raw_test["label"] == 0].reset_index(drop=True)
        self.attack_df = raw_test[raw_test["label"] == 1].reset_index(drop=True)
        self.recon_df = raw_test[raw_test["attack_cat"].astype(str).str.strip() == "Reconnaissance"].reset_index(drop=True)
        self.dos_df = raw_test[raw_test["attack_cat"].astype(str).str.strip() == "DoS"].reset_index(drop=True)
        self.all_test_df = raw_test.reset_index(drop=True)
        self._cache: dict[str, pd.DataFrame] = {}

    def list_scenarios(self) -> list[dict[str, Any]]:
        """Return scenario metadata for GET /api/scenarios."""
        return [
            {
                "id": spec.id,
                "name": spec.name,
                "description": spec.description,
                "flow_count": len(self.get_playlist(spec.id)),
            }
            for spec in SCENARIOS
        ]

    def get_playlist(self, scenario_id: str) -> pd.DataFrame:
        """Build and cache a deterministic seeded playlist (~1,600-2,200 flows)."""
        if scenario_id in self._cache:
            return self._cache[scenario_id]

        if scenario_id == "quiet":
            df = self._build_quiet()
        elif scenario_id == "scanner":
            df = self._build_scanner()
        elif scenario_id == "flood":
            df = self._build_flood()
        elif scenario_id == "everything":
            df = self._build_everything()
        else:
            raise ValueError(f"Unknown scenario id: {scenario_id}")

        self._cache[scenario_id] = df
        return df

    def _build_quiet(self) -> pd.DataFrame:
        rng = np.random.default_rng(42)
        total = 1800
        n_atk = int(round(total * 0.03))
        n_norm = total - n_atk
        norm = self.normal_df.sample(n=n_norm, random_state=42)
        atk = self.attack_df.sample(n=n_atk, random_state=42)
        combined = pd.concat([norm, atk], ignore_index=True).sample(frac=1.0, random_state=42).reset_index(drop=True)
        return _attach_synthetic_endpoints(combined, rng)

    def _build_scanner(self) -> pd.DataFrame:
        rng = np.random.default_rng(142)
        # Quiet opening (160 flows ~20s @ 1x, 5s @ 4x, 1.25s @ 16x), then scan burst (~60% recon), then quiet/wave2.
        open_norm = _attach_synthetic_endpoints(self.normal_df.sample(n=160, random_state=101), rng)

        burst_recon = self.recon_df.sample(n=200, random_state=102)
        burst_norm = self.normal_df.sample(n=130, random_state=103)
        burst_mix = pd.concat([burst_recon, burst_norm], ignore_index=True).sample(frac=1.0, random_state=104)
        burst = _attach_synthetic_endpoints(
            burst_mix,
            rng,
            fixed_attacker_src="203.0.113.17",
            fixed_victim_dst="10.20.0.204",
            scan_ports=True,
        )

        # Second smaller scan wave later in the edition so long views stay interesting.
        mid_norm = _attach_synthetic_endpoints(self.normal_df.sample(n=600, random_state=105), rng)
        wave2_mix = pd.concat(
            [self.recon_df.sample(n=140, random_state=106), self.normal_df.sample(n=100, random_state=107)],
            ignore_index=True,
        ).sample(frac=1.0, random_state=108)
        wave2 = _attach_synthetic_endpoints(
            wave2_mix,
            rng,
            fixed_attacker_src="203.0.113.88",
            fixed_victim_dst="10.20.0.202",
            scan_ports=True,
        )
        tail_norm = _attach_synthetic_endpoints(self.normal_df.sample(n=470, random_state=109), rng)
        return pd.concat([open_norm, burst, mid_norm, wave2, tail_norm], ignore_index=True)

    def _build_flood(self) -> pd.DataFrame:
        rng = np.random.default_rng(242)
        flood_attackers = ["203.0.113.41", "203.0.113.42", "203.0.113.43"]
        open_norm = _attach_synthetic_endpoints(self.normal_df.sample(n=120, random_state=201), rng)

        burst_mix = pd.concat(
            [self.dos_df.sample(n=260, random_state=202), self.normal_df.sample(n=90, random_state=203)],
            ignore_index=True,
        ).sample(frac=1.0, random_state=204)
        burst = _attach_synthetic_endpoints(
            burst_mix,
            rng,
            fixed_victim_dst="10.20.0.201",
            attacker_pool=flood_attackers,
        )

        mid_norm = _attach_synthetic_endpoints(self.normal_df.sample(n=650, random_state=205), rng)
        wave2_mix = pd.concat(
            [self.dos_df.sample(n=220, random_state=206), self.normal_df.sample(n=80, random_state=207)],
            ignore_index=True,
        ).sample(frac=1.0, random_state=208)
        wave2 = _attach_synthetic_endpoints(
            wave2_mix,
            rng,
            fixed_victim_dst="10.20.0.201",
            attacker_pool=flood_attackers,
        )
        tail_norm = _attach_synthetic_endpoints(self.normal_df.sample(n=380, random_state=209), rng)
        return pd.concat([open_norm, burst, mid_norm, wave2, tail_norm], ignore_index=True)

    def _build_everything(self) -> pd.DataFrame:
        rng = np.random.default_rng(342)
        # Preserve natural testing-set proportions (~2,200 flows) arranged in calm + burst blocks.
        sample_all = self.all_test_df.sample(n=2200, random_state=301).reset_index(drop=True)
        norm_pool = sample_all[sample_all["label"] == 0]
        atk_pool = sample_all[sample_all["label"] == 1]

        # Interleave calm stretches with multi-category bursts.
        n_norm = len(norm_pool)
        n_atk = len(atk_pool)
        calm_1 = norm_pool.iloc[: n_norm // 4]
        burst_1 = pd.concat([atk_pool.iloc[: n_atk // 3], norm_pool.iloc[n_norm // 4 : n_norm // 3]])
        calm_2 = norm_pool.iloc[n_norm // 3 : (2 * n_norm) // 3]
        burst_2 = pd.concat([atk_pool.iloc[n_atk // 3 : (2 * n_atk) // 3], norm_pool.iloc[(2 * n_norm) // 3 : (3 * n_norm) // 4]])
        burst_3 = pd.concat([atk_pool.iloc[(2 * n_atk) // 3 :], norm_pool.iloc[(3 * n_norm) // 4 :]])

        blocks = [
            calm_1.sample(frac=1.0, random_state=302),
            burst_1.sample(frac=1.0, random_state=303),
            calm_2.sample(frac=1.0, random_state=304),
            burst_2.sample(frac=1.0, random_state=305),
            burst_3.sample(frac=1.0, random_state=306),
        ]
        ordered = pd.concat(blocks, ignore_index=True)
        return _attach_synthetic_endpoints(ordered, rng)
