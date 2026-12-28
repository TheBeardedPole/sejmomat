// @ts-check
// The hall of askers on the interpellations' overview (templates/questions.html, block side): every sitting MP's seat
// in one of five shades of the accent by how many questions they signed (the steps in data-steps: none, up to the
// second, third, fourth, more), the same scale for every club; hovering or tapping a seat names the MP and the count.
(function () {
  "use strict";
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-q-hall]"));
  const H = /** @type {any} */ (window).SejmHall;
  if (!box || !H) return;
  /** @type {Record<string, number>} */
  const counts = JSON.parse(box.dataset.counts || "{}");
  /** @type {number[]} */
  const steps = JSON.parse(box.dataset.steps || "[0,20,50,200]");
  /** @type {string[]} */
  const unit = JSON.parse(box.dataset.unit || "[]");
  /** @param {number} n */
  const step = (n) => n <= steps[0] ? 0 : n <= steps[1] ? 1 : n <= steps[2] ? 2 : n <= steps[3] ? 3 : 4;
  Promise.all([SM.json(box.dataset.plan || ""), SM.json(`${box.dataset.plan?.replace(/sala\.json$/, "")}poslowie.json`).catch(() => ({}))])
    .then(([plan, names]) => {
      const { svg } = H.draw(plan, { label: box.dataset.label, has: (/** @type {number} */ mp) => String(mp) in counts });
      for (const r of svg.querySelectorAll("rect[data-mp]")) {
        const mp = /** @type {SVGRectElement} */ (r).dataset.mp || "";
        const n = counts[mp] || 0;
        r.classList.add(`qh-${step(n)}`);
        const t = document.createElementNS("http://www.w3.org/2000/svg", "title");
        t.textContent = `${names[mp] || mp}: ${n} ${unit.length ? SM.plural(n, unit) : ""}`.trim();
        r.append(t);
      }
      svg.addEventListener("click", (/** @type {MouseEvent} */ e) => {
        const mp = /** @type {Element} */ (e.target).closest("rect[data-mp]")?.getAttribute("data-mp");
        if (mp) location.href = `${box.dataset.root || ""}posel/${mp}.html#interpelacje`;
      });
      box.append(svg);
    })
    .catch(() => {});
})();
