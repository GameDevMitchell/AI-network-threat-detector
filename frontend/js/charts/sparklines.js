/**
 * D3 v7.9.0 120x22 SVG sparkline per detector row on The Model Desk.
 */

export function renderSparkline(svgEl, scores, threshold) {
  const d3 = window.d3;
  const w = 120;
  const h = 22;
  const padY = 3;

  const hasThresh = typeof threshold === "number" && Number.isFinite(threshold);
  const svg = d3.select(svgEl).attr("viewBox", `0 0 ${w} ${h}`);
  const pts = scores && scores.length ? scores : [0, 0];
  const minVal = hasThresh ? Math.min(threshold, d3.min(pts) ?? 0) : (d3.min(pts) ?? 0);
  const maxVal = hasThresh
    ? Math.max(threshold * 1.1, d3.max(pts) ?? 1, minVal + 1e-4)
    : Math.max(d3.max(pts) ?? 1, minVal + 1e-4);

  const x = d3
    .scaleLinear()
    .domain([0, Math.max(1, pts.length - 1)])
    .range([2, w - 4]);

  const y = d3
    .scaleLinear()
    .domain([minVal, maxVal])
    .range([h - padY, padY]);

  const threshData = hasThresh ? [y(threshold)] : [];
  svg
    .selectAll("line.spark-thresh")
    .data(threshData)
    .join("line")
    .attr("class", "spark-thresh")
    .attr("x1", 2)
    .attr("x2", w - 4)
    .attr("y1", (d) => d)
    .attr("y2", (d) => d)
    .attr("stroke", "rgba(26, 24, 20, 0.35)")
    .attr("stroke-width", 1)
    .attr("stroke-dasharray", "2 2");

  const line = d3
    .line()
    .x((_, i) => x(i))
    .y((d) => y(d));

  svg
    .selectAll("path.spark-line")
    .data([pts])
    .join("path")
    .attr("class", "spark-line")
    .attr("fill", "none")
    .attr("stroke", "#1A1814")
    .attr("stroke-width", 1.2)
    .attr("d", line);

  const lastVal = pts[pts.length - 1];
  svg
    .selectAll("circle.spark-dot")
    .data([{ idx: pts.length - 1, val: lastVal }])
    .join("circle")
    .attr("class", "spark-dot")
    .attr("cx", (d) => x(d.idx))
    .attr("cy", (d) => y(d.val))
    .attr("r", 2.2)
    .attr("fill", hasThresh && lastVal >= threshold ? "#D8402A" : "#1A1814");
}
