// The country map of the constituencies (templates/_map.html, sejmomat/geo.py): buttons switch the measure it is
// coloured by (each area carries data-fill-<key> and data-value-<key> for every measure) together with its legend, and
// the constituency under the pointer or the keyboard's focus opens its card beside the map. On a touch screen the first
// tap opens the card and the next follows the link. Without this script the map shows its first measure and every
// area still links to its constituency.
document.querySelectorAll("[data-map]").forEach((fig) => {
  const buttons = [...fig.querySelectorAll("[data-layer]")];
  const areas = [...fig.querySelectorAll(".dmap-area")];
  const cards = new Map([...fig.querySelectorAll("[data-card]")].map((c) => [c.dataset.card, c]));

  const show = (key) => {
    for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.layer === key));
    for (const a of areas) {
      a.querySelector("path").style.fill = a.getAttribute(`data-fill-${key}`) || "";
      a.setAttribute("aria-label", `${a.dataset.name}: ${a.getAttribute(`data-value-${key}`)}`);
    }
    for (const l of fig.querySelectorAll("[data-legend]")) l.hidden = l.dataset.legend !== key;
  };
  for (const b of buttons) b.addEventListener("click", () => show(b.dataset.layer));
  fig.querySelector(".dmap-bar").hidden = !buttons.length;

  // the same constituency is drawn twice when it has an inset: both light up
  let current = "";
  const open = (num) => {
    if (num === current) return;
    current = num;
    for (const a of areas) a.classList.toggle("on", a.dataset.num === num);
    for (const [n, c] of cards) c.hidden = n !== num;
  };
  const area = (e) => e.target.closest?.(".dmap-area");
  let touch = false;   // the pointer that just went down (a click carries no pointer type in every browser)
  fig.addEventListener("pointerdown", (e) => { touch = e.pointerType === "touch"; });
  const over = (e) => {
    const a = area(e);
    if (a && e.pointerType !== "touch") open(a.dataset.num);
  };
  fig.addEventListener("pointerover", over);
  fig.addEventListener("focusin", over);
  fig.addEventListener("click", (e) => {
    const a = area(e);
    if (!a || !touch || current === a.dataset.num) return;
    e.preventDefault();
    open(a.dataset.num);
  });
});
