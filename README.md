# WIREDESK

**An AI network-threat detector with a front page instead of a dashboard.**  
Graduation Project 1 · AI-Based Cybersecurity Threat Detection · Near East University

WIREDESK replaces cluttered dark dashboards with an editorial broadsheet that reads flow traffic like a live newsroom wire. Six machine-learning detectors run side by side over a single live-compatible feature set, group alerts into per-source incidents, explain why each incident was flagged relative to normal behaviour, and adapt to real local networks via baseline calibration.

---

## Features

- **Editorial Front Page (`#/front`)**: live flow ticker, plain-English dynamic headline, 15-minute interactive `d3@7.9.0` stream chart with non-overlapping margin notes, source-grouped Dispatch cards with rotated severity stamps, 6-model Desk sparklines, Top Talkers, and a slide-over Dispatch drawer with dumbbell feature-deviation charts.
- **Model Review (`#/review`)**: reproducible leaderboard sorted across Precision, Recall, F1, FPR, and AUC; ROC & Precision–Recall curves with 5% validation-FPR operating circles; 3×2 confusion matrices; per-category recall heatmap; k-of-6 voting curves; and an honest findings statement.
- **Methods & Limitations (`#/methods`)**: inline SVG architecture diagram, complete 26-feature live-compatible schema, excluded leakage columns, model summaries, `requirements.txt` versions, and eight explicit scope limitations.
- **Archive & Live Wire Modes**: deterministic playback from the held-out UNSW-NB15 testing split (`Quiet Tuesday`, `Scanner at the Gate`, `Flood on the Front Desk`, `Everything at Once`) plus optional Scapy packet capture (`Local Isolation Forest` + `Local Autoencoder` baseline calibration with the six UNSW-trained models shown as advisory `LAB` voters).
- **100% Offline Runtime & Print Broadsheet**: vendored D3 and self-hosted variable WOFF2 fonts (`Fraunces`, `Newsreader`, `JetBrains Mono`) with zero external runtime calls, `P` presentation mode, and a one-page black-and-white `@media print` edition.

---

## Setup (Fresh Clone)

Requires **Python 3.12+**.

```bash
git clone https://github.com/GameDevMitchell/AI-network-threat-detector.git
cd AI-network-threat-detector

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu
```

Download the UNSW-NB15 CSV splits into `data/raw/` (gitignored) and verify vendored offline assets:

```bash
python -m ml.download_data
python scripts/fetch_assets.py
```

*(Optional — trained artefacts under `ml/artefacts/` are tracked in the repository; run this to reproduce all artefacts and `results.json` from scratch using seed `42`):*

```bash
python -m ml.train
```

---

## Verify & Run

Run the pre-demonstration checklist and automated tests:

```bash
python scripts/preflight.py
pytest -v
```

Launch the server on `http://127.0.0.1:8000` and open the Front Page automatically:

```bash
python run.py
```

Keyboard shortcuts in the UI: `Space` (play/pause), `P` (presentation mode), `Esc` (close Dispatch drawer), `1` / `2` / `3` (Front Page / Model Review / Methods).

---

## 6-Minute Demonstration Script

1. **0:00 — Problem & Framing (`#/methods`)**: Explain alert fatigue in signature-only tools and introduce the 26-feature live-compatible feature set (LCFS) shared across all six detectors.
2. **0:40 — Calm Wire (`#/front`, `Quiet Tuesday` @ `4×`)**: Show the live wire ticker, headline, tabular numerals, and six models agreeing on baseline traffic.
3. **1:30 — Focused Scan (`Scanner at the Gate`)**: Point out the headline transition to *"Scan under way from …"*, red anomaly spike, and automated margin annotation.
4. **2:15 — Dispatch Inspection**: Click a Dispatch card to open the slide-over drawer showing `"WHY IT WAS FLAGGED"` z-deviations, `"HOW EACH MODEL VOTED"`, sample flows, and Archive ground truth.
5. **3:00 — Fair Model Comparison (`#/review`)**: Compare all six algorithms at a common 5% validation-FPR operating point, noting supervised accuracy versus unsupervised recall across attack families.
6. **4:00 — Live Wire & Limitations (`#/methods`)**: Switch to Live wire (`Learn this network (90 s)` on a privileged interface), run safe local RFC 1918 checks if applicable, and finish with the eight honest limitations.

---

## Live Wire Mode & Safe Diagnostics

Live capture uses Scapy's `AsyncSniffer` and requires raw-socket privileges (`CAP_NET_RAW` / `sudo` on Linux, Administrator + Npcap in WinPcap API-compatible mode on Windows, or `/dev/bpf*` on macOS). When privileges are unavailable, WIREDESK surfaces a non-fatal status banner and stays ready in Archive mode.

- **20-second unit parity check** (compares live `FlowBuilder` medians & 90th percentiles against UNSW-NB15 medians for all 24 numeric features):
  ```bash
  sudo .venv/bin/python scripts/check_capture.py
  ```
- **Guarded RFC 1918 telemetry helpers** (strictly reject hostnames, loopback, and public IPs; require interactive `YES`; run from a second device on the same LAN):
  ```bash
  python scripts/simulate_scan.py 192.168.1.50
  python scripts/simulate_burst.py 192.168.1.50 8080
  ```

---

## How the Models Were Evaluated

- **Partition & Leakage Control**: UNSW-NB15 official training CSV (`175,341` flows: `31.94%` normal, `68.06%` attack) split stratified 85/15 (`149,039` train / `26,302` validation, seed `42`). All 19 dataset ID, target, Argus-state, and lab-sequence columns (`id`, `label`, `attack_cat`, `state`, `stcpb`, `dtcpb`, `sloss`, `dloss`, `sjit`, `djit`, etc.) are excluded prior to `build_preprocessor()`.
- **Common Calibration**: The scikit-learn `ColumnTransformer` (`log1p` + `StandardScaler` + `OneHotEncoder` → 41 features) is fitted solely on the 85% training split. Every detector's binary threshold is calibrated strictly on the 15% validation-normal slice at a 5% false-positive rate allowance. The held-out testing CSV (`82,332` flows) is touched once for final numbers and Archive replay.

| Detector | Family | Accuracy | Precision | Recall | F1 | FPR | ROC AUC |
|---|---|---:|---:|---:|---:|---:|---:|
| **MLP Neural Network** | Deep (supervised) | 0.9181 | 0.8853 | 0.9779 | **0.9293** | 0.1552 | 0.9868 |
| Histogram Gradient Boosting | Classical (supervised) | 0.9037 | 0.8632 | 0.9805 | 0.9181 | 0.1904 | 0.9868 |
| Random Forest | Classical (supervised) | 0.9038 | 0.8670 | 0.9748 | 0.9178 | 0.1832 | 0.9849 |
| Logistic Regression | Classical (supervised) | 0.8858 | 0.8902 | 0.9042 | 0.8971 | 0.1366 | 0.9638 |
| Autoencoder | Deep (unsupervised) | 0.8429 | 0.9096 | 0.7935 | 0.8476 | 0.0966 | 0.9083 |
| Isolation Forest | Classical (unsupervised) | 0.7561 | 0.9072 | 0.6206 | 0.7370 | 0.0778 | 0.8693 |

---

## File Layout

```text
wiredesk/
├── run.py                          # Single-command launcher (127.0.0.1:8000)
├── requirements.txt                # Pinned Python dependencies
├── pytest.ini                      # Pytest testpath config
├── backend/app/
│   ├── main.py                     # FastAPI REST endpoints, /ws stream, static UI
│   ├── replay.py                   # 250 ms Archive / Live orchestrator
│   ├── scenarios.py                # Deterministic seeded Archive scenarios (test split only)
│   ├── scoring.py                  # Vectorised 6-model scoring + z-deviation explanations
│   ├── state.py                    # Bounded ring buffers & 10 s source incident ledger
│   ├── headlines.py                # Rule-based editorial headlines & marginalia
│   └── live/
│       ├── capture.py              # Scapy AsyncSniffer & interface discovery
│       ├── flows.py                # PacketEvent -> 26 LCFS bidirectional flow builder
│       └── calibrate.py            # Local 80/20 baseline Isolation Forest & Autoencoder
├── frontend/
│   ├── index.html                  # Editorial broadsheet shell & Editor's Desk
│   ├── css/{tokens,base,frontpage,review}.css
│   ├── fonts/                      # Offline WOFF2 Fraunces, Newsreader, JetBrains Mono
│   ├── vendor/d3.min.js            # Offline D3 v7.9.0
│   └── js/{main,store,ws}.js       # Router, state store, WebSocket client, Drawer
│       ├── charts/{wireChart,sparklines,dumbbell}.js
│       └── views/{frontpage,review,methods}.js
├── ml/
│   ├── download_data.py            # Hugging Face UNSW-NB15 downloader & verifier
│   ├── features.py                 # LCFS definitions, preprocessor, leakage audit
│   ├── models.py                   # PyTorch MLPNet & AutoencoderNet
│   ├── evaluate.py                 # 5% FPR threshold calibration & metrics export
│   ├── train.py                    # Reproducible training entrypoint (seed 42)
│   └── artefacts/                  # Saved models, preprocessor, normal baseline, results.json
├── scripts/
│   ├── fetch_assets.py             # Offline D3 & font downloader/validator
│   ├── preflight.py                # Pre-demo readiness checklist
│   ├── soak_test.py                # 10-minute 16x soak test harness
│   ├── ws_smoke.py                 # 30-second WebSocket stream check
│   ├── check_capture.py            # 20-second live capture LCFS parity table
│   ├── simulate_scan.py            # Guarded RFC 1918 TCP connect test
│   └── simulate_burst.py           # Guarded RFC 1918 400-GET HTTP burst test
└── tests/
    ├── test_features.py            # LCFS matrix shape & leakage audit tests
    ├── test_flows.py               # Scapy packet-to-flow feature & ct_* tests
    ├── test_incidents.py           # Source grouping, <100 ms latency & API contract tests
    ├── test_live_pipeline.py       # Pre-calibration, local scan detection, severity & guardrails
    ├── test_results.py             # results.json schema & determinism checks
    └── test_review_consistency.py  # DOM / results.json consistency checks
```

---

## Credits & Dataset Citation

WIREDESK uses the **UNSW-NB15** network intrusion dataset created by the Cyber Range Lab of the Australian Centre for Cyber Security (ACCS) ([dataset page](https://research.unsw.edu.au/projects/unsw-nb15-dataset)). Free use is granted for academic research purposes; commercial use requires author permission. As requested by the dataset authors:

- Moustafa, Nour, and Jill Slay. *"UNSW-NB15: a comprehensive data set for network intrusion detection systems (UNSW-NB15 network data set)."* Military Communications and Information Systems Conference (MilCIS), IEEE, 2015. DOI: `10.1109/MilCIS.2015.7348942`.
- Moustafa, Nour, and Jill Slay. *"The evaluation of Network Anomaly Detection Systems: Statistical analysis of the UNSW-NB15 data set and the comparison with the KDD99 data set."* Information Security Journal: A Global Perspective, 2016.
