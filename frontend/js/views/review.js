/**
 * Model Review view (#/review) — "the review desk".
 * Every metric, ranking, curve, confusion count, heatmap cell, and headline
 * is computed directly from GET /api/results (ml/artefacts/results.json).
 */

import { getState, setResults } from "../store.js";

const SHORT_NAMES = {
  lr: "LR",
  rf: "RF",
  hgb: "HGB",
  mlp: "MLP",
  iforest: "IF",
  ae: "AE",
};

const CURVE_STYLES = {
  mlp: { stroke: "#D8402A", width: 2.4, dash: null },
  hgb: { stroke: "#1A1814", width: 1.9, dash: null },
  rf: { stroke: "#1F3A5F", width: 1.9, dash: null },
  lr: { stroke: "#4B463C", width: 1.6, dash: "5 3" },
  ae: { stroke: "#1A1814", width: 1.5, dash: "2 3" },
  iforest: { stroke: "#6E675A", width: 1.4, dash: "7 3 2 3" },
};

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null) node.textContent = String(text);
  return node;
}

function familyTag(m) {
  if (!m.supervised) return "UNSUPERVISED";
  return m.family === "deep" ? "DEEP" : "CLASSICAL";
}

function buildHeadlineAndVerdict(models) {
  const byF1 = [...models].sort((a, b) => b.metrics.f1 - a.metrics.f1);
  const byRecall = [...models].sort((a, b) => b.metrics.recall - a.metrics.recall);
  const bySpeed = [...models].sort((a, b) => a.infer_ms_per_1k - b.infer_ms_per_1k);

  const bestF1 = byF1[0];
  const bestRec = byRecall[0];
  const fastest = bySpeed[0];

  const headline = `${bestF1.name} leads the field`;
  const standfirst =
    "Six detectors, one dataset, the same 5% validation false-alarm allowance. Here is how they fared.";
  const verdict =
    `On the held-out UNSW-NB15 testing split, ${bestF1.name} achieved the highest F1 (${bestF1.metrics.f1.toFixed(4)}) and ROC-AUC (${bestF1.metrics.roc_auc.toFixed(4)}), ` +
    `${bestRec.name} recorded the highest attack recall (${(bestRec.metrics.recall * 100).toFixed(1)}%), ` +
    `and ${fastest.name} scored fastest at ${fastest.infer_ms_per_1k.toFixed(2)} ms per 1,000 flows.`;

  return { headline, standfirst, verdict, bestF1 };
}

function renderScoreboard(container, models) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "THE SCOREBOARD"));

  const wrap = el("div", "scoreboard-wrap");
  const table = el("table", "scoreboard-table");

  const columns = [
    { key: "name", label: "Detector", numeric: false, get: (m) => m.name },
    { key: "family", label: "Family", numeric: false, get: (m) => familyTag(m) },
    { key: "accuracy", label: "Accuracy", numeric: true, best: "max", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.accuracy },
    { key: "precision", label: "Precision", numeric: true, best: "max", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.precision },
    { key: "recall", label: "Recall", numeric: true, best: "max", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.recall },
    { key: "f1", label: "F1", numeric: true, best: "max", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.f1 },
    { key: "fpr", label: "FPR", numeric: true, best: "min", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.fpr },
    { key: "roc_auc", label: "ROC-AUC", numeric: true, best: "max", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.roc_auc },
    { key: "pr_auc", label: "PR-AUC", numeric: true, best: "max", fmt: (v) => v.toFixed(4), get: (m) => m.metrics.pr_auc },
    { key: "train_seconds", label: "Train (s)", numeric: true, best: "min", fmt: (v) => v.toFixed(2), get: (m) => m.train_seconds },
    { key: "infer_ms_per_1k", label: "ms / 1k", numeric: true, best: "min", fmt: (v) => v.toFixed(2), get: (m) => m.infer_ms_per_1k },
  ];

  // Determine best value per numeric column.
  const bestByCol = {};
  for (const col of columns) {
    if (!col.numeric) continue;
    const vals = models.map((m) => col.get(m));
    bestByCol[col.key] = col.best === "min" ? Math.min(...vals) : Math.max(...vals);
  }

  let sortKey = "f1";
  let sortAsc = false;

  const thead = document.createElement("thead");
  const tbody = document.createElement("tbody");
  table.append(thead, tbody);

  function draw() {
    thead.textContent = "";
    const htr = document.createElement("tr");
    for (const col of columns) {
      const th = document.createElement("th");
      if (col.numeric) th.className = "num";
      const arrow = sortKey === col.key ? (sortAsc ? " ▲" : " ▼") : "";
      th.textContent = `${col.label}${arrow}`;
      th.addEventListener("click", () => {
        if (sortKey === col.key) {
          sortAsc = !sortAsc;
        } else {
          sortKey = col.key;
          sortAsc = !col.numeric || col.best === "min";
        }
        draw();
      });
      htr.appendChild(th);
    }
    thead.appendChild(htr);

    const activeCol = columns.find((c) => c.key === sortKey);
    const sorted = [...models].sort((a, b) => {
      const va = activeCol.get(a);
      const vb = activeCol.get(b);
      if (typeof va === "string") {
        return sortAsc ? va.localeCompare(vb) : vb.localeCompare(va);
      }
      return sortAsc ? va - vb : vb - va;
    });

    tbody.textContent = "";
    for (const m of sorted) {
      const tr = document.createElement("tr");
      for (const col of columns) {
        const td = document.createElement("td");
        if (col.numeric) td.className = "num";
        const val = col.get(m);
        if (col.key === "family") {
          td.appendChild(el("span", "family-tag", val));
        } else if (col.numeric) {
          const text = col.fmt(val);
          if (Math.abs(val - bestByCol[col.key]) < 1e-9) {
            td.appendChild(el("span", "best-cell", text));
          } else {
            td.textContent = text;
          }
        } else {
          td.textContent = String(val);
        }
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }
  }

  draw();
  wrap.appendChild(table);
  sec.appendChild(wrap);
  sec.appendChild(
    el("p", "section-caption", "Click any column header to sort. Highlighted figures mark the leading value in each column.")
  );
  container.appendChild(sec);
}

function renderF1Ranking(container, models) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "RANKING BY F1 SCORE"));
  const sorted = [...models].sort((a, b) => b.metrics.f1 - a.metrics.f1);
  const topF1 = sorted[0].metrics.f1;

  const list = el("div", "f1-rank-list");
  for (const m of sorted) {
    const row = el("div", "f1-rank-row");
    row.appendChild(el("span", "f1-rank-label", m.name));
    const track = el("div", "f1-rank-track");
    const fill = el("div", m.id === sorted[0].id ? "f1-rank-fill is-top" : "f1-rank-fill");
    fill.style.width = `${(m.metrics.f1 * 100).toFixed(2)}%`;
    track.appendChild(fill);
    row.append(track, el("span", "f1-rank-val", m.metrics.f1.toFixed(4)));
    list.appendChild(row);
  }
  sec.appendChild(list);
  sec.appendChild(
    el("p", "section-caption", `Balanced precision and recall at the 5% validation FPR operating point (top F1: ${topF1.toFixed(4)}).`)
  );
  container.appendChild(sec);
}

function drawCurvePanel(panelEl, models, kind) {
  const d3 = window.d3;
  const isRoc = kind === "roc";
  panelEl.appendChild(
    el("h3", "curve-title", isRoc ? "Receiver operating characteristic (ROC)" : "Precision–recall curves")
  );

  const width = 540;
  const height = 340;
  const margin = { top: 18, right: 64, bottom: 38, left: 46 };

  const svg = d3
    .select(panelEl)
    .append("svg")
    .attr("class", "curve-svg")
    .attr("viewBox", `0 0 ${width} ${height}`);

  const x = d3.scaleLinear().domain([0, 1]).range([margin.left, width - margin.right]);
  const y = d3.scaleLinear().domain([0, 1]).range([height - margin.bottom, margin.top]);

  // Guide gridlines
  for (const v of [0.25, 0.5, 0.75]) {
    svg
      .append("line")
      .attr("x1", margin.left)
      .attr("x2", width - margin.right)
      .attr("y1", y(v))
      .attr("y2", y(v))
      .attr("stroke", "rgba(26,24,20,0.16)")
      .attr("stroke-dasharray", "2 3");
  }

  svg
    .append("g")
    .attr("class", "chart-axis")
    .attr("transform", `translate(0, ${height - margin.bottom})`)
    .call(d3.axisBottom(x).ticks(5));
  svg
    .append("g")
    .attr("class", "chart-axis")
    .attr("transform", `translate(${margin.left}, 0)`)
    .call(d3.axisLeft(y).ticks(5));

  svg
    .append("text")
    .attr("x", (margin.left + width - margin.right) / 2)
    .attr("y", height - 6)
    .attr("text-anchor", "middle")
    .attr("font-family", "JetBrains Mono, monospace")
    .attr("font-size", 10)
    .attr("fill", "#4B463C")
    .text(isRoc ? "False-positive rate" : "Recall");

  svg
    .append("text")
    .attr("transform", "rotate(-90)")
    .attr("x", -(margin.top + height - margin.bottom) / 2)
    .attr("y", 14)
    .attr("text-anchor", "middle")
    .attr("font-family", "JetBrains Mono, monospace")
    .attr("font-size", 10)
    .attr("fill", "#4B463C")
    .text(isRoc ? "True-positive rate (recall)" : "Precision");

  if (isRoc) {
    svg
      .append("line")
      .attr("x1", x(0))
      .attr("y1", y(0))
      .attr("x2", x(1))
      .attr("y2", y(1))
      .attr("stroke", "rgba(26,24,20,0.28)")
      .attr("stroke-dasharray", "3 3");
  }

  const labelSpots = [];
  for (const m of models) {
    const style = CURVE_STYLES[m.id] || { stroke: "#1A1814", width: 1.5, dash: null };
    const pts = isRoc
      ? m.roc.fpr.map((vx, i) => ({ x: vx, y: m.roc.tpr[i] }))
      : m.pr.recall.map((vx, i) => ({ x: vx, y: m.pr.precision[i] }));

    const line = d3
      .line()
      .x((d) => x(d.x))
      .y((d) => y(d.y));

    const path = svg
      .append("path")
      .datum(pts)
      .attr("fill", "none")
      .attr("stroke", style.stroke)
      .attr("stroke-width", style.width)
      .attr("d", line);
    if (style.dash) path.attr("stroke-dasharray", style.dash);

    // Operating point circle at the 5% validation-calibrated threshold.
    const opX = isRoc ? m.metrics.fpr : m.metrics.recall;
    const opY = isRoc ? m.metrics.recall : m.metrics.precision;
    svg
      .append("circle")
      .attr("cx", x(opX))
      .attr("cy", y(opY))
      .attr("r", 3.6)
      .attr("fill", "#F3EEE3")
      .attr("stroke", style.stroke)
      .attr("stroke-width", 2);

    const anchor = pts[pts.length - 1];
    labelSpots.push({
      id: m.id,
      text: `${SHORT_NAMES[m.id] || m.id} ${(isRoc ? m.metrics.roc_auc : m.metrics.pr_auc).toFixed(2)}`,
      color: style.stroke,
      opPxX: x(opX),
      opPxY: y(opY),
      sortVal: isRoc ? m.metrics.roc_auc : anchor.y,
    });
  }

  if (isRoc) {
    // Place ROC labels cleanly in open space below curves & above diagonal with thin leader lines.
    labelSpots.sort((a, b) => b.sortVal - a.sortVal);
    const labelX = x(0.56);
    labelSpots.forEach((spot, idx) => {
      const ly = y(0.76 - idx * 0.065);
      svg
        .append("line")
        .attr("x1", spot.opPxX)
        .attr("y1", spot.opPxY)
        .attr("x2", labelX - 4)
        .attr("y2", ly - 3)
        .attr("stroke", spot.color)
        .attr("stroke-opacity", 0.35)
        .attr("stroke-width", 0.9);
      svg
        .append("text")
        .attr("x", labelX)
        .attr("y", ly)
        .attr("font-family", "JetBrains Mono, monospace")
        .attr("font-size", 10)
        .attr("font-weight", 600)
        .attr("fill", spot.color)
        .text(spot.text);
    });
  } else {
    labelSpots.sort((a, b) => b.sortVal - a.sortVal);
    let lastY = margin.top + 8;
    for (const spot of labelSpots) {
      const rawY = y(spot.sortVal);
      const yy = Math.max(lastY, Math.min(height - margin.bottom - 6, rawY));
      lastY = yy + 14;
      svg
        .append("text")
        .attr("x", width - margin.right + 6)
        .attr("y", yy)
        .attr("font-family", "JetBrains Mono, monospace")
        .attr("font-size", 10)
        .attr("font-weight", 600)
        .attr("fill", spot.color)
        .text(spot.text);
    }
  }

  panelEl.appendChild(
    el(
      "p",
      "section-caption",
      isRoc
        ? "Curves closer to the top-left corner separate attacks from normal traffic better; open circles mark each model's 5%-validation-FPR threshold."
        : "Curves closer to the top-right keep precision high even at high attack recall; open circles show the calibrated operating point."
    )
  );
}

function renderCurves(container, models) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "DISCRIMINATION CURVES"));
  const grid = el("div", "curves-grid");
  const rocPanel = el("div", "curve-panel");
  const prPanel = el("div", "curve-panel");
  drawCurvePanel(rocPanel, models, "roc");
  drawCurvePanel(prPanel, models, "pr");
  grid.append(rocPanel, prPanel);
  sec.appendChild(grid);
  container.appendChild(sec);
}

function hatchCellBg(fraction, isError) {
  const alpha = (0.04 + 0.22 * Math.sqrt(Math.max(0, Math.min(1, fraction)))).toFixed(3);
  const colour = isError ? `rgba(216, 64, 42, ${alpha})` : `rgba(26, 24, 20, ${alpha})`;
  return `repeating-linear-gradient(-45deg, ${colour} 0, ${colour} 1.5px, transparent 1.5px, transparent 6px)`;
}

function renderConfusionMatrices(container, models) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "CONFUSION MATRICES (TEST SET)"));

  const grid = el("div", "cm-grid");
  for (const m of models) {
    const cm = m.confusion;
    const total = Math.max(1, cm.tn + cm.fp + cm.fn + cm.tp);
    const card = el("div", "cm-card");

    const title = el("h3", "cm-card-title");
    title.append(el("span", "", m.name), el("span", "family-tag", familyTag(m)));
    card.appendChild(title);

    const table = el("table", "cm-table");
    const thead = document.createElement("thead");
    const hr = document.createElement("tr");
    ["Actual \\ Pred", "Normal", "Attack"].forEach((lbl) => {
      const th = document.createElement("th");
      th.textContent = lbl;
      hr.appendChild(th);
    });
    thead.appendChild(hr);

    const tbody = document.createElement("tbody");
    const rows = [
      {
        rowLabel: "Normal",
        cells: [
          { tag: "TN", val: cm.tn, err: false },
          { tag: "FP", val: cm.fp, err: true },
        ],
      },
      {
        rowLabel: "Attack",
        cells: [
          { tag: "FN", val: cm.fn, err: true },
          { tag: "TP", val: cm.tp, err: false },
        ],
      },
    ];

    for (const r of rows) {
      const tr = document.createElement("tr");
      const rth = document.createElement("th");
      rth.textContent = r.rowLabel;
      tr.appendChild(rth);
      for (const c of r.cells) {
        const td = document.createElement("td");
        td.style.backgroundImage = hatchCellBg(c.val / total, c.err);
        const inner = el("div", "cm-cell-inner");
        const tag = el("span", "cm-cell-label", c.tag);
        const num = el("strong", "", Number(c.val).toLocaleString("en-GB"));
        inner.append(tag, num);
        td.appendChild(inner);
        tr.appendChild(td);
      }
      tbody.appendChild(tr);
    }

    table.append(thead, tbody);
    card.appendChild(table);
    grid.appendChild(card);
  }
  sec.appendChild(grid);
  container.appendChild(sec);
}

function heatColour(val) {
  // Linear ramp from paper (#F3EEE3 = 243,238,227) to vermilion (#D8402A = 216,64,42).
  const t = Math.max(0, Math.min(1, val));
  const r = Math.round(243 + (216 - 243) * t);
  const g = Math.round(238 + (64 - 238) * t);
  const b = Math.round(227 + (42 - 227) * t);
  return {
    bg: `rgb(${r}, ${g}, ${b})`,
    fg: t >= 0.56 ? "#F3EEE3" : "#1A1814",
  };
}

function renderHeatmap(container, models) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "WHO CATCHES WHAT (RECALL BY ATTACK CATEGORY)"));

  const categories = Object.keys(models[0].per_category_recall);
  const table = el("table", "heatmap-table");

  const thead = document.createElement("thead");
  const hr = document.createElement("tr");
  hr.appendChild(el("th", "", "Attack category"));
  for (const m of models) {
    hr.appendChild(el("th", "", SHORT_NAMES[m.id] || m.name));
  }
  thead.appendChild(hr);

  const tbody = document.createElement("tbody");
  const catAverages = [];

  for (const cat of categories) {
    const tr = document.createElement("tr");
    tr.appendChild(el("td", "cat-name", cat));
    let sum = 0;
    for (const m of models) {
      const rec = Number(m.per_category_recall[cat] || 0);
      sum += rec;
      const td = document.createElement("td");
      const { bg, fg } = heatColour(rec);
      td.style.backgroundColor = bg;
      td.style.color = fg;
      td.textContent = `${(rec * 100).toFixed(1)}%`;
      tr.appendChild(td);
    }
    catAverages.push({ cat, mean: sum / models.length });
    tbody.appendChild(tr);
  }

  table.append(thead, tbody);
  const heatWrap = el("div", "scoreboard-wrap");
  heatWrap.appendChild(table);
  sec.appendChild(heatWrap);

  catAverages.sort((a, b) => a.mean - b.mean);
  const hardest = catAverages[0];
  const easiest = catAverages[catAverages.length - 1];
  sec.appendChild(
    el(
      "p",
      "section-caption",
      `Across all six detectors, ${easiest.cat} is easiest to catch (${(easiest.mean * 100).toFixed(1)}% mean recall), while ${hardest.cat} is hardest (${(hardest.mean * 100).toFixed(1)}% mean recall).`
    )
  );
  container.appendChild(sec);
}

function renderEnsemble(container, ensemble) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "DOES TEAMWORK HELP? (K-OF-6 VOTING)"));

  const wrap = el("div", "ensemble-wrap");
  const d3 = window.d3;
  const width = 620;
  const height = 270;
  const margin = { top: 22, right: 82, bottom: 36, left: 46 };

  const svg = d3
    .select(wrap)
    .append("svg")
    .attr("class", "curve-svg")
    .attr("viewBox", `0 0 ${width} ${height}`);

  const x = d3.scaleLinear().domain([1, 6]).range([margin.left, width - margin.right]);
  const y = d3.scaleLinear().domain([0, 1]).range([height - margin.bottom, margin.top]);

  for (const v of [0.25, 0.5, 0.75]) {
    svg
      .append("line")
      .attr("x1", margin.left)
      .attr("x2", width - margin.right)
      .attr("y1", y(v))
      .attr("y2", y(v))
      .attr("stroke", "rgba(26,24,20,0.16)")
      .attr("stroke-dasharray", "2 3");
  }

  // Mark default k=3
  svg
    .append("line")
    .attr("x1", x(3))
    .attr("x2", x(3))
    .attr("y1", margin.top)
    .attr("y2", height - margin.bottom)
    .attr("stroke", "#D8402A")
    .attr("stroke-dasharray", "3 3");
  svg
    .append("text")
    .attr("x", x(3) + 6)
    .attr("y", y(0.28))
    .attr("font-family", "JetBrains Mono, monospace")
    .attr("font-size", 10)
    .attr("font-weight", 600)
    .attr("fill", "#B8301B")
    .text("Default k = 3");

  svg
    .append("g")
    .attr("class", "chart-axis")
    .attr("transform", `translate(0, ${height - margin.bottom})`)
    .call(d3.axisBottom(x).ticks(6).tickFormat((d) => `k=${d}`));
  svg
    .append("g")
    .attr("class", "chart-axis")
    .attr("transform", `translate(${margin.left}, 0)`)
    .call(d3.axisLeft(y).ticks(4));

  const seriesSpecs = [
    { key: "precision", label: "Precision", color: "#1F3A5F", dash: "5 3" },
    { key: "recall", label: "Recall", color: "#D8402A", dash: null },
    { key: "f1", label: "F1", color: "#1A1814", dash: null },
  ];

  const endLabels = [];
  for (const spec of seriesSpecs) {
    const line = d3
      .line()
      .x((d) => x(d.k))
      .y((d) => y(d[spec.key]));
    const path = svg
      .append("path")
      .datum(ensemble)
      .attr("fill", "none")
      .attr("stroke", spec.color)
      .attr("stroke-width", 2)
      .attr("d", line);
    if (spec.dash) path.attr("stroke-dasharray", spec.dash);

    for (const pt of ensemble) {
      svg
        .append("circle")
        .attr("cx", x(pt.k))
        .attr("cy", y(pt[spec.key]))
        .attr("r", pt.k === 3 ? 4.2 : 3)
        .attr("fill", pt.k === 3 ? spec.color : "#F3EEE3")
        .attr("stroke", spec.color)
        .attr("stroke-width", 1.8);
    }

    const last = ensemble[ensemble.length - 1];
    endLabels.push({
      label: spec.label,
      color: spec.color,
      rawY: y(last[spec.key]),
    });
  }

  endLabels.sort((a, b) => a.rawY - b.rawY);
  let prevY = margin.top + 8;
  for (const lbl of endLabels) {
    const yy = Math.max(prevY, lbl.rawY);
    prevY = yy + 14;
    svg
      .append("text")
      .attr("x", width - margin.right + 8)
      .attr("y", yy + 3)
      .attr("font-family", "Newsreader, Georgia, serif")
      .attr("font-style", "italic")
      .attr("font-size", 12)
      .attr("fill", lbl.color)
      .text(lbl.label);
  }

  sec.appendChild(wrap);
  const k1 = ensemble.find((e) => e.k === 1);
  const k3 = ensemble.find((e) => e.k === 3);
  const k6 = ensemble.find((e) => e.k === 6);
  sec.appendChild(
    el(
      "p",
      "section-caption",
      `Lower agreement (k=1) catches ${(k1.recall * 100).toFixed(1)}% of attacks at ${(k1.fpr * 100).toFixed(1)}% false alarms; unanimous agreement (k=6) cuts false alarms to ${(k6.fpr * 100).toFixed(2)}% but drops recall to ${(k3 ? (k6.recall * 100).toFixed(1) : "0")}% (default k=3 balances F1 at ${k3.f1.toFixed(4)}).`
    )
  );
  container.appendChild(sec);
}

function renderHonestNote(container) {
  const sec = el("section", "review-section");
  sec.appendChild(el("h2", "section-label", "THE HONEST NOTE"));
  const box = el("div", "honest-box");
  box.appendChild(
    el(
      "p",
      "",
      "UNSW-NB15 was generated in a cyber-range testbed in 2015. Supervised models achieve strong scores here because they were trained on the same nine attack families present in the testing partition. Unsupervised detectors (Isolation Forest and the Autoencoder) receive normal traffic only during training, so their detection rate on known attacks is lower — that is an honest property of anomaly detection without attack labels, not a bug. None of these benchmark figures prove equivalent accuracy on modern encrypted internet traffic."
    )
  );
  sec.appendChild(box);
  container.appendChild(sec);
}

export function mount(container) {
  container.textContent = "";
  const page = el("article", "article-page");
  container.appendChild(page);

  async function loadAndRender() {
    let results = getState().results;
    if (!results) {
      page.appendChild(el("p", "lead-deck", "Loading model evaluation results…"));
      const resp = await fetch("/api/results");
      if (!resp.ok) {
        page.textContent = "";
        page.appendChild(el("p", "desk-error", "Could not load /api/results."));
        return;
      }
      results = await resp.json();
      setResults(results);
    }

    page.textContent = "";
    const models = results.models;
    const { headline, standfirst, verdict } = buildHeadlineAndVerdict(models);

    const header = el("header", "article-header");
    header.append(
      el("div", "section-label", "MODEL REVIEW"),
      el("h2", "article-headline", headline),
      el("p", "article-standfirst", standfirst),
      el("p", "article-verdict", verdict)
    );
    page.appendChild(header);

    renderScoreboard(page, models);
    renderF1Ranking(page, models);
    renderCurves(page, models);
    renderConfusionMatrices(page, models);
    renderHeatmap(page, models);
    renderEnsemble(page, results.ensemble);
    renderHonestNote(page);
  }

  loadAndRender();
  return () => {};
}
