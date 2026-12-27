/**
 * Front Page view (#/front) — the broadsheet live network monitor.
 * Uses strictly textContent for all server-supplied strings and updates charts via D3 joins.
 */

import { WireChart } from "../charts/wireChart.js";
import { renderSparkline } from "../charts/sparklines.js";
import { getState, selectIncident, setChartWindow, subscribe } from "../store.js";

const MODEL_INITIALS = {
  lr: "LR",
  rf: "RF",
  hgb: "GB",
  mlp: "NN",
  iforest: "IF",
  ae: "AE",
};

const MODEL_ORDER = ["lr", "rf", "hgb", "mlp", "iforest", "ae"];

const BASELINE_INITIALS = {
  local_if: "B-IF",
  local_ae: "B-AE",
};

const BASELINE_ORDER = ["local_if", "local_ae"];

function prefersReducedMotion() {
  return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function formatTime(epochSec) {
  const d = new Date(Number(epochSec) * 1000);
  return d.toTimeString().slice(0, 8);
}

function severityLabel(sev) {
  if (sev === "frontpage") return "FRONT PAGE";
  if (sev === "warning") return "WARNING";
  return "NOTICE";
}

function familyTag(model, isAdvisory = false) {
  if (model.role === "baseline") return "LOCAL BASELINE";
  if (isAdvisory) return "LAB";
  if (!model.supervised) return "UNSUPERVISED";
  return model.family === "deep" ? "DEEP" : "CLASSICAL";
}

export function mount(container) {
  container.textContent = "";

  // 1. Ticker strip ("THE WIRE")
  const ticker = el("section", "wire-ticker");
  ticker.setAttribute("aria-label", "The Wire live flow ticker");
  const tickerLabel = el("div", "wire-ticker-label", "THE WIRE ▸");
  const tickerViewport = el("div", "wire-ticker-viewport");
  const tickerTrack = el("div", "wire-ticker-track");
  tickerViewport.appendChild(tickerTrack);
  ticker.append(tickerLabel, tickerViewport);

  // 2. 12-column grid
  const grid = el("div", "front-grid");

  // Cols 1-5: Lead Story
  const colLead = el("section", "col-lead");
  colLead.appendChild(el("h2", "section-label", "THE LEAD"));
  const headlineEl = el("h2", "lead-headline", "Setting the type…");
  const deckEl = el("p", "lead-deck", "Waiting for the first edition on the wire.");

  const numRow = el("div", "numeral-row");
  const cellFlows = el("div", "numeral-cell");
  const valFlows = el("div", "big-numeral", "0");
  cellFlows.append(valFlows, el("div", "numeral-caption", "Flows observed"));

  const cellFlagged = el("div", "numeral-cell");
  const valFlagged = el("div", "big-numeral is-signal", "0");
  cellFlagged.append(valFlagged, el("div", "numeral-caption", "Flagged"));

  const cellIncidents = el("div", "numeral-cell");
  const valIncidents = el("div", "big-numeral", "0");
  cellIncidents.append(valIncidents, el("div", "numeral-caption", "Incidents"));

  numRow.append(cellFlows, cellFlagged, cellIncidents);
  colLead.append(headlineEl, deckEl, numRow);

  // Cols 6-9: The Chart
  const colChart = el("section", "col-chart");
  const chartHeader = el("div", "chart-header");
  chartHeader.appendChild(el("h2", "section-label", "ON THE WIRE"));
  const winTabs = el("div", "window-tabs");
  const winButtons = {};
  [
    { sec: 60, label: "1 MIN" },
    { sec: 300, label: "5 MIN" },
    { sec: 900, label: "15 MIN" },
  ].forEach((opt, idx) => {
    if (idx > 0) winTabs.appendChild(el("span", "desk-sep", "·"));
    const btn = el("button", "text-btn", opt.label);
    btn.type = "button";
    btn.addEventListener("click", () => setChartWindow(opt.sec));
    winButtons[opt.sec] = btn;
    winTabs.appendChild(btn);
  });
  chartHeader.appendChild(winTabs);

  const chartWrap = el("div", "chart-wrap");
  const tooltipEl = el("div", "chart-hover-tooltip");
  chartWrap.appendChild(tooltipEl);
  colChart.append(chartHeader, chartWrap);

  // Cols 10-12 (rows 1-2): Dispatches Ledger
  const colDispatches = el("aside", "col-dispatches");
  const dispHeader = el("div", "dispatches-header");
  dispHeader.appendChild(el("h2", "section-label", "DISPATCHES"));
  const dispCountEl = el("span", "dispatches-count", "0 filed");
  dispHeader.appendChild(dispCountEl);

  const dispListEl = el("div", "dispatches-list");
  const emptyDisp = el("p", "dispatch-empty", "Nothing filed yet. The editor is having tea.");
  dispListEl.appendChild(emptyDisp);
  colDispatches.append(dispHeader, dispListEl);

  // Cols 1-7 (row 2): The Model Desk
  const colModels = el("section", "col-model-desk");
  colModels.appendChild(el("h2", "section-label", "THE MODEL DESK"));
  const deskTable = el("table", "model-desk-table");
  const thead = document.createElement("thead");
  const hRow = document.createElement("tr");
  ["Detector", "Family", "Score vs threshold", "Votes"].forEach((title, idx) => {
    const th = document.createElement("th");
    th.textContent = title;
    if (idx === 3) th.className = "num";
    hRow.appendChild(th);
  });
  thead.appendChild(hRow);
  const deskTbody = document.createElement("tbody");
  deskTable.append(thead, deskTbody);
  colModels.appendChild(deskTable);

  // Cols 8-9 (row 2): Top Talkers & Categories
  const colTalkers = el("section", "col-talkers");
  const talkersBlock = el("div", "talkers-block");
  talkersBlock.appendChild(el("h2", "section-label", "TOP TALKERS"));
  const talkersListEl = el("div");
  talkersBlock.appendChild(talkersListEl);

  const catsBlock = el("div", "talkers-block");
  catsBlock.appendChild(el("h2", "section-label", "CATEGORIES"));
  const catsListEl = el("div");
  catsBlock.appendChild(catsListEl);
  colTalkers.append(talkersBlock, catsBlock);

  grid.append(colLead, colChart, colDispatches, colModels, colTalkers);
  container.append(ticker, grid);

  const wireChart = new WireChart(chartWrap, tooltipEl, (id) => selectIncident(id));

  // Animation / DOM caches
  let currentHeadline = "";
  let fadeTimer = null;
  let typingTimer = null;
  let flashTimer = null;
  const tweenState = {
    flows: { val: 0, target: 0 },
    flagged: { val: 0, target: 0 },
    incidents: { val: 0, target: 0 },
  };
  let tweenRaf = null;
  const knownIncidentIds = new Set();
  const cardById = new Map();
  const modelRowCache = new Map();
  let lastModelSig = "";
  let lastTickerSignature = "";

  function animateNumerals(targets) {
    const keys = ["flows", "flagged", "incidents"];
    const els = { flows: valFlows, flagged: valFlagged, incidents: valIncidents };
    if (prefersReducedMotion()) {
      for (const k of keys) {
        tweenState[k].val = targets[k];
        tweenState[k].target = targets[k];
        els[k].textContent = Number(targets[k]).toLocaleString("en-GB");
      }
      return;
    }

    let changed = false;
    for (const k of keys) {
      if (tweenState[k].target !== targets[k]) {
        tweenState[k].target = targets[k];
        changed = true;
      }
    }
    if (!changed) return;

    if (tweenRaf) cancelAnimationFrame(tweenRaf);
    const starts = {
      flows: tweenState.flows.val,
      flagged: tweenState.flagged.val,
      incidents: tweenState.incidents.val,
    };
    const t0 = performance.now();
    const duration = 380;

    function step(now) {
      const p = Math.min(1, (now - t0) / duration);
      const ease = 1 - Math.pow(1 - p, 3);
      for (const k of keys) {
        const cur = Math.round(starts[k] + (tweenState[k].target - starts[k]) * ease);
        tweenState[k].val = cur;
        els[k].textContent = cur.toLocaleString("en-GB");
      }
      if (p < 1) {
        tweenRaf = requestAnimationFrame(step);
      } else {
        tweenRaf = null;
      }
    }
    tweenRaf = requestAnimationFrame(step);
  }

  function updateHeadline(newText) {
    if (!newText || newText === currentHeadline) return;
    const prevHeadline = currentHeadline;
    currentHeadline = newText;

    if (fadeTimer) {
      clearTimeout(fadeTimer);
      fadeTimer = null;
    }
    if (typingTimer) {
      clearInterval(typingTimer);
      typingTimer = null;
    }

    if (
      prefersReducedMotion() ||
      prevHeadline === "" ||
      prevHeadline === "Setting the type…"
    ) {
      headlineEl.classList.remove("is-fading");
      headlineEl.textContent = newText;
      return;
    }

    headlineEl.classList.add("is-fading");
    fadeTimer = window.setTimeout(() => {
      fadeTimer = null;
      if (currentHeadline !== newText) return;
      headlineEl.classList.remove("is-fading");
      let i = 0;
      const stepChars = Math.max(1, Math.ceil(newText.length / 18));
      const localTimer = window.setInterval(() => {
        if (currentHeadline !== newText) {
          clearInterval(localTimer);
          return;
        }
        i = Math.min(newText.length, i + stepChars);
        headlineEl.textContent = newText.slice(0, i);
        if (i >= newText.length) {
          clearInterval(localTimer);
          if (typingTimer === localTimer) typingTimer = null;
        }
      }, 16);
      typingTimer = localTimer;
    }, 90);
  }

  function renderTicker(flows) {
    const reduced = prefersReducedMotion();
    const slice = reduced ? flows.slice(-6) : flows.slice(-40);
    const sig = slice.map((f) => `${f.id}:${f.flagged ? 1 : 0}`).join("|");
    if (sig === lastTickerSignature) return;
    lastTickerSignature = sig;

    tickerTrack.textContent = "";
    if (!slice.length) {
      tickerTrack.classList.add("is-idle");
      tickerTrack.appendChild(el("span", "ticker-item", "awaiting traffic on the wire…"));
      return;
    }

    const willScroll = !reduced && slice.length >= 6;
    tickerTrack.classList.toggle("is-idle", !willScroll);

    const buildSeq = () => {
      const frag = document.createDocumentFragment();
      slice.forEach((f, idx) => {
        if (idx > 0) frag.appendChild(el("span", "ticker-sep", "·"));
        const svc = f.service && f.service !== "-" ? f.service : `:${f.dport}`;
        const mark = f.flagged ? "✗" : "ok";
        const span = el(
          "span",
          f.flagged ? "ticker-item is-flagged" : "ticker-item",
          `${f.src}→${f.dst} ${svc} ${mark}`
        );
        frag.appendChild(span);
      });
      return frag;
    };

    tickerTrack.appendChild(buildSeq());
    if (willScroll) {
      tickerTrack.appendChild(el("span", "ticker-sep", "·"));
      tickerTrack.appendChild(buildSeq());
    }
  }

  function appendModelRow(model, isAdvisory = false) {
    const tr = document.createElement("tr");
    tr.className = isAdvisory ? "model-desk-row is-advisory" : "model-desk-row";

    const tdName = el("td", "model-name-cell", model.name);
    const tdFamily = document.createElement("td");
    const tagCls = model.role === "baseline" ? "family-tag is-baseline" : "family-tag";
    tdFamily.appendChild(el("span", tagCls, familyTag(model, isAdvisory)));

    const tdSpark = document.createElement("td");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "sparkline-svg");
    tdSpark.appendChild(svg);

    const tdVotes = el("td", "num model-votes-num", "0");

    tr.append(tdName, tdFamily, tdSpark, tdVotes);
    deskTbody.appendChild(tr);
    modelRowCache.set(model.id, { tr, svg, tdVotes, model });
  }

  function ensureModelRows(st) {
    const isLive = st.settings.mode === "live";
    const baselines = Array.isArray(st.baselineModels) ? st.baselineModels : [];
    const labs = Array.isArray(st.models) ? st.models : [];
    const sig = `${isLive ? "live" : "archive"}:${baselines.length}:${labs.length}`;

    if (sig === lastModelSig && modelRowCache.size > 0) {
      for (const m of [...baselines, ...labs]) {
        const ref = modelRowCache.get(m.id);
        if (ref) ref.model = m;
      }
      return;
    }
    lastModelSig = sig;
    deskTbody.textContent = "";
    modelRowCache.clear();

    if (isLive && baselines.length > 0) {
      for (const model of baselines) {
        appendModelRow(model, false);
      }
      if (labs.length > 0) {
        const divTr = document.createElement("tr");
        divTr.className = "model-desk-divider-row";
        const divTd = el("td", "model-desk-divider-cell", "ADVISORY LAB MODELS (UNSW-NB15)");
        divTd.colSpan = 4;
        divTr.appendChild(divTd);
        deskTbody.appendChild(divTr);
      }
      for (const model of labs) {
        appendModelRow(model, true);
      }
    } else {
      for (const model of labs) {
        appendModelRow(model, false);
      }
    }
  }

  function updateModelDesk(st) {
    ensureModelRows(st);
    const nowMs = Date.now();
    const isLive = st.settings.mode === "live";
    const livePhase = (st.settings.live && st.settings.live.phase) || "uncalibrated";
    let anyFlashing = false;
    for (const [mid, refs] of modelRowCache.entries()) {
      const hist = st.modelScoreHistory[mid] || [];
      const thresh =
        isLive && refs.model.role === "baseline" && livePhase !== "calibrated"
          ? null
          : refs.model.threshold;
      renderSparkline(refs.svg, hist, thresh);
      const count = st.perModelVotes[mid] || 0;
      refs.tdVotes.textContent = Number(count).toLocaleString("en-GB");
      const flashUntil = st.flashingModels[mid] || 0;
      const flashing = flashUntil > nowMs;
      if (flashing) anyFlashing = true;
      refs.tr.classList.toggle("is-flashing", flashing);
    }
    if (anyFlashing && !flashTimer) {
      flashTimer = window.setTimeout(() => {
        flashTimer = null;
        const now = Date.now();
        for (const [mid, refs] of modelRowCache.entries()) {
          const until = getState().flashingModels[mid] || 0;
          if (until <= now) refs.tr.classList.remove("is-flashing");
        }
      }, 620);
    }
  }

  function populateDispatchCard(card, inc, selectedId, isNew, isLive) {
    card.className = "dispatch-card";
    if (inc.id === selectedId) card.classList.add("is-selected");
    if (isNew) card.classList.add("is-entering");

    card.textContent = "";
    const rowTop = el("div", "dispatch-row-top");
    rowTop.appendChild(el("span", "dispatch-meta", `No. ${inc.id} · ${formatTime(inc.end)}`));

    const stamp = el("span", `severity-stamp is-${inc.severity}`, severityLabel(inc.severity));
    if (isNew) stamp.classList.add("is-thumping");
    rowTop.appendChild(stamp);

    const title = el("h3", "dispatch-title", `${inc.category} · ${inc.src} → ${inc.dst_primary}`);
    if (inc.active) {
      title.appendChild(el("span", "dispatch-developing", "developing…"));
    }

    const subText = isLive
      ? `${inc.flow_count} ${inc.flow_count === 1 ? "flow" : "flows"} · 2/2 baselines · ${inc.peak_vote_count}/6 lab agree`
      : `${inc.flow_count} ${inc.flow_count === 1 ? "flow" : "flows"} · ${inc.peak_vote_count} of 6 models agree`;
    const sub = el("p", "dispatch-sub", subText);

    const strip = el("div", "vote-strip");
    if (isLive) {
      for (const bid of BASELINE_ORDER) {
        const voted = Boolean(inc.votes && inc.votes[bid]);
        strip.appendChild(el("span", voted ? "vote-box is-voted" : "vote-box", BASELINE_INITIALS[bid]));
      }
      strip.appendChild(el("span", "vote-sep", "|"));
    }
    for (const mid of MODEL_ORDER) {
      const voted = Boolean(inc.votes && inc.votes[mid]);
      const box = el("span", voted ? "vote-box is-voted" : "vote-box", MODEL_INITIALS[mid]);
      strip.appendChild(box);
    }

    card.append(rowTop, title, sub, strip);
  }

  function updateDispatches(incidents, selectedId, isLive) {
    const capped = incidents.slice(0, 60);
    dispCountEl.textContent = `${incidents.length} filed`;
    if (!capped.length) {
      if (cardById.size > 0 || dispListEl.firstChild !== emptyDisp) {
        cardById.clear();
        knownIncidentIds.clear();
        dispListEl.textContent = "";
        dispListEl.appendChild(emptyDisp);
      }
      return;
    }

    if (emptyDisp.parentNode === dispListEl) {
      dispListEl.removeChild(emptyDisp);
    }

    const activeIds = new Set(capped.map((inc) => inc.id));
    for (const [id, node] of cardById.entries()) {
      if (!activeIds.has(id)) {
        node.remove();
        cardById.delete(id);
      }
    }

    // Maintain newest-first order while updating existing active cards in place.
    capped.forEach((inc, index) => {
      const isNew = !knownIncidentIds.has(inc.id);
      let card = cardById.get(inc.id);
      if (!card) {
        card = document.createElement("article");
        card.setAttribute("tabindex", "0");
        card.addEventListener("click", () => selectIncident(inc.id));
        card.addEventListener("keydown", (ev) => {
          if (ev.key === "Enter" || ev.key === " ") {
            ev.preventDefault();
            selectIncident(inc.id);
          }
        });
        cardById.set(inc.id, card);
        knownIncidentIds.add(inc.id);
      }
      populateDispatchCard(card, inc, selectedId, isNew, isLive);

      const expectedAtIdx = dispListEl.children[index];
      if (expectedAtIdx !== card) {
        dispListEl.insertBefore(card, expectedAtIdx || null);
      }
    });
  }

  function updateTalkersAndCategories(st) {
    talkersListEl.textContent = "";
    const talkers = st.topTalkers || [];
    if (!talkers.length) {
      talkersListEl.appendChild(el("p", "dispatch-sub", "No repeat talkers yet."));
    } else {
      const maxCount = Math.max(1, talkers[0].count);
      for (const item of talkers.slice(0, 5)) {
        const row = el("div", "talker-row");
        row.appendChild(el("span", "talker-ip", item.src));
        const track = el("div", "talker-bar-track");
        const fill = el("div", "talker-bar-fill");
        fill.style.width = `${Math.max(8, Math.round((item.count / maxCount) * 100))}%`;
        track.appendChild(fill);
        row.append(track, el("span", "talker-count", String(item.count)));
        talkersListEl.appendChild(row);
      }
    }

    catsListEl.textContent = "";
    const entries = Object.entries(st.categoryCounts || {});
    if (!entries.length) {
      catsListEl.appendChild(el("p", "dispatch-sub", "No categories flagged."));
    } else {
      for (const [cat, cnt] of entries.slice(0, 7)) {
        const row = el("div", "category-row");
        row.append(
          el("span", "category-name", cat),
          el("span", "category-val", Number(cnt).toLocaleString("en-GB"))
        );
        catsListEl.appendChild(row);
      }
    }
  }

  function render(st) {
    updateHeadline(st.headline);
    deckEl.textContent = st.deck;
    animateNumerals({
      flows: Number(st.totals.flows || 0),
      flagged: Number(st.totals.flagged || 0),
      incidents: Number(st.totals.incidents || 0),
    });

    Object.entries(winButtons).forEach(([sec, btn]) => {
      btn.classList.toggle("is-active", Number(sec) === st.chartWindowSec);
    });

    wireChart.update(st.series, st.incidents, st.chartWindowSec);
    renderTicker(st.tickerFlows);
    updateDispatches(st.incidents, st.selectedIncidentId, st.settings.mode === "live");
    updateModelDesk(st);
    updateTalkersAndCategories(st);
  }

  const unsub = subscribe((st) => render(st));
  render(getState());

  return () => {
    unsub();
    if (fadeTimer) clearTimeout(fadeTimer);
    if (typingTimer) clearInterval(typingTimer);
    if (flashTimer) clearTimeout(flashTimer);
    if (tweenRaf) cancelAnimationFrame(tweenRaf);
  };
}
