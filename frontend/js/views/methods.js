/**
 * Methods view (#/methods) — Phase 6 placeholder until Phase 6 implementation.
 */

export function mount(container) {
  container.textContent = "";
  const sec = document.createElement("section");
  sec.style.padding = "32px 0";
  const h = document.createElement("h2");
  h.className = "section-label";
  h.textContent = "METHODS";
  const p = document.createElement("p");
  p.textContent = "Methods & Limitations page scheduled for Phase 6.";
  sec.append(h, p);
  container.appendChild(sec);
}
