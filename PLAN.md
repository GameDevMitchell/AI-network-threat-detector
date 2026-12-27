# WIREDESK — Build Plan

**An AI network-threat detector with a front page instead of a dashboard.**
Graduation Project 1 · AI-Based Cybersecurity Threat Detection · Near East University

This file is the single source of truth for building the project. It is written for an AI coding agent (Google Antigravity) and for the humans who will present it. Read all of it before writing any code.

---

## 0. How to use this file (human instructions)

1. Create an empty folder called `wiredesk`. Save this file inside it as `PLAN.md`.
2. Install: **Python 3.11 or 3.12**, **Git**. For Live mode on Windows also install **Npcap** from npcap.com and tick *"Install Npcap in WinPcap API-compatible Mode"*, then reboot. Live mode also needs the terminal run **as Administrator** (on Linux/macOS: `sudo`).
3. Open the folder in Antigravity. Use Planning mode if it is available. Paste this kickoff prompt:

> Read PLAN.md completely before doing anything. Then write an implementation plan that follows its phases in order. Work on ONE phase at a time. At the end of each phase: run that phase's VERIFY steps, show me the real output, make a git commit, and append a short entry to PROGRESS.md. Do not skip ahead and do not invent results. Only ask me a question if you are truly blocked, and then ask all blockers in one message.

4. Phases 0–6 produce a complete, presentable project (Archive replay mode). Phase 7 (Live capture) is a stretch goal. **Do not start Phase 7 until Phases 0–6 are verified.** If time runs short, present Archive mode and say honestly that live capture is future work.

---

## 1. The project in one paragraph (context for the agent)

WIREDESK watches network traffic and flags abnormal behaviour using machine learning. Six detection models (classical ML and deep learning, supervised and unsupervised) are trained on the public UNSW-NB15 intrusion dataset, compared fairly on the same held-out data, and then run side by side on a stream of network flows. The results appear on a real-time web interface designed like a newspaper front page: a masthead, a lead headline that describes what is happening on the network right now, a chart with editorial margin notes, and a "ledger" of alerts. The system has two modes: **Archive replay** (public dataset flows replayed as if live — reliable, works offline) and **Live wire** (real packets captured from the presenter's network interface, turned into flows, and scored).

The audience is a university examiner and classmates. The product must run on a single laptop, offline, with one command, and look unlike a generic admin template.

---

## 2. Rules for the agent (non-negotiable)

1. **Work phase by phase.** Do not start a phase before the previous phase's VERIFY steps pass. If a VERIFY step fails, fix it before moving on.
2. **Never fabricate numbers.** Every metric shown in the UI must come from `ml/artefacts/results.json` or from live computation. No lorem ipsum, no hard-coded demo values, no fake accuracy figures.
3. **Everything must work offline at runtime.** No CDN links in the shipped HTML. Download all JavaScript libraries and fonts into the repo during setup (`frontend/vendor/`, `frontend/fonts/`). The presentation Wi-Fi may be bad.
4. **No build step for the frontend.** Plain HTML, CSS and vanilla JavaScript (ES modules) plus one vendored library (D3). No React, no Node, no bundler. Fewer things can break on presentation day.
5. **Bind the server to `127.0.0.1` only.** No authentication is needed; nothing is exposed to the network.
6. **Keep a `PROGRESS.md` log** and make a git commit after every phase (`git init` in Phase 0).
7. **Prefer boring, reliable choices.** If something heavy fails to install (for example PyTorch), use the documented fallback instead of fighting it for an hour.
8. **Fix random seeds** (`42`) everywhere so results are reproducible.
9. **Write short docstrings and comments** explaining *why*, because the students must be able to explain this code to examiners.
10. **Safe use only.** Packet capture and attack simulation are for the presenter's own devices and network (or with explicit permission). Never scan or flood anything else.

---

## 3. Decisions already made (do not revisit)

| Topic | Decision |
|---|---|
| Language | Python 3.11/3.12 backend, vanilla JS frontend |
| Web framework | FastAPI + Uvicorn, one WebSocket for the live stream, REST for controls |
| ML libraries | scikit-learn, pandas, numpy, joblib, PyTorch (CPU) for deep learning |
| Dataset | **UNSW-NB15**, official partition: `UNSW_NB15_training-set.csv` (175,341 rows) and `UNSW_NB15_testing-set.csv` (82,332 rows) |
| Task | Binary detection (normal vs attack) for all models, plus one multi-class Random Forest that names the attack category |
| Models compared (6) | Logistic Regression, Random Forest, Histogram Gradient Boosting, MLP (deep, supervised), Isolation Forest (unsupervised), Autoencoder (deep, unsupervised) |
| Operating point | Each model's threshold is set on a validation split so its false-positive rate is about 5%, so models are compared fairly |
| Ensemble | "The Desk's verdict": a flow is flagged when at least **k of 6** models agree (default k = 3, adjustable 1–6 in the UI) |
| Features | A **live-compatible feature set (LCFS)** of 24 numeric + 2 categorical features, so the very same trained models work on replayed AND live flows (see Phase 2) |
| Look | Calm editorial: warm newsprint paper, ink, one hot vermilion for threats, serif display type, mono for data (see Phase 5) |
| Screens | 3 views: **Front Page**, **Model Review**, **Methods** |
| Replay data | Test split only, so the stream never contains rows the models were trained on |
| Addresses in Archive mode | The CSV has no IP addresses, so the backend assigns **synthetic** ones (documentation ranges) and the UI says so |

---

## 4. Repository layout

```
wiredesk/
├── PLAN.md                  # this file
├── PROGRESS.md              # agent's running log
├── README.md                # how to install, train, run, demo
├── requirements.txt
├── data/
│   ├── raw/                 # downloaded CSVs (git-ignored)
│   └── processed/
├── ml/
│   ├── download_data.py
│   ├── features.py          # LCFS definition + preprocessing (shared by training, replay, live)
│   ├── train.py             # trains all models, writes artefacts + results.json
│   ├── evaluate.py          # metrics helpers
│   └── artefacts/           # *.joblib, *.pt, results.json, preprocessor.joblib
├── backend/
│   └── app/
│       ├── main.py          # FastAPI app, routes, websocket, static files
│       ├── state.py         # in-memory ring buffers, counters, incident grouping
│       ├── scoring.py       # loads models, scores batches, votes
│       ├── scenarios.py     # builds replay scenarios from the test split
│       ├── replay.py        # async replay task
│       ├── headlines.py     # rule-based headline + annotation text
│       └── live/            # Phase 7 only
│           ├── capture.py   # scapy AsyncSniffer
│           ├── flows.py     # packets -> flow records -> LCFS features
│           └── calibrate.py # baseline models learned on the local network
├── frontend/
│   ├── index.html
│   ├── css/  (tokens.css, base.css, frontpage.css, review.css)
│   ├── js/   (main.js, store.js, ws.js, views/*.js, charts/*.js)
│   ├── fonts/
│   └── vendor/              # d3.min.js
├── scripts/
│   ├── check_capture.py     # tests live capture works (Phase 7)
│   └── fetch_assets.py      # downloads fonts + d3 into frontend/
└── tests/
```

---

## Phase 0 — Project skeleton and environment

**Goal:** an empty but runnable project.

Do:
1. `git init`. Add a `.gitignore` covering `.venv`, `__pycache__` and `data/raw/` (keep the trained artefacts in git so the project runs after a fresh clone).
2. Create the folder layout above (empty files are fine).
3. Create a virtual environment `.venv` and `requirements.txt` containing: `fastapi`, `uvicorn[standard]`, `pandas`, `numpy`, `scikit-learn`, `joblib`, `scipy`, `huggingface_hub`, `requests`, `scapy`, `pytest`, `httpx`, `websockets`. Install PyTorch **CPU** separately: `pip install torch --index-url https://download.pytorch.org/whl/cpu`. Pin the versions that actually installed into `requirements.txt` afterwards (`pip freeze` filtered to these packages).
4. **PyTorch fallback:** if PyTorch will not install within about 10 minutes, do not keep fighting it. Record the decision in `PROGRESS.md` and implement the two deep models with scikit-learn instead: the MLP as `MLPClassifier`, and the autoencoder as an `MLPRegressor` trained to reproduce its own input (reconstruction error = anomaly score). The UI and results must label them the same way.
5. Write a minimal `backend/app/main.py` that serves a placeholder `frontend/index.html` at `/` and `{"ok": true}` at `/api/health`.
6. Write `scripts/fetch_assets.py` that downloads into the repo:
   - `d3` (pin version **7.9.0**, file `d3.min.js`) from `https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js` into `frontend/vendor/`.
   - Fonts as `.woff2` into `frontend/fonts/`: **Fraunces** (variable, roman), **Newsreader** (variable, roman and italic), **JetBrains Mono** (variable). Use the Fontsource mirror on jsDelivr (`https://cdn.jsdelivr.net/fontsource/fonts/<id>@latest/...`, ids `fraunces`, `newsreader`, `jetbrains-mono`; Fontsource also offers variable builds under `<id>:vf@latest/`). Inspect the directory listing for the exact filenames. For Fraunces prefer a build that includes the `opsz` axis if one exists.
   - Validate each downloaded font: size over 10 KB and the first four bytes are `wOF2`. If any font cannot be fetched, the CSS falls back to `Georgia, 'Times New Roman', serif` (display and body) and `Consolas, 'Courier New', monospace` (data). The design must still look intentional with those fallbacks.

**VERIFY 0:**
- `uvicorn backend.app.main:app --port 8000` starts; `http://127.0.0.1:8000/api/health` returns `{"ok": true}`.
- `frontend/vendor/d3.min.js` exists; each font file passes the `wOF2` check (print a table of file, size, ok/fail).
- `python -c "import sklearn, torch; print('ok')"` works (or the fallback is logged).
- First git commit made.

---

## Phase 1 — Get the data

**Goal:** the two official CSVs in `data/raw/`, verified.

Do — write `ml/download_data.py`:
1. Try these sources in order, stop at the first that yields correct files:
   - Hugging Face mirrors (no login needed): dataset repos `Mouwiya/UNSW-NB15` (contains `UNSW_NB15_training-set.csv`, about 32 MB) and `Mireu-Lab/UNSW-NB15` (README describes train and test CSVs). Use `huggingface_hub.list_repo_files(repo_id, repo_type="dataset")` to see the real filenames, then `hf_hub_download(repo_id=..., filename=..., repo_type="dataset", local_dir="data/raw")`. Pick the files that are the official training and testing partitions.
   - The official page `https://research.unsw.edu.au/projects/unsw-nb15-dataset` (download links there are hosted on a file-sharing service and may need a browser). If an automated download is impossible, stop and print clear instructions telling the human which two files to download manually and where to put them (`data/raw/UNSW_NB15_training-set.csv`, `data/raw/UNSW_NB15_testing-set.csv`).
2. Validate with pandas: training has **175,341** rows, testing has **82,332** rows, both contain the columns `dur, proto, service, state, spkts, dpkts, sbytes, dbytes, rate, sttl, dttl, sload, dload, sinpkt, dinpkt, swin, dwin, tcprtt, synack, ackdat, smean, dmean, ct_srv_src, ct_dst_ltm, ct_src_dport_ltm, ct_dst_sport_ltm, ct_dst_src_ltm, attack_cat, label`. If a mirror uses different row counts or column names, treat it as the wrong file and move on to the next source.
3. Rename columns to lower case if needed. Do not modify the raw files.

**VERIFY 1:** print row counts, the class balance (`label`), the `attack_cat` counts for both files, and the number of missing values. Expected from the dataset's published description: training is about 32% normal (56,000 normal / 119,341 attack), testing is 37,000 normal / 45,332 attack. If your counts differ, say so.

---

## Phase 2 — Features and preprocessing (the live-compatible set)

**Goal:** one feature definition used identically by training, replay and live capture. This is the key design decision of the project, so implement it carefully in `ml/features.py`.

**Why:** the dataset's full 42 columns include things a laptop cannot reproduce from live packets (Argus connection states, sequence numbers, application-layer fields). If we trained on all of them, the models would only ever work on replayed data. So we train on a subset that can be computed from raw packets, and then replay and live behave the same.

### 2.1 The LCFS (live-compatible feature set)

Numeric (24): `dur, spkts, dpkts, sbytes, dbytes, rate, sttl, dttl, sload, dload, sinpkt, dinpkt, swin, dwin, tcprtt, synack, ackdat, smean, dmean, ct_srv_src, ct_dst_ltm, ct_src_dport_ltm, ct_dst_sport_ltm, ct_dst_src_ltm`

Categorical (2): `proto`, `service`

**Deliberately excluded** (write this reasoning in `README.md` and on the Methods page): `id`, `attack_cat` and `label` (targets/identifiers — including them would be label leakage), `state` (Argus state semantics are hard to reproduce faithfully), `stcpb` and `dtcpb` (TCP sequence numbers, an artefact of how the lab generated traffic), `sloss`, `dloss`, `sjit`, `djit`, `trans_depth`, `response_body_len`, `is_ftp_login`, `ct_ftp_cmd`, `ct_flw_http_mthd`, `is_sm_ips_ports`, `ct_state_ttl`.

### 2.2 Definitions (so live computation matches the dataset)

A **flow** is a bidirectional conversation identified by (protocol, endpoint A, endpoint B); the "source" is whoever sent the first packet.

| Feature | Meaning | Unit |
|---|---|---|
| `dur` | last packet time − first packet time | seconds |
| `spkts`, `dpkts` | packets source→destination / destination→source | count |
| `sbytes`, `dbytes` | IP bytes source→destination / reverse | bytes |
| `rate` | (`spkts` + `dpkts` − 1) / `dur` (0 if `dur` = 0) | packets/s |
| `sttl`, `dttl` | IP TTL of the first packet in each direction (0 if none) | hops |
| `sload`, `dload` | `sbytes`·8 / `dur`, `dbytes`·8 / `dur` (0 if `dur` = 0) | bits/s |
| `sinpkt`, `dinpkt` | mean inter-arrival time of packets in each direction | **milliseconds** |
| `swin`, `dwin` | TCP window advertised by source / destination in its first packet with the window field (0 for non-TCP) | bytes |
| `tcprtt` | `synack` + `ackdat` (0 for non-TCP or incomplete handshake) | seconds |
| `synack` | time between the SYN and the SYN-ACK | seconds |
| `ackdat` | time between the SYN-ACK and the final ACK | seconds |
| `smean`, `dmean` | mean IP packet size in each direction | bytes |
| `ct_srv_src` | among the last 100 flows, how many share this flow's `service` and source address | count |
| `ct_dst_ltm` | among the last 100 flows, how many share its destination address | count |
| `ct_src_dport_ltm` | among the last 100 flows, same source address and destination port | count |
| `ct_dst_sport_ltm` | among the last 100 flows, same destination address and source port | count |
| `ct_dst_src_ltm` | among the last 100 flows, same source and destination address | count |

`proto`: collapse to `tcp`, `udp`, `icmp`, `other`. `service`: map from the destination port as `80→http, 443→ssl, 53→dns, 22→ssh, 21→ftp, 20→ftp-data, 25→smtp, 110→pop3, 161→snmp, 67/68→dhcp, 6667→irc, 1812→radius`, everything else `-`. For the CSV, collapse `service` to the same vocabulary (any other value → `-`).

### 2.3 Preprocessing (`ml/features.py`)

- A function `build_preprocessor()` returning a scikit-learn `ColumnTransformer`: `log1p` on the heavy-tailed numerics (`dur, spkts, dpkts, sbytes, dbytes, rate, sload, dload, sinpkt, dinpkt, smean, dmean, tcprtt, synack, ackdat` and the five `ct_*` features), then `StandardScaler` on all numerics; `OneHotEncoder(handle_unknown="ignore")` on the two categoricals.
- **Fit the preprocessor on the training split only.** Save it as `ml/artefacts/preprocessor.joblib`.
- Split the training CSV into 85% train / 15% validation, **stratified on `label`**, seed 42. The validation split is used only to set thresholds. The testing CSV is touched only for final metrics and for the replay stream.
- A function `flows_to_matrix(df)` that takes a DataFrame with the LCFS columns and returns the model input matrix. Training, replay and live must all call this same function.

**VERIFY 2:**
- Print the final matrix shapes and the number of input dimensions.
- Print a "leakage audit": confirm none of `id, attack_cat, label, stcpb, dtcpb, state` are in the model inputs.
- A unit test `tests/test_features.py` that checks `flows_to_matrix` on 5 rows returns finite numbers with the same width as training.

---

## Phase 3 — Train and compare the six models

**Goal:** trained models plus a trustworthy comparison file, produced by one command: `python -m ml.train`.

Models (all seeds 42):

| id | Name | Family | Trained on | Score used |
|---|---|---|---|---|
| `lr` | Logistic Regression | classical, supervised | all training rows | predicted probability of attack |
| `rf` | Random Forest (300 trees, `min_samples_leaf=2`, `n_jobs=-1`) | classical, supervised | all | probability of attack |
| `hgb` | Histogram Gradient Boosting (`max_iter=300`) | classical, supervised | all | probability of attack |
| `mlp` | MLP: input → 64 → 32 → 1, ReLU, dropout 0.2, BCE loss, Adam 1e-3, batch 512, 15 epochs | deep, supervised | all | sigmoid output |
| `iforest` | Isolation Forest (200 trees) | classical, unsupervised | **normal rows only** | −`score_samples` (higher = more anomalous) |
| `ae` | Autoencoder: input → 32 → 12 → 32 → input, ReLU, MSE loss, Adam 1e-3, batch 512, 30 epochs | deep, unsupervised | **normal rows only** | mean squared reconstruction error |

Plus `rf_category`: a multi-class Random Forest predicting `attack_cat` (10 classes) used only to *name* an attack once flagged.

Protocol:
1. **Thresholds:** for every model, pick the threshold on the **validation** split such that the false-positive rate on validation-normal flows is **5%**. Save thresholds in `results.json`.
2. **Final metrics on the official testing set** at that threshold: accuracy, precision, recall, F1, false-positive rate, ROC-AUC, PR-AUC, confusion matrix (tn, fp, fn, tp).
3. **Per-category detection rate** on the testing set (recall for each `attack_cat`, per model) — this becomes the "who catches what" chart.
4. **Efficiency:** training time (seconds), inference time per 1,000 flows (milliseconds, average of 5 runs), model file size (KB).
5. **Ensemble** (k-of-6 votes, k = 1…6): report precision/recall/F1/FPR for each k.
6. Save artefacts: `ml/artefacts/{lr,rf,hgb,iforest,rf_category}.joblib`, `mlp.pt`, `ae.pt` (or joblib for the fallback), `preprocessor.joblib`, and `results.json`.

`results.json` schema (the frontend depends on it, so keep it exactly):

```json
{
  "generated_at": "ISO-8601",
  "dataset": {"name": "UNSW-NB15", "train_rows": 175341, "test_rows": 82332,
              "features_numeric": [...], "features_categorical": [...]},
  "models": [
    {"id": "rf", "name": "Random Forest", "family": "classical", "supervised": true,
     "threshold": 0.0,
     "metrics": {"accuracy":0,"precision":0,"recall":0,"f1":0,"fpr":0,"roc_auc":0,"pr_auc":0},
     "confusion": {"tn":0,"fp":0,"fn":0,"tp":0},
     "roc": {"fpr":[...], "tpr":[...]},
     "pr":  {"recall":[...], "precision":[...]},
     "per_category_recall": {"Generic":0, "Exploits":0, "Fuzzers":0, "DoS":0,
                             "Reconnaissance":0, "Analysis":0, "Backdoor":0,
                             "Shellcode":0, "Worms":0},
     "train_seconds": 0, "infer_ms_per_1k": 0, "size_kb": 0}
  ],
  "ensemble": [{"k":1,"precision":0,"recall":0,"f1":0,"fpr":0}, ...],
  "category_model": {"accuracy":0, "classes":[...]}
}
```
Downsample the ROC and PR curves to at most 200 points each.

**Sanity checks (for the agent to report, not targets):**
- Supervised models on this official split typically land somewhere in the high 80s to low 90s in accuracy. If any supervised model scores above 0.99, suspect label leakage (check the leakage audit). If any scores below 0.70, suspect a preprocessing bug.
- Unsupervised models will be clearly weaker than supervised ones. That is normal and is an honest finding; do not tune them against the test set.
- Never tune any hyper-parameter or threshold using the testing set.

**VERIFY 3:**
- `python -m ml.train` completes (expect it to take several minutes at most on a laptop CPU; print progress per model).
- Print a comparison table of all six models (accuracy, precision, recall, F1, FPR, ROC-AUC, train seconds, ms per 1k flows).
- `results.json` validates against the schema above (write a small validation function and run it).
- Re-running the command gives identical numbers (seeds).

---

## Phase 4 — Backend: scoring, replay and the live stream

**Goal:** a server that replays flows through all six models and pushes verdicts to the browser in real time. No UI yet; test it with scripts.

### 4.1 Scoring (`backend/app/scoring.py`)
- On startup load `preprocessor.joblib`, all models, thresholds, and `results.json`.
- `score_batch(df) -> list[dict]`: build the matrix with `flows_to_matrix`, compute each model's score, convert each into a **vote** (score ≥ that model's threshold), count votes, and attach `votes` (a dict of 0/1 per model id), `scores` (raw score per model), `vote_count`, and `category` (from `rf_category`, only meaningful when flagged). Everything must be vectorised per batch; a batch of 50 flows must score in well under 100 ms on a laptop (measure and print it).
- The **verdict** is `flagged = vote_count >= k` where `k` is a global setting (default 3).
- Also compute **"why flagged"** for each flagged flow: the three features with the largest absolute standardised deviation from the training-normal median (use the preprocessor's scaled numeric values), returned as `[{feature, value, normal_median, z}]`.

### 4.2 Scenarios (`backend/app/scenarios.py`)
Build replay playlists from the **testing set only**. Each scenario is a list of flows with a planned timeline, a synthetic source IP, a synthetic destination IP and ports.
- **Synthetic addresses:** normal clients `10.20.0.10–10.20.0.60`, servers `10.20.0.200–10.20.0.210`, attackers drawn from `203.0.113.0/24` (a documentation range). Ports: use plausible destination ports per `service` (http→80, ssl→443, dns→53, ssh→22, `-`→random high port); source ports random high.
- Scenarios:
  1. `quiet` — **"Quiet Tuesday"**: 97% normal flows, 3% scattered attack flows from random attackers.
  2. `scanner` — **"Scanner at the Gate"**: normal background, plus a 40-second window in which about 60% of flows are `Reconnaissance` from **one** attacker IP to one victim, with many distinct destination ports.
  3. `flood` — **"Flood on the Front Desk"**: normal background plus a burst of `DoS` flows from three attacker IPs against one server.
  4. `everything` — **"Everything at Once"**: all categories mixed in the dataset's natural proportions, arranged in bursts, because that is what a bad day looks like.
- Each scenario has about 1,500–2,500 flows. The scenario is shuffled into bursts deterministically (seeded) so the demo is repeatable.
- Each emitted flow keeps its ground truth (`truth_label`, `truth_category`) for Archive mode, so the UI can show right/wrong in the Model Review and Dispatch details.

### 4.3 Replay engine (`backend/app/replay.py`)
- An asyncio task emits flows at a configurable rate (default 8 flows/second; speed multipliers 1×, 4×, 16×). Every 250 ms it takes the flows due, scores them as one batch and broadcasts.
- Supports `start`, `pause`, `resume`, `reset`, `set_speed`, `set_scenario`. When a scenario ends it loops, incrementing the "edition" number (shown in the masthead).

### 4.4 State (`backend/app/state.py`)
Keep in memory (ring buffers, no database):
- last 5,000 flow verdicts; per-second counters for the last 15 minutes (flows, flagged); totals for this edition; per-model vote counts; per-attack-category counts.
- **Incidents:** group flagged flows by **source IP** into an incident when they are within 10 seconds of the previous flagged flow from the same source; an incident has `id` (incrementing, shown as "Dispatch No. N"), `start`, `end`, `src`, `dst_primary`, `flow_count`, `distinct_dst_ports`, `category` (majority category), `peak_vote_count`, `severity`, `sample_flows` (first 5), and `why` (the most common top features).
- **Severity:** `notice` if the peak vote count is below k + 1, `warning` if it is k + 1 to 5, `frontpage` if all 6 models agree **or** the incident has at least 50 flows.

### 4.5 Headlines and annotations (`backend/app/headlines.py`) — pure rules, no LLM
- `headline(state)` returns `{headline, deck}` for the last 60 seconds:
  - no flagged flows: headline `"Quiet on the wire"`, deck `"{n} flows observed, none flagged."` (vary the headline from a small list of 4–5 dry variants so it does not feel static: "Nothing to report", "Calm seas", "The wire is quiet").
  - otherwise use the most severe active incident:
    - category Reconnaissance (or ≥ 20 distinct destination ports): `"Scan under way from {src}"`, deck `"{count} probes across {ports} ports in {secs} seconds."`
    - category DoS (or very high flow rate to one destination): `"Flood building against {dst}"`, deck `"{count} flows from {sources} sources in {secs} seconds."`
    - otherwise: `"Unusual traffic from {src}"`, deck `"{count} flows flagged, {agree} of 6 models agree."`
- `annotation(incident)` returns one short margin note per incident, written like an editor's marginalia, e.g. `"Burst of 212 short flows to 180 different ports — reads like a scan."` Use 3–4 templates per category, picked deterministically from the incident id.

### 4.6 API contract
REST (all JSON):
- `GET /api/health`
- `GET /api/state` → full snapshot (counters, last 60 s series, active incidents, current headline, settings, mode)
- `GET /api/results` → the contents of `results.json`
- `GET /api/scenarios` → ids, names, one-line descriptions
- `POST /api/control` with a body such as `{"action":"start"}`, `{"action":"pause"}`, `{"action":"reset"}`, `{"action":"set_speed","value":4}`, `{"action":"set_scenario","value":"scanner"}`, `{"action":"set_k","value":3}`, `{"action":"set_mode","value":"archive"|"live"}`

WebSocket `/ws`: server pushes JSON messages, each with a `type`:
- `hello` — settings and snapshot on connect
- `flows` — every 250 ms: an array of flow verdict objects `{id, t, src, dst, sport, dport, proto, service, features:{...LCFS...}, scores:{model:score}, votes:{model:0|1}, vote_count, flagged, category, why:[...], truth_label?, truth_category?}`
- `tick` — every second: `{t, flows_per_s, flagged_per_s, totals, per_model_votes, category_counts, headline, deck}`
- `incident` — when an incident opens or updates: the incident object (+ `annotation`)
- `status` — mode, running/paused, scenario, speed, k, edition number, errors

Cap the websocket messages sensibly (never send more than 100 flow objects per message; if the batch is bigger, send the flagged ones first and summarise the rest in `tick`).

**VERIFY 4:**
- `scripts/ws_smoke.py` connects to `/ws`, runs the `scanner` scenario at 16×, and prints for 30 seconds: flows received, flagged count, incidents opened, and the headline text changing from "quiet" to a scan headline. Show the real output.
- Print the measured scoring latency per 50-flow batch (should be well under 100 ms; if not, report it and optimise).
- `pytest` passes for incident grouping (feed it 30 flagged flows from one source and confirm exactly one incident results; feed flows from two sources and confirm two).

---

## Phase 5 — The Front Page (the design that has to look special)

**Goal:** the main view, connected to the websocket, designed as a **newspaper front page for your network**. This phase is where the project earns its personality, so read the design brief carefully and follow it literally.

### 5.1 Concept

The network is the news. Traffic is "the wire" (newsroom slang for a feed of incoming stories); alerts are "dispatches"; the person watching is "the editor". Everything — layout, vocabulary, motion, numerals — should feel like a well-made broadsheet that happens to update itself every second.

**What it must NOT look like** (an explicit anti-slop list):
- no dark-mode "hacker" theme, no neon or glowing data, no green-on-black terminal look, no cyberpunk grids
- no purple/blue gradients, no glassmorphism, no blurred translucent cards, no soft drop shadows
- no rounded "pill" cards (radius is 0–2 px everywhere), no emoji used as icons, no stock icon packs inside coloured circles
- no Inter, Roboto, Arial, Space Grotesk or system-ui as the visible typeface
- no generic title such as "Dashboard" or "Security Overview", no "Welcome back"
- no placeholder text and no cards of identical size in a uniform 3×N grid

### 5.2 Inspiration — look at these (the agent's browser tool should open and screenshot them, then write 5 lines in `PROGRESS.md` about what it will borrow)
- **Cloudflare Radar** (`https://radar.cloudflare.com`) — a real, working, real-time view of internet traffic and attacks. Cloudflare's own CEO described it as a "newspaper for the Internet". Borrow: the editorial framing of live security data, time-range framing ("last hour / 24 hours"), and the **Sankey diagram** of attack flows (`https://blog.cloudflare.com/attack-maps-now-available-on-radar`). Do not copy its map or its colour.
- **Plausible Analytics live demo** (`https://plausible.io/plausible.io`; if that link has moved, use the "live demo" link on `https://plausible.io`) — a real product whose whole dashboard fits on one calm page with no sub-menus, a real-time visitors view, and **annotations marked directly on the chart**. Borrow: restraint, the single-page structure, annotations on the chart.
- **The Pudding** (`https://pudding.cool`) and **Our World in Data** (`https://ourworldindata.org`) — editorial data journalism. Borrow: direct labelling instead of legends, annotated charts, generous whitespace, typographic hierarchy.
- **FT Visual Vocabulary** (`https://github.com/Financial-Times/chart-doctor/tree/main/visual-vocabulary`) — choose the right chart type per question.
- **Real-world reference for the technical pattern** (Flask + WebSockets + Scapy live packet viewer): `https://github.com/kwilck/PacketMonitor`. Borrow the idea of a sniffer thread feeding a websocket, not the visuals.
- **Stripe Press** (`https://press.stripe.com`) — tactile, typographic, clearly not an "app". Borrow: how type and whitespace carry the whole design.
- **Type specimens** (look at how each is set, then use them as specified in 5.3):
  - Fraunces: `https://fonts.google.com/specimen/Fraunces` (display type, numerals)
  - Newsreader: `https://fonts.google.com/specimen/Newsreader` (body, italic margin notes)
  - JetBrains Mono: `https://fonts.google.com/specimen/JetBrains+Mono` (data)
- **Broadsheet front pages** — the Financial Times (`https://www.ft.com`), Le Monde (`https://www.lemonde.fr`) and Bloomberg Businessweek covers. Borrow: masthead setting, thick-and-thin double rules, hairline column dividers, headline hierarchy.
- **For every site above:** open it with the browser tool, take a screenshot, and write five lines in `PROGRESS.md` on what you will borrow and what you will deliberately not copy. Do not reproduce any site's layout, logo, colours or text; take principles, not pixels.

### 5.3 Design tokens (`frontend/css/tokens.css`)

```css
:root {
  /* paper and ink */
  --paper:      #F3EEE3;   /* warm newsprint */
  --paper-deep: #EAE3D2;   /* panels, table stripes */
  --ink:        #1A1814;
  --ink-soft:   #4B463C;   /* secondary text */
  --rule:       rgba(26,24,20,.22);
  --rule-strong:#1A1814;

  /* signal colours: use sparingly */
  --signal:       #D8402A; /* vermilion: threats, large fills */
  --signal-text:  #B8301B; /* darker, for small text on paper (contrast) */
  --calm:         #1F3A5F; /* ink blue: normal flows, secondary series */
  --marker:       #F2D45C; /* highlighter yellow, used at 55% opacity for annotations */

  /* type */
  --font-display: "Fraunces", Georgia, "Times New Roman", serif;
  --font-text:    "Newsreader", Georgia, "Times New Roman", serif;
  --font-data:    "JetBrains Mono", Consolas, "Courier New", monospace;

  --radius: 0px;
  --gutter: 28px;
}
```
Check contrast: body text and small labels must be at least 4.5:1 against `--paper`. Use `--signal-text` (not `--signal`) for small red text; `--signal` is for large numerals, fills and marks only.

**Type scale (desktop 1440 px):**
- Masthead "WIREDESK": Fraunces, weight 900, about 112 px, letter-spacing −0.02em, `font-variation-settings: "opsz" 144, "SOFT" 30` (if those axes exist), all caps.
- Lead headline: Fraunces 700, 54 px, line-height 1.02, balanced wrapping (`text-wrap: balance`).
- Deck / standfirst: Newsreader italic 20 px.
- Big numerals (counters): Fraunces 600, 64 px, `font-variant-numeric: lining-nums tabular-nums`.
- Section labels ("THE WIRE", "DISPATCHES", "THE MODEL DESK"): JetBrains Mono 11 px, uppercase, letter-spacing 0.14em, preceded by a short thick rule.
- Body: Newsreader 16 px / 1.5. Data text: JetBrains Mono 12 px.

**Texture:** a very subtle paper grain over the whole page (an inline SVG `feTurbulence` noise as a CSS background, opacity about 4%, `pointer-events: none`). Area fills in charts use **fine diagonal hatching** (SVG `<pattern>`), never flat translucent fills. Optional: a halftone-dot pattern for the "flagged" bars.

### 5.4 Layout (designed for a 1440×900 projector; minimum supported width 1280)

A 12-column grid with **vertical hairline rules between columns** (like newspaper columns) and **double rules** (thick 3 px + thin 1 px) under the masthead and between major sections.

```
┌───────────────────────────────────────────────────────────────────────────────┐
│ Vol. I · Edition 3        W I R E D E S K              Conditions: UNSETTLED  │  masthead
│ Sunday 28 December 2026   "All the traffic that's fit to flag."   ARCHIVE ◉   │
╞═══════════════════════════════════════════════════════════════════════════════╡  double rule
│ THE WIRE ▸ 10.20.0.31→10.20.0.201 ssl ok · 203.0.113.17→10.20.0.204 :4411 ✗ … │  ticker strip
├───────────────────────────────┬───────────────────────────────┬───────────────┤
│ LEAD STORY (cols 1–5)         │ THE CHART (cols 6–9)          │ DISPATCHES    │
│  big headline                 │  flows per second, 5 min      │ (cols 10–12)  │
│  standfirst                   │  anomalies as vermilion marks │ ledger of     │
│  3 big numerals               │  margin annotations           │ alert cards   │
│  (flows · flagged · incidents)│                               │ newest first  │
├───────────────────────────────┴───────────────┬───────────────┤               │
│ THE MODEL DESK (cols 1–7)                     │ TOP TALKERS   │               │
│  six rows: name, tiny score sparkline, votes  │ + categories  │               │
├───────────────────────────────────────────────┴───────────────┴───────────────┤
│ footer: nav  [Front Page] [Model Review] [Methods]  · "Addresses in Archive  │
│ mode are synthetic." · latency 42 ms                                           │
└───────────────────────────────────────────────────────────────────────────────┘
```

### 5.5 Each component in detail

**Masthead.** Left: "Vol. I · Edition {n}" and the long date in Newsreader italic 14 px. Centre: WIREDESK, with the tagline underneath in Newsreader italic: *"All the traffic that's fit to flag."* Right: **"Conditions"** — a one-word weather-style status derived from the flagged percentage over the last minute: `FAIR` (below 2%), `UNSETTLED` (2–10%), `STORMY` (above 10%); the word is set in Fraunces caps, `STORMY` in `--signal`. Below it a small mode badge: `ARCHIVE` or `LIVE WIRE` with a filled dot (the dot pulses once per second in Live mode only).

**Ticker strip ("THE WIRE").** A thin full-width band between two rules. Newest flows scroll leftwards slowly in JetBrains Mono 11 px: `src→dst service`; normal flows in `--ink-soft`, flagged flows in `--signal-text` with a yellow marker highlight behind them. Pause on hover; honour `prefers-reduced-motion` (then it becomes a static list of the last 6 flows, not a marquee).

**Lead story (left).** The headline from the API in Fraunces 54 px; the standfirst below in italics. Beneath, a row of three **big numerals** separated by hairline rules: *Flows observed*, *Flagged*, *Incidents* (label under each in mono caps). Numbers count up smoothly (a short tween, 400 ms) rather than jumping. When the headline changes, the old one fades out and the new one "types" in with a quick 300 ms letter-by-letter reveal (skip if reduced motion).

**The chart (centre).** An SVG drawn with the vendored D3 (scales, axes, line and area generators only; no pre-made chart library).
- X: time (rolling 5-minute window; tabs `1 MIN · 5 MIN · 15 MIN` styled as small-cap text links). Y: flows per second.
- One ink line (1.5 px) with a hatched area beneath. Flagged flows per second drawn as a second, lower series in vermilion hatching, so the red "bites" into the black at the moments of attack.
- Axes: mono 10 px, hairline ticks, no box. Horizontal guide lines at 25/50/75% as 1 px dashed `--rule`. **No legend**: label the two series directly with small italic text at the right end of each line.
- **Margin annotations (the signature feature):** when an incident opens, draw a small vertical leader line from the chart at the incident time up/down into the margin and place the annotation note (Newsreader italic 13 px, max width 190 px) with a yellow marker highlight behind key words. Notes must not overlap each other: place them in alternating lanes and drop the oldest if more than 4 are visible. Clicking a note opens that dispatch.
- A hover crosshair showing the exact time and values in mono.

**Dispatches (right column, the ledger).** A vertical list, newest first, scrollable, each alert a card with a top hairline and no box shadow:
- Row 1: `No. 14` and the time in mono; a **severity stamp** at the right — `NOTICE`, `WARNING`, or `FRONT PAGE` in mono caps inside a 2 px rectangular border, rotated about −4°; `FRONT PAGE` is filled `--signal` with paper-coloured text.
- Row 2: the title in Fraunces 20 px: `"Scan · 203.0.113.17 → 10.20.0.204"` (category + endpoints).
- Row 3: one line in Newsreader 14 px: `"212 flows · 5 of 6 models agree"`.
- Row 4: a **vote strip** — six small squares labelled with model initials (`LR RF GB NN IF AE`), filled ink if that model voted "attack", hollow if not.
- New cards enter with a teletype motion: translate-Y 12 px → 0 and opacity 0 → 1 over 200 ms, and the stamp lands with a quick scale 1.25 → 1 "ink thump" (150 ms). Active incidents (still growing) show a small "developing…" label in italics and update in place rather than adding duplicates.
- Empty state: *"Nothing filed yet. The editor is having tea."*

**The Model Desk (bottom-left).** Six rows (a table with hairline rules): model name (Newsreader 15 px), family tag in mono caps (`CLASSICAL`, `DEEP`, `UNSUPERVISED`), a tiny **sparkline** (about 120×22 px) of that model's recent anomaly score with the threshold drawn as a dashed line, and the count of votes cast in this edition (Fraunces numerals). Highlight a model's row for 600 ms when it votes "attack" on a flow in the latest batch (a yellow marker flash).

**Top talkers and categories (bottom-centre).** Two small stacked blocks: a ranked list of the five source addresses with the most flagged flows (a horizontal bar made of hatching; bars labelled directly), and a categories list (Reconnaissance, DoS, Exploits…) with counts. These are small tables, not charts in cards.

**The Editor's Desk (controls).** A slim collapsible strip at the top right or under the masthead, styled like newspaper small print, not like app buttons: text-style controls separated by `·`. Contents: mode switch `Archive · Live wire`; scenario selector (the four scenario names); `Start / Pause`; speed `1× 4× 16×`; **"Editor's rule: flag when [3] of 6 models agree"** with a small stepper for k; `Reset edition`. In Live mode add `Learn this network (90 s)`.

**Dispatch drawer.** Clicking any alert card or chart note slides a drawer in from the right (width about 520 px, paper-deep background, a thick left rule). Contents:
- "Dispatch No. 14", the severity stamp, the incident time range.
- A *lede* paragraph assembled by rules, e.g. *"Between 14:02:11 and 14:02:29, 203.0.113.17 opened 212 short connections to 180 different ports on 10.20.0.204. Five of six models agree this is abnormal. It reads like a port scan."*
- **Why it was flagged:** the top three features as dumbbell mini-charts: a hollow dot for the normal median, a filled vermilion dot for this incident's value, a labelled line between them, mono labels.
- **How each model voted:** six rows with the score, the threshold and the vote.
- **Sample flows:** a table of the first five flows (src, dst, service, packets, bytes, duration).
- **Ground truth (Archive mode only):** a small-caps line, e.g. `Actual label: Reconnaissance (196 of 212 flows correct)`, so the examiner sees how right the system was. In Live mode this block is omitted.
- Close with `Esc` or a `×` set in mono.

**Footer.** Navigation as text tabs: `Front Page · Model Review · Methods`; a mono status line with websocket state, mean verdict latency, and the sentence *"Addresses in Archive mode are synthetic."* In Archive mode only.

### 5.6 Motion and interaction rules
- Total animation budget: everything under 400 ms except the ticker. Use CSS transitions or the Web Animations API; no animation libraries.
- Respect `prefers-reduced-motion: reduce` (disable the ticker marquee, typing reveal, counters' tweens, stamp thump).
- **Presentation mode:** pressing `P` hides the Editor's Desk, increases the base font size by 15%, and shows a tiny "Presentation mode — press P to exit" label for 3 seconds. Pressing `Space` toggles pause (when not typing in a field).
- Keyboard: `1/2/3` switch views, `Esc` closes the drawer.
- Websocket reconnects automatically with a backoff; while disconnected show a black full-width banner, caps, white text: **"STOP PRESS — THE WIRE IS DOWN. RECONNECTING…"**.

### 5.7 Microcopy voice
Dry, brief, newsroom humour; never cute twice in a row; never at the expense of clarity. Examples: loading *"Setting the type…"*; empty alerts *"Nothing filed yet. The editor is having tea."*; scenario names as in 4.2; reset button *"Start a new edition"*; error *"Stop press"*. Labels such as "Flows observed", "Flagged", "Incidents", "Editor's rule" stay literal so the project is still instantly understandable.

### 5.8 Technical notes for the frontend
- `js/store.js`: a tiny observable store (plain object plus subscribe functions). `js/ws.js`: websocket client with reconnect. `js/views/frontpage.js`, `review.js`, `methods.js` each export `mount(container)` and `unmount()`.
- Hash routing: `#/front`, `#/review`, `#/methods`.
- Render charts with SVG; update by data join, never by clearing and rebuilding the whole chart each tick (60+ updates per minute must be smooth).
- Cap DOM size: keep at most 60 ledger cards and 40 ticker items; drop the oldest.
- Escape every string that comes from the server before inserting it into HTML (use `textContent`).

**VERIFY 5:**
- Start the backend, open `http://127.0.0.1:8000`, run the `scanner` scenario at 4×. Using the browser tool, capture **screenshots** at 1440×900 of: (a) quiet period, (b) during the scan with at least one annotation visible, (c) the dispatch drawer open. Review them yourself against the anti-slop list and the layout in 5.4 and fix anything that does not match (overlapping annotations, unreadable contrast, layout breaking).
- No console errors; no network request leaves `127.0.0.1` (check the network log).
- Disconnect the backend: the STOP PRESS banner appears; restart it: the page reconnects by itself.
- With the machine's Wi-Fi switched off the page still renders correctly with all fonts (offline test).

---

## Phase 6 — Model Review and Methods views

**Goal:** the pages that show the examiners the machine-learning work behind the front page. Same visual language; more reading.

### 6.1 Model Review (`#/review`) — "the review desk"
Laid out as a long-read article with sections separated by double rules. All numbers come from `/api/results`.

1. **Headline and verdict.** An auto-written headline naming the best model by F1, e.g. *"Random Forest leads the field"* with a standfirst such as *"Six detectors, one dataset, the same 5% false-alarm allowance. Here is how they did."* Write the sentence from the data (which model had the best F1, which had the best recall, which was fastest), never hard-coded.
2. **The scoreboard.** A table of the six models: accuracy, precision, recall, F1, false-positive rate, ROC-AUC, PR-AUC, train seconds, milliseconds per 1,000 flows. Best value per column in bold with a yellow marker underline. Sortable by clicking the column heads (mono caps). Family tags as in the Model Desk.
3. **Ranking by F1:** horizontal bars drawn with hatching, directly labelled.
4. **Curves:** ROC curves for all six models on one chart (direct labels at line ends, no legend), with the 5%-FPR operating point marked with a small ink circle on each curve. Second chart: precision-recall. Chart text explains in one italic sentence what each curve shows and how to read it.
5. **Confusion matrices:** six small multiples in a 3×2 grid, each a 2×2 block with counts, rendered as typographic tables with hatched cell backgrounds scaled by magnitude.
6. **Who catches what:** a heatmap (rows: attack categories; columns: six models) of per-category recall. Use a single-hue ramp from paper to vermilion with the percentage printed in each cell. Below it, an auto-written sentence naming the hardest category (lowest average recall) and the easiest.
7. **Does teamwork help?** The k-of-6 ensemble: a small line or dot chart of precision, recall and F1 as k goes from 1 to 6, with the default k marked. One sentence on the trade-off between catching more attacks (low k) and fewer false alarms (high k).
8. **The honest paragraph.** A fixed text block: the dataset is from 2015 and was generated in a lab; supervised models know the attack types they were trained on; unsupervised models are weaker here but can in principle catch novel behaviour; the numbers describe this dataset, not the real internet.

### 6.2 Methods (`#/methods`) — "how this was made"
A single readable page: the problem (a short version of the problem statement), the dataset (name, row counts from `results.json`, class balance), the live-compatible feature set (the table from Phase 2.2 rendered as an HTML table, and the list of excluded features with reasons), the six models with one plain-English sentence each, the evaluation protocol (train / validation / test roles, 5% FPR operating point, no tuning on test), the system architecture as an **inline SVG diagram** (boxes and arrows: `Packets or CSV → Flow builder → Feature set → 6 models → Voting → Incidents → WebSocket → Front Page`), the technology list with versions (read from `requirements.txt`), and a **Limitations** section (see Section 10 of this plan; copy those points). Plain, well-typeset, one column of about 70 characters width plus a wide margin for small notes.

**VERIFY 6:**
- Visit both pages; every number on them matches `results.json` (write a script that fetches `/api/results`, extracts five random numbers and greps the rendered DOM using the browser tool; show the result).
- Screenshot both pages at 1440×900 and review against the anti-slop list.
- The best-F1 model named in the headline is truly the best in the JSON (assert in a test).

**Milestone: after Phase 6 the project is presentable.** Tag the commit `v1-presentable`.

---

## Phase 7 — Live wire (stretch goal: only after `v1-presentable` is tagged)

**Goal:** capture real packets from the presenter's own network interface, turn them into the same flow features, and score them, in the same interface.

**Important design honesty.** The six models were trained on lab-generated 2015 traffic. A modern home or campus network looks very different (QUIC, TLS 1.3, streaming), so lab-trained models will raise many false alarms on live traffic. We handle this in two ways: (1) live mode learns a **baseline of the local network** and uses *that* to decide what is abnormal, and (2) the six lab models keep voting but are shown as **advisory**. Say this plainly in the UI and in the presentation. It is a feature, not an embarrassment.

### 7.1 Capture (`backend/app/live/capture.py`)
- Use Scapy's `AsyncSniffer(iface=..., store=False, filter="ip", prn=callback)`.
- `GET /api/interfaces` lists usable interfaces with friendly names and IPv4 addresses; `POST /api/live/interface` chooses one. Default: the interface that holds the default route (the one whose IP is in a private range and has traffic).
- Startup self-check: if capture cannot start (missing Npcap, no admin rights, wrong interface) return a clear error through the `status` websocket message; the UI shows a small banner *"Live wire unavailable: {reason}. Switch to Archive."* and never crashes the server.
- Ignore: non-IP traffic, multicast and broadcast destinations, and the dashboard's own traffic.
- Packets are handled in the sniffer thread, which only pushes lightweight tuples onto a thread-safe queue. All feature computing happens in a worker. Results reach the asyncio loop through `loop.call_soon_threadsafe`.

### 7.2 Flow builder (`backend/app/live/flows.py`)
- Flow key: protocol plus the two (ip, port) endpoints, order-independent. The first packet's sender is the "source".
- Per flow keep: first/last timestamps, per-direction packet counts, byte counts, first TTLs, first TCP windows, inter-arrival time sums, SYN / SYN-ACK / ACK timestamps, FIN and RST flags.
- **A flow is emitted** when: idle for 5 seconds, or active for 15 seconds (emit and start a fresh record), or FIN/RST has been seen in both directions plus 1 second, or on shutdown. A timer task checks every second.
- Compute the LCFS features exactly as defined in Phase 2.2. The five `ct_*` features are computed at emission time over the previous 100 emitted flows (including this one).
- Unit tests (`tests/test_flows.py`) using hand-built Scapy packets: a 3-packet TCP handshake must give `spkts`, `dpkts`, `sbytes`, `dbytes`, `synack`, `ackdat`, `dur` with the expected values; a UDP request/response must give `tcprtt = 0`; ten flows from one source to ten ports must give `ct_src_dport_ltm` and `ct_dst_src_ltm` values that increase as expected.

### 7.3 Calibration (`backend/app/live/calibrate.py`)
- `POST /api/live/calibrate {"seconds": 90}`: during calibration collect live flows (minimum 300 flows; extend automatically until reached) and show progress in the UI (*"Learning this network… 212 / 300 flows"*). Tell the presenter to browse normally during this time and **not run any attack**.
- At the end fit two **baseline models** on the calibration flows, using the same preprocessor: an Isolation Forest (200 trees) and a small autoencoder (same architecture as `ae`, 20 epochs). Hold out the last 20% of calibration flows; set each baseline threshold at the 99th percentile of its held-out scores.
- Live verdict: **flagged if both baseline models vote "abnormal"**. The six lab models are scored and displayed as advisory votes. Severity: `notice` if both baselines vote; `warning` if in addition at least k lab models agree; `frontpage` if an incident has at least 50 flows or both conditions hold for 20 seconds.
- Before calibration completes, do not raise alerts: the headline says *"Not yet briefed — learn this network first"* and the Editor's Desk highlights the `Learn this network` control.
- Live attack category (no labels exist): a rule — at least 20 distinct destination ports from one source within 10 seconds → `Possible scan`; at least 100 flows to one destination within 10 seconds → `Possible flood`; otherwise `Unusual traffic`.
- The Model Desk in Live mode shows the two baseline rows first (labelled `LOCAL BASELINE`), then the six lab rows greyed with the tag `LAB`.

### 7.4 Parity check (`scripts/check_capture.py`)
Captures for 20 seconds, builds flows, then prints a table comparing the percentiles (median and 90th) of each live feature with the training-set medians. Flag any feature whose live median differs by more than 1,000× from training (a likely unit mistake, such as seconds versus milliseconds). Show the output and fix unit mistakes before continuing.

### 7.5 Safe attack simulators (for demonstrations on the presenter's own devices only)
Write `scripts/simulate_scan.py` and `scripts/simulate_burst.py`:
- `simulate_scan.py <target-ip>`: a plain TCP connect scan of ports 1–1,500 with a short timeout and small concurrency.
- `simulate_burst.py <target-ip> <port>`: a burst of short HTTP GET requests (for example 400 requests over 10 seconds) to a simple web server started on the target with `python -m http.server`.
- **Safety guards:** both scripts refuse to run unless the target is a private address (10.x, 172.16–31.x, 192.168.x), print a warning, and require the user to type `YES` to confirm they own the target and are allowed to test it. They never accept a hostname.
- Traffic from a machine to its **own** IP address is delivered internally and never reaches the network card, so it will not be captured. Run the simulators from a **second device** (a teammate's laptop) against the presenter's laptop, on the same network.
- Equivalent without the scripts, from a second device: `nmap -sS -p 1-1500 <presenter-ip>` (if nmap is installed).

**VERIFY 7:**
- `python scripts/check_capture.py` runs and prints a parity table with no unit mismatches.
- `pytest tests/test_flows.py` passes.
- With the capture running as Administrator: browse a few sites during calibration; then run `simulate_scan.py` from another device; show that an incident appears with the headline *"Scan under way from {ip}"* (or the live equivalent) and that it did not appear before the scan.
- If capture is impossible on this machine, record exactly why in `PROGRESS.md`, make sure the UI degrades gracefully, and stop. Archive mode is the deliverable.

---

## Phase 8 — Polish, reliability and handover

Do:
1. **`run.py`**: one command (`python run.py`) starts Uvicorn on `127.0.0.1:8000` and opens the browser. It prints whether artefacts exist and tells the user to run `python -m ml.train` if not.
2. **`scripts/preflight.py`**: a checklist that prints green/red for: Python version; artefacts present; fonts present and valid; D3 present; port 8000 free; the scoring latency; and (for Live) admin rights and Npcap. Run this before presenting.
3. **Soak test:** run the `everything` scenario at 16× for 10 minutes; the server's memory must stay flat (ring buffers) and the browser must not slow down. Report the measurements.
4. **Print stylesheet:** `@media print` makes the Front Page print as a clean one-page black-and-white broadsheet (hide controls, ticker and drawer; keep masthead, headline, chart, dispatches). A small "Print this edition" text link calls `window.print()`.
5. **README.md:** what the project is, setup commands, training command, run command, the demo steps, the file layout, a short "how the models were evaluated" section, and credits (the UNSW-NB15 dataset and its papers; cite them as the dataset page requests).
6. **Tests:** features, incident grouping, flow builder, results-schema validation. `pytest` must pass.
7. Final read-through of every user-visible string for typos and for UK English spelling (colour, behaviour, normalise, analyse).

**VERIFY 8:** `python scripts/preflight.py` is all green; `pytest` passes; fresh-clone test: delete `.venv`, follow only the README, and confirm the project runs. Tag `v2-final`.

---

## 9. If you are running late (cut line)

Cut in this order, never cutting a phase's VERIFY step for what remains:
1. Live mode (Phase 7) — present Archive mode and describe live capture as future work.
2. The print stylesheet, presentation-mode polish, the soak test.
3. On the Model Review page: confusion-matrix small multiples and the ensemble chart (keep the scoreboard, the ROC chart and the heatmap).
4. Margin annotations on the chart (keep the ledger and headline).
5. The autoencoder's PyTorch version → the scikit-learn fallback.
6. Last resort: reduce the six models to four by dropping Logistic Regression and the MLP. Keep Random Forest, Histogram Gradient Boosting, Isolation Forest and the Autoencoder, so the comparison still covers classical vs deep and supervised vs unsupervised. Change "k of 6" to "k of 4" everywhere (default k = 2).

Never cut: the data download check, the leakage audit, the held-out evaluation, the offline fonts/assets, and the honest Limitations text.

---

## 10. Honest limitations (copy these onto the Methods page and say them in the presentation)

1. **Old, lab-made data.** UNSW-NB15 was generated in a lab in 2015. Good results on it do not prove the system would work on today's internet.
2. **Distribution shift.** Models trained on lab traffic behave differently on real traffic. That is why Live mode learns a local baseline and shows the lab models as advisory.
3. **Flow features only.** We analyse conversation statistics, not packet contents, so we cannot see inside encrypted traffic or detect attacks that look statistically normal.
4. **Detection, not prevention.** The system alerts; it does not block anything.
5. **Synthetic addresses in Archive mode.** The public CSV has no IP addresses; the ones shown are generated for display.
6. **A 5% false-positive allowance is large.** On a busy network it would still produce a lot of false alarms. We use it to compare models fairly, not as a deployable setting; the "k of 6 models agree" rule reduces noise but does not remove it.
7. **Unsupervised models are weaker on this dataset.** That is an honest result, not a bug.
8. **Live mode is a demonstration.** Short baseline, single interface, no persistence, not hardened for production.

---

## 11. Demo script — 6 minutes (for the presenter)

| Time | What you do | What you say (gist) |
|---|---|---|
| 0:00 | Slide or Methods page | The problem: signature-based tools miss new attacks and drown people in false alarms. We built a system that learns what is abnormal. |
| 0:40 | Front Page, scenario *Quiet Tuesday*, 4× | This is WIREDESK. The wire is the traffic; the headline says what is happening now. Six models vote on every flow. |
| 1:30 | Switch to *Scanner at the Gate* | Watch the headline change and the red bite in the chart. The margin note was written by the system. |
| 2:15 | Click the dispatch | Why it was flagged: this source touched 180 ports in 18 seconds. Five of six models agreed. Ground truth confirms it. |
| 3:00 | Model Review | We compared six algorithms fairly: same data, same 5% false-alarm allowance. Show the scoreboard, then the "who catches what" heatmap. |
| 4:00 | (If Phase 7 done) Live wire → *Learn this network* → teammate runs the scan | Same pipeline on real packets. It learned our network for 90 seconds, then caught the scan. |
| 5:00 | Methods page, Limitations | What this does not do and what we would do next. |
| 5:40 | Close | Future work: more recent datasets such as CIC-IDS2017, explainability, response automation. |

**Backup:** record a 2-minute screen capture of the Archive demo the night before and keep it on the desktop. If anything fails on stage, play it and keep talking.

---

## 12. Questions the examiners will probably ask (prepare answers)

- *Why UNSW-NB15?* More modern than KDD/NSL-KDD, a published train/test split, manageable size, freely available for academic use.
- *Why not just report accuracy?* Attacks are rarer than normal traffic on real networks; accuracy can look high while missing attacks. We report precision, recall, F1, false-positive rate and AUC.
- *How do you avoid cheating?* Preprocessor and thresholds are fit on training/validation only; the test set is used once for the final numbers; label-like columns are excluded (leakage audit).
- *Is this really real-time?* The pipeline scores batches every 250 ms and measures its own latency (shown in the footer). Live mode builds flows after a short timeout, so detection delay is a few seconds.
- *Why six models and a vote?* Different models fail differently; agreement reduces false alarms; the Model Review shows what each one catches.
- *What about new attacks?* The unsupervised models and the local baseline are meant for that; they are weaker on this dataset, and we say so.
- *What are the false alarms in Live mode?* Explain domain shift and the baseline approach.
- *What would you do next?* Newer datasets, explainability (SHAP), alert triage, automatic response, deployment on a mirror port.

---

## 13. Definition of done

- [ ] `python -m ml.train` reproduces `results.json`; no leakage; thresholds set on validation only
- [ ] `python run.py` opens the Front Page with no console errors, fully offline
- [ ] All four scenarios run; headline, chart annotations, ledger, Model Desk and drawer all work
- [ ] Model Review and Methods pages populated from `results.json`, numbers verified
- [ ] Screenshots reviewed against the anti-slop list in 5.1
- [ ] `pytest` passes; `scripts/preflight.py` all green
- [ ] README lets a stranger run it from a fresh clone
- [ ] Limitations stated on the Methods page
- [ ] (Stretch) Live wire captures, calibrates and flags a scan from a second device
- [ ] Backup screen recording saved

---

## 14. References

- UNSW-NB15 dataset page and licence/citation requirements: `https://research.unsw.edu.au/projects/unsw-nb15-dataset` (cite Moustafa & Slay, MilCIS 2015, and the other papers listed on the page).
- Hugging Face mirrors used for download: `https://huggingface.co/datasets/Mouwiya/UNSW-NB15`, `https://huggingface.co/datasets/Mireu-Lab/UNSW-NB15`.
- Cloudflare Radar: `https://radar.cloudflare.com`; its attack maps and Sankey diagrams: `https://blog.cloudflare.com/attack-maps-now-available-on-radar`.
- Plausible Analytics (single-page, annotated, real-time dashboard): `https://plausible.io`.
- The Pudding: `https://pudding.cool` · Our World in Data: `https://ourworldindata.org` · FT Visual Vocabulary: `https://github.com/Financial-Times/chart-doctor/tree/main/visual-vocabulary`.
- Flask + WebSocket + Scapy live packet viewer (technical pattern only): `https://github.com/kwilck/PacketMonitor`.
- Scapy on Windows needs Npcap in WinPcap API-compatible mode: `https://npcap.com`.
