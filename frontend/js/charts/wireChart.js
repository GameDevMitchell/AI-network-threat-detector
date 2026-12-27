/**
 * D3 v7.9.0 SVG time-series chart with diagonal hatching and margin annotations.
 * Updates strictly by D3 data joins without clearing or rebuilding the SVG on ticks.
 */

export class WireChart {
  constructor(container, tooltipEl, onSelectIncident) {
    this.container = container;
    this.tooltipEl = tooltipEl;
    this.onSelectIncident = onSelectIncident;

    this.width = 460;
    this.height = 270;
    this.margin = { top: 68, right: 64, bottom: 24, left: 32 };

    const d3 = window.d3;
    this.svg = d3
      .select(this.container)
      .append("svg")
      .attr("class", "chart-svg")
      .attr("viewBox", `0 0 ${this.width} ${this.height}`)
      .attr("preserveAspectRatio", "xMidYMid meet");

    const defs = this.svg.append("defs");

    // Diagonal ink hatch for total traffic volume.
    const hatchInk = defs
      .append("pattern")
      .attr("id", "hatch-ink")
      .attr("width", 6)
      .attr("height", 6)
      .attr("patternUnits", "userSpaceOnUse")
      .attr("patternTransform", "rotate(45)");
    hatchInk
      .append("line")
      .attr("x1", 0)
      .attr("y1", 0)
      .attr("x2", 0)
      .attr("y2", 6)
      .attr("stroke", "rgba(26, 24, 20, 0.24)")
      .attr("stroke-width", 1.2);

    // Tighter vermilion hatch for flagged traffic biting into the ink area.
    const hatchSignal = defs
      .append("pattern")
      .attr("id", "hatch-signal")
      .attr("width", 5)
      .attr("height", 5)
      .attr("patternUnits", "userSpaceOnUse")
      .attr("patternTransform", "rotate(-45)");
    hatchSignal
      .append("line")
      .attr("x1", 0)
      .attr("y1", 0)
      .attr("x2", 0)
      .attr("y2", 5)
      .attr("stroke", "rgba(216, 64, 42, 0.58)")
      .attr("stroke-width", 1.5);

    this.gRoot = this.svg.append("g");
    this.gGuides = this.gRoot.append("g").attr("class", "chart-guides");
    this.gAxes = this.gRoot.append("g").attr("class", "chart-axes");
    this.gXAxis = this.gAxes.append("g").attr("class", "chart-axis chart-axis-x");
    this.gYAxis = this.gAxes.append("g").attr("class", "chart-axis chart-axis-y");

    this.areaAllPath = this.gRoot.append("path").attr("fill", "url(#hatch-ink)");
    this.areaFlagPath = this.gRoot.append("path").attr("fill", "url(#hatch-signal)");
    this.lineAllPath = this.gRoot
      .append("path")
      .attr("fill", "none")
      .attr("stroke", "#1A1814")
      .attr("stroke-width", 1.5);
    this.lineFlagPath = this.gRoot
      .append("path")
      .attr("fill", "none")
      .attr("stroke", "#D8402A")
      .attr("stroke-width", 1.5);

    // Direct end-of-line labels instead of a separate legend box.
    this.labelAll = this.gRoot
      .append("text")
      .attr("class", "chart-series-label")
      .attr("fill", "#1A1814")
      .text("All flows");
    this.labelFlag = this.gRoot
      .append("text")
      .attr("class", "chart-series-label")
      .attr("fill", "#B8301B")
      .text("Flagged");

    this.gAnnotations = this.gRoot.append("g").attr("class", "chart-annotations");

    this.crosshairLine = this.gRoot
      .append("line")
      .attr("stroke", "#1A1814")
      .attr("stroke-width", 1)
      .attr("stroke-dasharray", "2 2")
      .style("display", "none");

    this.hoverOverlay = this.gRoot
      .append("rect")
      .attr("fill", "transparent")
      .style("cursor", "crosshair");

    this._lastVisible = [];
    this._xScale = null;
    this._yScale = null;
    this._bindHover();
  }

  _bindHover() {
    const d3 = window.d3;
    this.hoverOverlay
      .on("mousemove", (event) => {
        if (!this._xScale || !this._lastVisible.length) return;
        const [mx] = d3.pointer(event, this.svg.node());
        const tHover = this._xScale.invert(mx).getTime() / 1000;
        const bisect = d3.bisector((d) => d.t).left;
        let idx = bisect(this._lastVisible, tHover);
        if (idx >= this._lastVisible.length) idx = this._lastVisible.length - 1;
        if (idx > 0) {
          const prev = this._lastVisible[idx - 1];
          const curr = this._lastVisible[idx];
          if (Math.abs(tHover - prev.t) < Math.abs(curr.t - tHover)) {
            idx -= 1;
          }
        }
        const pt = this._lastVisible[idx];
        const px = this._xScale(new Date(pt.t * 1000));
        const plotTop = this.margin.top;
        const plotBot = this.height - this.margin.bottom;

        this.crosshairLine
          .attr("x1", px)
          .attr("x2", px)
          .attr("y1", plotTop)
          .attr("y2", plotBot)
          .style("display", null);

        const dt = new Date(pt.t * 1000);
        const timeStr = dt.toTimeString().slice(0, 8);
        this.tooltipEl.textContent = `${timeStr} · ${pt.flows}/s total · ${pt.flagged}/s flagged`;
        this.tooltipEl.style.display = "block";
        const rect = this.container.getBoundingClientRect();
        const xRatio = px / this.width;
        const leftPx = Math.min(Math.max(8, xRatio * rect.width - 70), Math.max(8, rect.width - 210));
        this.tooltipEl.style.left = `${leftPx}px`;
        this.tooltipEl.style.top = `${Math.max(4, (plotTop / this.height) * rect.height - 6)}px`;
      })
      .on("mouseleave", () => {
        this.crosshairLine.style("display", "none");
        this.tooltipEl.style.display = "none";
      });
  }

  update(series, incidents, windowSec) {
    const d3 = window.d3;
    const w = this.width;
    const h = this.height;
    const m = this.margin;
    const plotW = w - m.left - m.right;
    const plotH = h - m.top - m.bottom;

    const latestT = series.length ? series[series.length - 1].t : Math.floor(Date.now() / 1000);
    const minT = latestT - windowSec + 1;
    const byT = new Map();
    for (const row of series) {
      if (row.t >= minT && row.t <= latestT) {
        byT.set(row.t, row);
      }
    }

    // Build dense window points so the line glides steadily at 1/5/15 min.
    const step = windowSec > 300 ? 3 : 1;
    const visible = [];
    for (let t = minT; t <= latestT; t += step) {
      if (step === 1) {
        visible.push(byT.get(t) || { t, flows: 0, flagged: 0 });
      } else {
        let sumF = 0;
        let sumA = 0;
        let count = 0;
        for (let dt = 0; dt < step; dt += 1) {
          const b = byT.get(t + dt);
          if (b) {
            sumF += b.flows;
            sumA += b.flagged;
          }
          count += 1;
        }
        visible.push({
          t,
          flows: Math.round((sumF / count) * 10) / 10,
          flagged: Math.round((sumA / count) * 10) / 10,
        });
      }
    }
    this._lastVisible = visible;

    const maxFlows = Math.max(8, d3.max(visible, (d) => d.flows) || 8);
    const yMax = Math.ceil(maxFlows * 1.18);

    const x = d3
      .scaleTime()
      .domain([new Date(minT * 1000), new Date(latestT * 1000)])
      .range([m.left, w - m.right]);

    const y = d3
      .scaleLinear()
      .domain([0, yMax])
      .nice(4)
      .range([h - m.bottom, m.top]);

    this._xScale = x;
    this._yScale = y;

    // Guide lines at 25 / 50 / 75% of yMax.
    const domainMax = y.domain()[1];
    const guideVals = [0.25 * domainMax, 0.5 * domainMax, 0.75 * domainMax];
    this.gGuides
      .selectAll("line.chart-guide")
      .data(guideVals)
      .join("line")
      .attr("class", "chart-guide")
      .attr("x1", m.left)
      .attr("x2", w - m.right)
      .attr("y1", (d) => y(d))
      .attr("y2", (d) => y(d));

    const xAxis = d3.axisBottom(x).ticks(4).tickSize(4).tickFormat(d3.timeFormat("%H:%M:%S"));
    const yAxis = d3.axisLeft(y).ticks(4).tickSize(3);

    this.gXAxis.attr("transform", `translate(0, ${h - m.bottom})`).call(xAxis);
    this.gYAxis.attr("transform", `translate(${m.left}, 0)`).call(yAxis);

    const areaAll = d3
      .area()
      .x((d) => x(new Date(d.t * 1000)))
      .y0(y(0))
      .y1((d) => y(d.flows))
      .curve(d3.curveMonotoneX);

    const areaFlag = d3
      .area()
      .x((d) => x(new Date(d.t * 1000)))
      .y0(y(0))
      .y1((d) => y(d.flagged))
      .curve(d3.curveMonotoneX);

    const lineAll = d3
      .line()
      .x((d) => x(new Date(d.t * 1000)))
      .y((d) => y(d.flows))
      .curve(d3.curveMonotoneX);

    const lineFlag = d3
      .line()
      .x((d) => x(new Date(d.t * 1000)))
      .y((d) => y(d.flagged))
      .curve(d3.curveMonotoneX);

    this.areaAllPath.datum(visible).attr("d", areaAll);
    this.areaFlagPath.datum(visible).attr("d", areaFlag);
    this.lineAllPath.datum(visible).attr("d", lineAll);
    this.lineFlagPath.datum(visible).attr("d", lineFlag);

    const lastPt = visible[visible.length - 1] || { t: latestT, flows: 0, flagged: 0 };
    const endX = w - m.right + 6;
    const allY = y(lastPt.flows);
    let flagY = y(lastPt.flagged);
    if (Math.abs(flagY - allY) < 13) {
      flagY = Math.min(h - m.bottom - 2, allY + 13);
    }

    this.labelAll.attr("x", endX).attr("y", Math.max(m.top + 8, allY + 3));
    this.labelFlag.attr("x", endX).attr("y", Math.max(m.top + 20, flagY + 3));

    this.hoverOverlay
      .attr("x", m.left)
      .attr("y", m.top)
      .attr("width", plotW)
      .attr("height", plotH);

    this._renderAnnotations(incidents, minT, latestT, x, y, byT);
  }

  _renderAnnotations(incidents, minT, latestT, x, y, byT) {
    const laneYs = [15, 42];
    const minSpacing = 194;
    const placedLanes = [[], []];
    const chosen = [];

    // Filter incidents in window, prioritising higher severity / larger incidents first.
    const sevScore = { frontpage: 3, warning: 2, notice: 1 };
    const candidates = incidents
      .filter((inc) => inc.end >= minT && inc.start <= latestT)
      .slice()
      .sort((a, b) => {
        const ds = (sevScore[b.severity] || 0) - (sevScore[a.severity] || 0);
        if (ds !== 0) return ds;
        return b.flow_count - a.flow_count || b.end - a.end;
      });

    for (const inc of candidates) {
      if (chosen.length >= 4) break;
      const tAnchor = Math.max(minT, Math.min(latestT, inc.start));
      const ax = x(new Date(tAnchor * 1000));
      const clampedX = Math.max(this.margin.left + 6, Math.min(this.width - 192, ax));

      let assignedLane = -1;
      for (let lane = 0; lane < 2; lane += 1) {
        const conflict = placedLanes[lane].some((px) => Math.abs(px - clampedX) < minSpacing);
        if (!conflict) {
          assignedLane = lane;
          placedLanes[lane].push(clampedX);
          break;
        }
      }
      if (assignedLane < 0) continue;

      const sec = Math.floor(tAnchor);
      const bucket = byT.get(sec);
      const anchorVal = bucket ? bucket.flagged : 0;
      const rawNote = String(inc.annotation || `${inc.category}: ${inc.flow_count} flows`);
      const shortNote = rawNote.length > 34 ? `${rawNote.slice(0, 33)}…` : rawNote;

      chosen.push({
        id: inc.id,
        ax,
        textX: clampedX,
        laneY: laneYs[assignedLane],
        ay: y(anchorVal),
        category: inc.category,
        note: shortNote,
      });
    }

    const groups = this.gAnnotations
      .selectAll("g.chart-annotation-group")
      .data(chosen, (d) => d.id)
      .join((enter) => {
        const g = enter.append("g").attr("class", "chart-annotation-group");
        g.append("line").attr("class", "anno-leader");
        g.append("circle").attr("class", "anno-dot").attr("r", 2.5);
        g.append("rect").attr("class", "anno-highlight");
        g.append("text").attr("class", "chart-annotation-text");
        return g;
      });

    groups
      .on("click", (_, d) => {
        if (this.onSelectIncident) this.onSelectIncident(d.id);
      });

    groups
      .select("line.anno-leader")
      .attr("x1", (d) => d.ax)
      .attr("x2", (d) => d.ax)
      .attr("y1", (d) => d.ay)
      .attr("y2", (d) => d.laneY + 4)
      .attr("stroke", "#1A1814")
      .attr("stroke-width", 0.9)
      .attr("stroke-dasharray", "2 2");

    groups
      .select("circle.anno-dot")
      .attr("cx", (d) => d.ax)
      .attr("cy", (d) => d.ay)
      .attr("fill", "#D8402A");

    groups
      .select("text.chart-annotation-text")
      .attr("x", (d) => d.textX + 4)
      .attr("y", (d) => d.laneY)
      .text((d) => d.note);

    groups.each(function (d) {
      const textEl = this.querySelector("text.chart-annotation-text");
      const rectEl = this.querySelector("rect.anno-highlight");
      if (textEl && rectEl) {
        const measured = typeof textEl.getComputedTextLength === "function"
          ? textEl.getComputedTextLength()
          : d.note.length * 5.4;
        rectEl.setAttribute("x", String(d.textX + 2));
        rectEl.setAttribute("y", String(d.laneY - 11));
        rectEl.setAttribute("width", String(Math.min(188, Math.max(44, measured + 5))));
        rectEl.setAttribute("height", "14");
        rectEl.setAttribute("fill", "rgba(242, 212, 92, 0.55)");
      }
    });
  }
}
