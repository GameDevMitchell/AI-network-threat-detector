/**
 * WIREDESK main application controller: hash routing, masthead chrome,
 * Editor's Desk controls, keyboard shortcuts, and the Dispatch Drawer.
 */

import { renderDumbbell } from "./charts/dumbbell.js";
import { getState, selectIncident, setInterfaces, setResults, subscribe } from "./store.js";
import { mount as mountFront } from "./views/frontpage.js";
import { mount as mountMethods } from "./views/methods.js";
import { mount as mountReview } from "./views/review.js";
import { connectWire, sendControl } from "./ws.js";

const ROUTES = {
  "#/front": mountFront,
  "#/review": mountReview,
  "#/methods": mountMethods,
};

let currentUnmount = null;
let currentRoute = null;
let toastTimer = null;
let lastIfaceSig = "";

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function formatTime(epochSec) {
  return new Date(Number(epochSec) * 1000).toTimeString().slice(0, 8);
}

function formatLongDate() {
  return new Date().toLocaleDateString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  });
}

function renderRoute() {
  let hash = window.location.hash || "#/front";
  if (!ROUTES[hash]) hash = "#/front";
  if (hash === currentRoute) return;

  if (currentUnmount) {
    currentUnmount();
    currentUnmount = null;
  }

  currentRoute = hash;
  const appMain = document.getElementById("app-main");
  currentUnmount = ROUTES[hash](appMain);

  document.getElementById("nav-front").classList.toggle("is-active", hash === "#/front");
  document.getElementById("nav-review").classList.toggle("is-active", hash === "#/review");
  document.getElementById("nav-methods").classList.toggle("is-active", hash === "#/methods");
}

function syncInterfaceOptions(interfaces, selectedIface) {
  const selectEl = document.getElementById("iface-select");
  if (!selectEl) return;
  const list = Array.isArray(interfaces) ? interfaces : [];
  const sig = list.map((item) => `${item.name}:${item.ipv4}`).join("|");
  if (sig !== lastIfaceSig) {
    lastIfaceSig = sig;
    selectEl.textContent = "";
    for (const item of list) {
      const opt = document.createElement("option");
      opt.value = item.name;
      opt.textContent = `${item.friendly} (${item.ipv4})`;
      selectEl.appendChild(opt);
    }
  }
  if (selectedIface) {
    selectEl.value = selectedIface;
  }
}

function renderChrome(st) {
  // STOP PRESS banner
  const stopPress = document.getElementById("stop-press");
  stopPress.classList.toggle("is-visible", !st.connected);

  // Masthead
  document.getElementById("masthead-edition").textContent = `Vol. I · Edition ${st.settings.edition}`;
  const condEl = document.getElementById("conditions-word");
  condEl.textContent = st.conditions;
  condEl.className = "conditions-word";
  if (st.conditions === "STORMY") condEl.classList.add("is-stormy");
  else if (st.conditions === "UNSETTLED") condEl.classList.add("is-unsettled");

  const isLive = st.settings.mode === "live";
  const badge = document.getElementById("mode-badge");
  badge.classList.toggle("is-live", isLive);
  document.getElementById("mode-badge-text").textContent = isLive ? "LIVE WIRE" : "ARCHIVE";

  // Editor's Desk controls
  document.getElementById("mode-archive-btn").classList.toggle("is-active", !isLive);
  document.getElementById("mode-live-btn").classList.toggle("is-active", isLive);
  document.getElementById("archive-controls").hidden = isLive;
  document.getElementById("live-controls").hidden = !isLive;
  document.getElementById("scenario-select").value = st.settings.scenario;
  document.getElementById("play-pause-btn").textContent = st.settings.running ? "Pause" : "Start";
  document.getElementById("k-value").textContent = String(st.settings.k);
  document.getElementById("k-suffix").textContent = isLive
    ? "of 6 lab models agree"
    : "of 6 models agree";

  const live = st.settings.live || {};
  syncInterfaceOptions(st.interfaces, live.iface);

  const learnBtn = document.getElementById("learn-btn");
  const calStatus = document.getElementById("calibrate-status");
  if (learnBtn && calStatus) {
    const phase = live.phase || "uncalibrated";
    learnBtn.classList.toggle("is-highlighted", isLive && phase === "uncalibrated");
    if (phase === "calibrating") {
      const collected = Number(live.collected_flows || 0);
      const minFlows = Number(live.min_flows || 300);
      const elapsed = Number(live.elapsed_seconds || 0);
      const target = Number(live.target_seconds || 90);
      learnBtn.disabled = true;
      learnBtn.textContent = "Learning…";
      calStatus.hidden = false;
      calStatus.textContent = `Learning this network… ${collected} / ${minFlows} flows (${elapsed}s / ${target}s)`;
    } else if (phase === "calibrated") {
      learnBtn.disabled = false;
      learnBtn.textContent = "Re-learn network (90 s)";
      calStatus.hidden = false;
      calStatus.textContent = "Baseline learned";
    } else {
      learnBtn.disabled = false;
      learnBtn.textContent = "Learn this network (90 s)";
      calStatus.hidden = true;
      calStatus.textContent = "";
    }
  }

  document.querySelectorAll(".speed-btn").forEach((btn) => {
    btn.classList.toggle("is-active", Number(btn.dataset.speed) === Number(st.settings.speed));
  });

  const errEl = document.getElementById("desk-error");
  if (st.settings.errors && st.settings.errors.length) {
    errEl.hidden = false;
    errEl.textContent = st.settings.errors.join(" · ");
  } else {
    errEl.hidden = true;
    errEl.textContent = "";
  }

  // Footer status
  document.getElementById("footer-ws").textContent = st.connected
    ? "wire: live socket"
    : "wire: reconnecting…";
  document.getElementById("footer-latency").textContent = `latency ${Math.round(st.meanLatencyMs)} ms`;
  document.getElementById("footer-synthetic").hidden = isLive;
  document.getElementById("footer-synthetic-sep").hidden = isLive;
}

function plural(n, singular, pluralWord = null) {
  return Number(n) === 1 ? singular : (pluralWord || `${singular}s`);
}

function buildLede(inc, isLive = false) {
  const startStr = formatTime(inc.start);
  const endStr = formatTime(inc.end);
  const agreeWord = isLive
    ? `Both local baselines flagged this (${inc.peak_vote_count} of 6 lab models concur)`
    : `${inc.peak_vote_count} of 6 models agree`;
  const portWord = plural(inc.distinct_dst_ports, "port");
  const connWord = plural(inc.flow_count, "connection");
  const flowWord = plural(inc.flow_count, "flow");
  if (inc.category === "Reconnaissance" || inc.category === "Possible scan" || inc.distinct_dst_ports >= 20) {
    return `Between ${startStr} and ${endStr}, ${inc.src} touched ${inc.distinct_dst_ports} distinct ${portWord} across ${inc.flow_count} ${connWord} on ${inc.dst_primary}. ${agreeWord} — it reads like a port scan.`;
  }
  if (inc.category === "DoS" || inc.category === "Possible flood") {
    return `Between ${startStr} and ${endStr}, ${inc.src} drove ${inc.flow_count} high-rate ${flowWord} toward ${inc.dst_primary}. ${agreeWord}; this deviates sharply from baseline traffic.`;
  }
  return `Between ${startStr} and ${endStr}, ${inc.src} generated ${inc.flow_count} suspect ${inc.category} ${flowWord} toward ${inc.dst_primary}. ${agreeWord} this behaviour is abnormal.`;
}

function renderDrawer(st) {
  const drawer = document.getElementById("dispatch-drawer");
  const backdrop = document.getElementById("drawer-backdrop");
  const content = document.getElementById("drawer-content");

  const inc = st.selectedIncidentId == null
    ? null
    : st.incidents.find((item) => item.id === st.selectedIncidentId);

  if (!inc) {
    drawer.classList.remove("is-open");
    backdrop.classList.remove("is-open");
    drawer.setAttribute("aria-hidden", "true");
    return;
  }

  drawer.classList.add("is-open");
  backdrop.classList.add("is-open");
  drawer.setAttribute("aria-hidden", "false");
  content.textContent = "";

  // Top header
  const top = el("div", "drawer-top");
  const topLeft = el("div");
  topLeft.appendChild(el("span", "mono-num", `DISPATCH NO. ${inc.id} `));
  const stamp = el(
    "span",
    `severity-stamp is-${inc.severity}`,
    inc.severity === "frontpage" ? "FRONT PAGE" : inc.severity.toUpperCase()
  );
  topLeft.appendChild(stamp);

  const closeBtn = el("button", "drawer-close", "×");
  closeBtn.type = "button";
  closeBtn.setAttribute("aria-label", "Close dispatch drawer");
  closeBtn.addEventListener("click", () => selectIncident(null));
  top.append(topLeft, closeBtn);

  const isLive = st.settings.mode === "live";
  const title = el("h2", "drawer-title", `${inc.category} · ${inc.src} → ${inc.dst_primary}`);
  const timeRange = el(
    "div",
    "drawer-time",
    `${formatTime(inc.start)} – ${formatTime(inc.end)} · ${inc.flow_count} ${plural(inc.flow_count, "flow")} · ${inc.distinct_dst_ports} destination ${plural(inc.distinct_dst_ports, "port")}`
  );
  const lede = el("p", "drawer-lede", buildLede(inc, isLive));
  const note = el("p", "drawer-note", inc.annotation);
  content.append(top, title, timeRange, lede, note);

  // Why it was flagged (dumbbell mini-charts)
  const whySec = el("div", "drawer-section");
  whySec.appendChild(el("h3", "section-label", "WHY IT WAS FLAGGED"));
  for (const w of inc.why || []) {
    const row = el("div", "dumbbell-row");
    const meta = el("div", "dumbbell-meta");
    const sign = w.z >= 0 ? "+" : "";
    meta.append(
      el("span", "", w.feature),
      el("span", "", `z = ${sign}${Number(w.z).toFixed(2)}σ`)
    );
    const chartBox = el("div");
    renderDumbbell(chartBox, w);
    row.append(meta, chartBox);
    whySec.appendChild(row);
  }
  content.appendChild(whySec);

  // How each model voted
  const votesSec = el("div", "drawer-section");
  votesSec.appendChild(el("h3", "section-label", "HOW EACH MODEL VOTED"));
  const vTable = el("table", "drawer-table");
  const vHead = document.createElement("thead");
  const vTr = document.createElement("tr");
  ["Detector", "Latest score", "Threshold", "Vote"].forEach((col) => {
    const th = document.createElement("th");
    th.textContent = col;
    vTr.appendChild(th);
  });
  vHead.appendChild(vTr);
  const vBody = document.createElement("tbody");
  const modelList = isLive
    ? [...(st.baselineModels || []), ...(st.models || [])]
    : (st.models || []);
  for (const model of modelList) {
    const tr = document.createElement("tr");
    const score = Number((inc.latest_scores && inc.latest_scores[model.id]) || 0);
    const voted = Boolean(inc.votes && inc.votes[model.id]);
    const label = isLive && model.role !== "baseline" ? `${model.name} (lab)` : model.name;
    tr.append(
      el("td", "", label),
      el("td", "", score.toFixed(4)),
      el("td", "", Number(model.threshold || 0).toFixed(4)),
      el("td", "", voted ? "FLAG" : "pass")
    );
    vBody.appendChild(tr);
  }
  vTable.append(vHead, vBody);
  votesSec.appendChild(vTable);
  content.appendChild(votesSec);

  // Sample flows
  const sampleSec = el("div", "drawer-section");
  sampleSec.appendChild(el("h3", "section-label", "SAMPLE FLOWS"));
  const sTable = el("table", "drawer-table");
  const sHead = document.createElement("thead");
  const sTr = document.createElement("tr");
  ["Source → Dest", "Svc", "Pkts", "Bytes", "Dur"].forEach((col) => {
    const th = document.createElement("th");
    th.textContent = col;
    sTr.appendChild(th);
  });
  sHead.appendChild(sTr);
  const sBody = document.createElement("tbody");
  for (const f of (inc.sample_flows || []).slice(0, 5)) {
    const tr = document.createElement("tr");
    const feats = f.features || {};
    const pkts = Math.round(Number(feats.spkts || 0) + Number(feats.dpkts || 0));
    const bytes = Math.round(Number(feats.sbytes || 0) + Number(feats.dbytes || 0));
    const dur = Number(feats.dur || 0).toFixed(3);
    tr.append(
      el("td", "", `${f.src}→${f.dst}:${f.dport}`),
      el("td", "", f.service || f.proto || "-"),
      el("td", "", String(pkts)),
      el("td", "", String(bytes)),
      el("td", "", `${dur}s`)
    );
    sBody.appendChild(tr);
  }
  sTable.append(sHead, sBody);
  sampleSec.appendChild(sTable);
  content.appendChild(sampleSec);

  // Ground truth (Archive mode only)
  if (st.settings.mode === "archive" && inc.truth_summary) {
    const ts = inc.truth_summary;
    const truthEl = el(
      "div",
      "truth-line",
      `Actual label: ${ts.actual_category} (${ts.correct_count} of ${ts.total_count} flows correct)`
    );
    content.appendChild(truthEl);
  }
}

async function loadInterfaces() {
  try {
    const resp = await fetch("/api/interfaces");
    if (resp.ok) {
      const data = await resp.json();
      if (Array.isArray(data.interfaces)) {
        setInterfaces(data.interfaces);
      }
    }
  } catch {
    // Non-fatal if interfaces endpoint fails during reconnect.
  }
}

function bindControls() {
  document.getElementById("masthead-date").textContent = formatLongDate();

  const deskWrap = document.getElementById("editors-desk");
  const toggleBtn = document.getElementById("toggle-desk-btn");
  toggleBtn.addEventListener("click", () => {
    const collapsed = deskWrap.classList.toggle("is-collapsed");
    toggleBtn.setAttribute("aria-expanded", String(!collapsed));
  });

  document.getElementById("mode-archive-btn").addEventListener("click", () => {
    sendControl("set_mode", "archive").catch(() => {});
  });
  document.getElementById("mode-live-btn").addEventListener("click", () => {
    deskWrap.classList.remove("is-collapsed");
    toggleBtn.setAttribute("aria-expanded", "true");
    if (!getState().interfaces.length) {
      loadInterfaces();
    }
    sendControl("set_mode", "live").catch(() => {});
  });

  document.getElementById("iface-select").addEventListener("change", (ev) => {
    sendControl("set_interface", ev.target.value).catch(() => {});
  });

  document.getElementById("learn-btn").addEventListener("click", () => {
    sendControl("calibrate", { seconds: 90 }).catch(() => {});
  });

  document.getElementById("scenario-select").addEventListener("change", (ev) => {
    sendControl("set_scenario", ev.target.value).catch(() => {});
  });

  document.getElementById("play-pause-btn").addEventListener("click", () => {
    const running = getState().settings.running;
    sendControl(running ? "pause" : "start").catch(() => {});
  });

  document.querySelectorAll(".speed-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      sendControl("set_speed", Number(btn.dataset.speed)).catch(() => {});
    });
  });

  document.getElementById("k-minus-btn").addEventListener("click", () => {
    const k = Math.max(1, Number(getState().settings.k) - 1);
    sendControl("set_k", k).catch(() => {});
  });

  document.getElementById("k-plus-btn").addEventListener("click", () => {
    const k = Math.min(6, Number(getState().settings.k) + 1);
    sendControl("set_k", k).catch(() => {});
  });

  document.getElementById("reset-btn").addEventListener("click", () => {
    sendControl("reset").catch(() => {});
  });

  document.getElementById("print-btn").addEventListener("click", () => {
    window.print();
  });

  document.getElementById("drawer-backdrop").addEventListener("click", () => {
    selectIncident(null);
  });

  window.addEventListener("keydown", (ev) => {
    const tag = (ev.target && ev.target.tagName || "").toLowerCase();
    const isField = tag === "input" || tag === "select" || tag === "textarea";

    if (ev.key === "Escape") {
      selectIncident(null);
      return;
    }
    if (isField) return;

    if (ev.key === "p" || ev.key === "P") {
      const active = document.body.classList.toggle("presentation-mode");
      const toast = document.getElementById("mode-toast");
      if (toastTimer) clearTimeout(toastTimer);
      if (active) {
        toast.classList.add("is-visible");
        toastTimer = window.setTimeout(() => toast.classList.remove("is-visible"), 3000);
      } else {
        toast.classList.remove("is-visible");
      }
    } else if (ev.key === " ") {
      ev.preventDefault();
      const running = getState().settings.running;
      sendControl(running ? "pause" : "start").catch(() => {});
    } else if (ev.key === "1") {
      window.location.hash = "#/front";
    } else if (ev.key === "2") {
      window.location.hash = "#/review";
    } else if (ev.key === "3") {
      window.location.hash = "#/methods";
    }
  });
}

async function boot() {
  bindControls();
  subscribe((st) => {
    renderChrome(st);
    renderDrawer(st);
  });

  window.addEventListener("hashchange", renderRoute);
  renderRoute();
  renderChrome(getState());

  connectWire();
  loadInterfaces();

  // Fetch static benchmark results in background for Model Review / Methods views.
  try {
    const resp = await fetch("/api/results");
    if (resp.ok) {
      setResults(await resp.json());
    }
  } catch {
    // Results view will retry on mount if needed.
  }
}

boot();
