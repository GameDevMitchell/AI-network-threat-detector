/**
 * Methods view (#/methods) — "how this was made".
 * Explains the problem, dataset, LCFS feature set, excluded features,
 * six detectors, evaluation protocol, pipeline diagram, stack versions,
 * and honest limitations from PLAN.md Section 10.
 */

import { getState, setResults } from "../store.js";

const LCFS_DEFINITIONS = [
  ["dur", "Last packet time minus first packet time", "seconds"],
  ["spkts, dpkts", "Packet counts source→destination and destination→source", "count"],
  ["sbytes, dbytes", "IP byte counts source→destination and reverse", "bytes"],
  ["rate", "(spkts + dpkts − 1) / dur (0 when dur = 0)", "packets/s"],
  ["sttl, dttl", "IP time-to-live of the first packet in each direction", "hops"],
  ["sload, dload", "sbytes·8 / dur and dbytes·8 / dur (0 when dur = 0)", "bits/s"],
  ["sinpkt, dinpkt", "Mean inter-arrival time between packets per direction", "milliseconds"],
  ["swin, dwin", "First advertised TCP window size per direction (0 if non-TCP)", "bytes"],
  ["tcprtt", "synack + ackdat (0 if non-TCP or incomplete handshake)", "seconds"],
  ["synack", "Time elapsed between TCP SYN and SYN-ACK", "seconds"],
  ["ackdat", "Time elapsed between TCP SYN-ACK and final ACK", "seconds"],
  ["smean, dmean", "Mean IP packet size in each direction", "bytes"],
  ["ct_srv_src", "Flows in last 100 sharing service and source IP", "count"],
  ["ct_dst_ltm", "Flows in last 100 sharing destination IP", "count"],
  ["ct_src_dport_ltm", "Flows in last 100 sharing source IP and destination port", "count"],
  ["ct_dst_sport_ltm", "Flows in last 100 sharing destination IP and source port", "count"],
  ["ct_dst_src_ltm", "Flows in last 100 sharing source and destination IP", "count"],
  ["proto (cat)", "Collapsed transport protocol: tcp, udp, icmp, other", "category"],
  ["service (cat)", "Mapped from destination port (12 common ports) or '-'", "category"],
];

const EXCLUDED_FEATURES = [
  ["id", "Row identifier — would leak dataset ordering."],
  ["attack_cat, label", "Ground-truth targets — including them would be direct label leakage."],
  ["state", "Argus connection-state flags cannot be replicated identically from raw packet capture."],
  ["stcpb, dtcpb", "TCP base sequence numbers — an artefact of synthetic lab traffic generation."],
  ["sloss, dloss, sjit, djit", "Argus loss and jitter counters are sensitive to capture-tool implementation."],
  ["trans_depth, response_body_len, is_ftp_login, ct_ftp_cmd, ct_flw_http_mthd", "Deep packet inspection / application-layer fields absent from encrypted flows."],
  ["is_sm_ips_ports, ct_state_ttl, ct_src_ltm, ct_srv_dst", "Derived from excluded Argus states or redundant window counters outside the 24-feature LCFS."],
];

const MODEL_DESCRIPTIONS = [
  ["Logistic Regression", "Fits a linear weighted boundary across the scaled flow features to output an attack probability."],
  ["Random Forest", "Combines 300 bootstrapped decision trees voting together to capture non-linear feature interactions."],
  ["Histogram Gradient Boosting", "Builds 300 sequential binned trees, each correcting residual errors left by earlier trees."],
  ["MLP Neural Network", "A two-hidden-layer PyTorch network (64 → 32 → 1 with ReLU and 0.2 dropout) trained with binary cross-entropy."],
  ["Isolation Forest", "Trained solely on normal traffic; flags flows that isolate near the root of 200 random partition trees."],
  ["Autoencoder", "Trained solely on normal traffic to compress (41 → 32 → 12) and reconstruct flows; high reconstruction error signals anomaly."],
  ["Multi-class Random Forest", "Auxiliary 10-class Random Forest used strictly to name the likely attack family after a flow is flagged."],
];

const HONEST_LIMITATIONS = [
  ["Old, lab-made data.", "UNSW-NB15 was generated in a lab in 2015. Good results on it do not prove the system would work on today's internet."],
  ["Distribution shift.", "Models trained on lab traffic behave differently on real traffic. That is why Live mode learns a local baseline and shows lab models as advisory."],
  ["Flow features only.", "We analyse conversation statistics, not packet contents, so we cannot see inside encrypted traffic or detect attacks that look statistically normal."],
  ["Detection, not prevention.", "The system alerts; it does not block anything."],
  ["Synthetic addresses in Archive mode.", "The public CSV has no IP addresses; the ones shown are generated for display."],
  ["A 5% false-positive allowance is large.", "On a busy network it would still produce many false alarms. We use it to compare models fairly, not as a deployable setting; k-of-6 voting reduces noise but does not remove it."],
  ["Unsupervised models are weaker on this dataset.", "That is an honest result, not a bug."],
  ["Live mode is a demonstration.", "Short baseline, single interface, no persistence, not hardened for production."],
];

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function buildArchitectureSvg() {
  const svgNS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(svgNS, "svg");
  svg.setAttribute("class", "arch-svg");
  svg.setAttribute("viewBox", "0 0 1120 110");

  const defs = document.createElementNS(svgNS, "defs");
  const marker = document.createElementNS(svgNS, "marker");
  marker.setAttribute("id", "arch-arrow");
  marker.setAttribute("viewBox", "0 0 10 10");
  marker.setAttribute("refX", "8");
  marker.setAttribute("refY", "5");
  marker.setAttribute("markerWidth", "6");
  marker.setAttribute("markerHeight", "6");
  marker.setAttribute("orient", "auto");
  const poly = document.createElementNS(svgNS, "path");
  poly.setAttribute("d", "M 0 1 L 8 5 L 0 9 z");
  poly.setAttribute("fill", "#1A1814");
  marker.appendChild(poly);
  defs.appendChild(marker);
  svg.appendChild(defs);

  const stages = [
    ["Packets or CSV", "Test split / Sniffer"],
    ["Flow builder", "Bidirectional stats"],
    ["Feature set", "26 LCFS → 41 dims"],
    ["6 models", "4 sup + 2 unsup"],
    ["Voting", "k-of-6 agreement"],
    ["Incidents", "10s source ledger"],
    ["WebSocket", "250ms / 1s stream"],
    ["Front Page", "Broadsheet UI"],
  ];

  const boxW = 118;
  const gap = 22;
  stages.forEach(([title, sub], idx) => {
    const x = 6 + idx * (boxW + gap);
    const y = 18;
    const h = 68;
    const highlight = idx === 3 || idx === 4;

    const rect = document.createElementNS(svgNS, "rect");
    rect.setAttribute("x", String(x));
    rect.setAttribute("y", String(y));
    rect.setAttribute("width", String(boxW));
    rect.setAttribute("height", String(h));
    rect.setAttribute("fill", highlight ? "#EAE3D2" : "#F3EEE3");
    rect.setAttribute("stroke", highlight ? "#D8402A" : "#1A1814");
    rect.setAttribute("stroke-width", highlight ? "2" : "1.2");
    svg.appendChild(rect);

    const t1 = document.createElementNS(svgNS, "text");
    t1.setAttribute("x", String(x + boxW / 2));
    t1.setAttribute("y", String(y + 28));
    t1.setAttribute("text-anchor", "middle");
    t1.setAttribute("font-family", "Fraunces, Georgia, serif");
    t1.setAttribute("font-weight", "700");
    t1.setAttribute("font-size", "13");
    t1.setAttribute("fill", "#1A1814");
    t1.textContent = title;
    svg.appendChild(t1);

    const t2 = document.createElementNS(svgNS, "text");
    t2.setAttribute("x", String(x + boxW / 2));
    t2.setAttribute("y", String(y + 48));
    t2.setAttribute("text-anchor", "middle");
    t2.setAttribute("font-family", "JetBrains Mono, monospace");
    t2.setAttribute("font-size", "9.5");
    t2.setAttribute("fill", "#4B463C");
    t2.textContent = sub;
    svg.appendChild(t2);

    if (idx < stages.length - 1) {
      const line = document.createElementNS(svgNS, "line");
      line.setAttribute("x1", String(x + boxW));
      line.setAttribute("y1", String(y + h / 2));
      line.setAttribute("x2", String(x + boxW + gap - 2));
      line.setAttribute("y2", String(y + h / 2));
      line.setAttribute("stroke", "#1A1814");
      line.setAttribute("stroke-width", "1.4");
      line.setAttribute("marker-end", "url(#arch-arrow)");
      svg.appendChild(line);
    }
  });

  return svg;
}

export function mount(container) {
  container.textContent = "";
  const page = el("article", "article-page");
  container.appendChild(page);

  async function loadAndRender() {
    let st = getState();
    let results = st.results;
    let deps = st.dependencies || [];

    if (!results) {
      const r = await fetch("/api/results");
      if (r.ok) {
        results = await r.json();
        setResults(results);
      }
    }
    if (!deps.length) {
      const s = await fetch("/api/state");
      if (s.ok) {
        const snap = await s.json();
        deps = snap.dependencies || [];
      }
    }

    page.textContent = "";

    const header = el("header", "article-header");
    header.append(
      el("div", "section-label", "METHODS"),
      el("h2", "article-headline", "How WIREDESK reads the wire"),
      el(
        "p",
        "article-standfirst",
        "One live-compatible feature contract, six detectors calibrated on validation-normal traffic, and a transparent voting desk."
      )
    );
    page.appendChild(header);

    const layout = el("div", "methods-layout");

    // Problem & Dataset
    const prose1 = el("div", "methods-prose");
    prose1.appendChild(el("h3", "", "The problem"));
    prose1.appendChild(
      el(
        "p",
        "",
        "Signature-based intrusion tools recognise yesterday's known exploits and miss subtle variations, while naive anomaly detectors bury operators in false alarms. WIREDESK replaces single-model black boxes with six contrasting detectors running side by side over the same flow statistics."
      )
    );

    const ds = (results && results.dataset) || { name: "UNSW-NB15", train_rows: 175341, test_rows: 82332 };
    prose1.appendChild(el("h3", "", "The dataset"));
    prose1.appendChild(
      el(
        "p",
        "",
        `Models are trained and evaluated on the official ${ds.name} partition: ${Number(ds.train_rows).toLocaleString("en-GB")} training flows (31.94% normal, 68.06% attack across nine attack families) and ${Number(ds.test_rows).toLocaleString("en-GB")} held-out testing flows (44.94% normal, 55.06% attack). The training CSV is split 85/15 stratified on label (seed 42); the testing CSV is touched only once for final evaluation and Archive replay.`
      )
    );

    prose1.appendChild(el("h3", "", "Evaluation protocol"));
    prose1.appendChild(
      el(
        "p",
        "",
        "The scikit-learn ColumnTransformer (log1p on 20 heavy-tailed features, StandardScaler on all 24 numerics, and OneHotEncoder on proto and service) is fitted strictly on the 85% training split. Each detector's decision threshold is set on the 15% validation-normal flows so its validation false-positive rate is 5%. No hyper-parameter or threshold is tuned on the testing set."
      )
    );

    const margin1 = el(
      "aside",
      "methods-margin-note",
      "Because the public CSV omits IP addresses, Archive replay assigns synthetic documentation-range addresses (10.20.0.x and 203.0.113.x) for display."
    );
    layout.append(prose1, margin1);

    // Architecture SVG (wide)
    const archBlock = el("section", "methods-wide review-section");
    archBlock.appendChild(el("h2", "section-label", "SYSTEM ARCHITECTURE"));
    archBlock.appendChild(buildArchitectureSvg());
    layout.appendChild(archBlock);

    // LCFS Table (wide)
    const lcfsBlock = el("section", "methods-wide review-section");
    lcfsBlock.appendChild(el("h2", "section-label", "THE LIVE-COMPATIBLE FEATURE SET (24 NUMERIC + 2 CATEGORICAL)"));
    const lcfsTable = el("table", "methods-table");
    const lHead = document.createElement("thead");
    const lHr = document.createElement("tr");
    ["Feature", "Meaning", "Unit"].forEach((t) => lHr.appendChild(el("th", "", t)));
    lHead.appendChild(lHr);
    const lBody = document.createElement("tbody");
    for (const [feat, desc, unit] of LCFS_DEFINITIONS) {
      const tr = document.createElement("tr");
      tr.append(el("td", "mono", feat), el("td", "", desc), el("td", "mono", unit));
      lBody.appendChild(tr);
    }
    lcfsTable.append(lHead, lBody);
    const lWrap = el("div", "scoreboard-wrap");
    lWrap.appendChild(lcfsTable);
    lcfsBlock.appendChild(lWrap);

    lcfsBlock.appendChild(el("h3", "", "Deliberately excluded columns"));
    const exTable = el("table", "methods-table");
    const eHead = document.createElement("thead");
    const eHr = document.createElement("tr");
    ["Excluded column(s)", "Reason"].forEach((t) => eHr.appendChild(el("th", "", t)));
    eHead.appendChild(eHr);
    const eBody = document.createElement("tbody");
    for (const [cols, reason] of EXCLUDED_FEATURES) {
      const tr = document.createElement("tr");
      tr.append(el("td", "mono", cols), el("td", "", reason));
      eBody.appendChild(tr);
    }
    exTable.append(eHead, eBody);
    const eWrap = el("div", "scoreboard-wrap");
    eWrap.appendChild(exTable);
    lcfsBlock.appendChild(eWrap);
    layout.appendChild(lcfsBlock);

    // Six models & Technology
    const prose2 = el("div", "methods-prose");
    prose2.appendChild(el("h3", "", "The detectors"));
    const mList = el("ul", "methods-list");
    for (const [name, desc] of MODEL_DESCRIPTIONS) {
      const li = document.createElement("li");
      li.append(el("strong", "", `${name}: `), document.createTextNode(desc));
      mList.appendChild(li);
    }
    prose2.appendChild(mList);

    prose2.appendChild(el("h3", "", "Technology stack (from requirements.txt)"));
    const depTable = el("table", "methods-table");
    const dHead = document.createElement("thead");
    const dHr = document.createElement("tr");
    ["Package", "Version"].forEach((t) => dHr.appendChild(el("th", "", t)));
    dHead.appendChild(dHr);
    const dBody = document.createElement("tbody");
    for (const d of deps) {
      const tr = document.createElement("tr");
      tr.append(el("td", "mono", d.package), el("td", "mono", d.version));
      dBody.appendChild(tr);
    }
    const d3Row = document.createElement("tr");
    d3Row.append(el("td", "mono", "d3 (vendored offline)"), el("td", "mono", "7.9.0"));
    dBody.appendChild(d3Row);
    depTable.append(dHead, dBody);
    const dWrap = el("div", "scoreboard-wrap");
    dWrap.appendChild(depTable);
    prose2.appendChild(dWrap);

    prose2.appendChild(el("h3", "", "Honest limitations"));
    const limList = el("ul", "methods-list");
    for (const [lead, body] of HONEST_LIMITATIONS) {
      const li = document.createElement("li");
      li.append(el("strong", "", `${lead} `), document.createTextNode(body));
      limList.appendChild(li);
    }
    prose2.appendChild(limList);

    const margin2 = el(
      "aside",
      "methods-margin-note",
      "Training, Archive replay, and Live capture all call flows_to_matrix() so preprocessing behaviour cannot diverge."
    );
    layout.append(prose2, margin2);

    page.appendChild(layout);
  }

  loadAndRender();
  return () => {};
}
