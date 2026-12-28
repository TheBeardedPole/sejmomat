// The country map of the constituencies (templates/_map.html, sejmomat/geo.py): buttons switch the measure it is
// coloured by (each area carries data-fill-<key> and data-value-<key> for every measure), and the constituency under
// the pointer or the keyboard's focus is named with its value under the map. Without this script the map shows its
// first measure and every area still links to its constituency.
document.querySelectorAll("[data-map]").forEach((fig) => {
  const buttons = [...fig.querySelectorAll("[data-layer]")];
  const areas = [...fig.querySelectorAll(".dmap-area")];
  const info = fig.querySelector(".dmap-info");
  let layer = buttons[0]?.dataset.layer;

  const show = (key) => {
    layer = key;
    for (const b of buttons) b.setAttribute("aria-pressed", String(b.dataset.layer === key));
    for (const a of areas) {
      a.querySelector("path").style.fill = a.getAttribute(`data-fill-${key}`) || "";
      a.setAttribute("aria-label", `${a.dataset.name}: ${a.getAttribute(`data-value-${key}`)}`);
    }
    for (const l of fig.querySelectorAll("[data-legend]")) l.hidden = l.dataset.legend !== key;
    info.textContent = "";
  };
  for (const b of buttons) b.addEventListener("click", () => show(b.dataset.layer));
  fig.querySelector(".dmap-layers").hidden = !buttons.length;

  // the same constituency is drawn twice when it has an inset: both light up
  const mark = (num) => { for (const a of areas) a.classList.toggle("on", a.dataset.num === num); };
  const name = (e) => {
    const a = e.target.closest?.(".dmap-area");
    if (!a) return;
    mark(a.dataset.num);
    info.textContent = `${a.dataset.name}: ${a.getAttribute(`data-value-${layer}`)}`;
  };
  fig.addEventListener("pointerover", name);
  fig.addEventListener("focusin", name);
  fig.querySelector("svg").addEventListener("pointerleave", () => mark(null));
});
