/**
 * D3 v7.9.0 SVG dumbbell mini-chart showing normal median vs incident value in the Dispatch Drawer.
 */

export function renderDumbbell(containerEl, item) {
  const d3 = window.d3;
  const w = 440;
  const h = 34;
  const left = 18;
  const right = w - 18;

  const med = Number(item.normal_median || 0);
  const val = Number(item.value || 0);
  const lo = Math.min(med, val);
  const hi = Math.max(med, val);
  const span = Math.max(1e-6, hi - lo);
  const pad = span * 0.2;

  const x = d3
    .scaleLinear()
    .domain([lo - pad, hi + pad])
    .range([left, right]);

  const svg = d3
    .select(containerEl)
    .append("svg")
    .attr("width", "100%")
    .attr("viewBox", `0 0 ${w} ${h}`);

  const cy = 14;
  const xMed = x(med);
  const xVal = x(val);

  svg
    .append("line")
    .attr("x1", left)
    .attr("x2", right)
    .attr("y1", cy)
    .attr("y2", cy)
    .attr("stroke", "rgba(26, 24, 20, 0.16)")
    .attr("stroke-width", 1);

  svg
    .append("line")
    .attr("x1", xMed)
    .attr("x2", xVal)
    .attr("y1", cy)
    .attr("y2", cy)
    .attr("stroke", "#1A1814")
    .attr("stroke-width", 1.8);

  // Hollow dot for normal median.
  svg
    .append("circle")
    .attr("cx", xMed)
    .attr("cy", cy)
    .attr("r", 4.2)
    .attr("fill", "#EAE3D2")
    .attr("stroke", "#1A1814")
    .attr("stroke-width", 1.5);

  // Filled vermilion dot for incident value.
  svg
    .append("circle")
    .attr("cx", xVal)
    .attr("cy", cy)
    .attr("r", 4.5)
    .attr("fill", "#D8402A");

  const fmt = (n) => (Math.abs(n) >= 1000 ? n.toFixed(0) : Math.abs(n) >= 10 ? n.toFixed(1) : n.toFixed(3));
  svg
    .append("text")
    .attr("x", xMed)
    .attr("y", 30)
    .attr("text-anchor", "middle")
    .attr("font-family", "JetBrains Mono, monospace")
    .attr("font-size", 9)
    .attr("fill", "#4B463C")
    .text(`norm ${fmt(med)}`);

  const valAnchor = Math.abs(xVal - xMed) < 54 ? (xVal >= xMed ? "start" : "end") : "middle";
  svg
    .append("text")
    .attr("x", xVal)
    .attr("y", 30)
    .attr("text-anchor", valAnchor)
    .attr("font-family", "JetBrains Mono, monospace")
    .attr("font-size", 9)
    .attr("fill", "#B8301B")
    .text(`seen ${fmt(val)}`);
}
