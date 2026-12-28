// @ts-check
// The home page's blocks (templates/index.html, data-home-block) in the frame's regions as the reader's layout
// asks (static/frame.css: <html data-uklad> sala, dziennik or pulpit): the hall is the map in Sala, a note in the
// journal's margin in Dziennik, the detail beside the list in Pulpit. Run from the end of the side region, before
// the page is first drawn, and again whenever the layout changes (static/header.js). Without scripts the blocks
// stay as written: the axis, the content, the side. The live box and anything else not named keep their place:
// moving a playing video would stop it.
(() => {
  const frame = document.querySelector(".frame");
  if (!frame) return;
  /** @type {Record<string, HTMLElement | null>} */
  const regions = {
    axis: frame.querySelector(".frame-axis"),
    main: frame.querySelector(".frame-main"),
    side: frame.querySelector(".frame-side"),
  };
  /** @type {Record<string, HTMLElement>} */
  const blocks = {};
  document.querySelectorAll("[data-home-block]").forEach((b) => { blocks[/** @type {HTMLElement} */ (b).dataset.homeBlock || ""] = /** @type {HTMLElement} */ (b); });
  // where each block goes, in order; the main region's blocks go before the live box
  /** @type {Record<string, Record<string, string[]>>} */
  const PLACES = {
    sala: { main: ["tx", "tematy", "sala", "posiedzenie"], side: ["skrot", "nadchodzace", "moi"], axis: ["os"] },
    dziennik: { axis: ["os"], main: ["tx", "skrot", "tematy", "posiedzenie"], side: ["sala", "nadchodzace", "moi"] },
    pulpit: { axis: ["skrot", "posiedzenie", "os"], main: ["tx", "tematy", "sala", "nadchodzace", "moi"], side: [] },
  };
  // Below the wide layouts the regions stack (static/frame.css: Sala and Dziennik from 1000px, Pulpit from 1180px),
  // so one column in the reading order the reader chose: the latest sitting's summary first, the broadcast card first
  // only while a broadcast is on (static/home.js marks .wg "live")
  const NARROW = { sala: 999, dziennik: 999, pulpit: 1179 };
  const ONE_COLUMN = ["skrot", "tx", "tematy", "sala", "posiedzenie", "nadchodzace", "moi", "os"];
  const wg = document.getElementById("w-sejmie");
  const place = () => {
    const layout = document.documentElement.dataset.uklad || "";
    const narrow = layout in NARROW && window.matchMedia(`(max-width: ${NARROW[layout] / 16}em)`).matches;
    const order = wg?.classList.contains("live") ? ["tx", ...ONE_COLUMN.filter((n) => n !== "tx")] : ONE_COLUMN;
    const map = narrow ? { main: order, axis: [], side: [] } : PLACES[layout];
    if (!map || !regions.main) return;
    const anchor = regions.main.querySelector(".live-box");
    for (const [region, names] of Object.entries(map)) {
      const host = regions[region];
      if (!host) continue;
      for (const name of names) {
        const b = blocks[name];
        if (!b) continue;
        if (region === "main" && anchor && anchor.parentElement === host) host.insertBefore(b, anchor);
        else host.append(b);
      }
    }
    // Sala keeps the sittings' list out: the map is the page; a region left empty is hidden and the frame drops it
    blocks.os?.toggleAttribute("hidden", layout === "sala");
    for (const [region, cls] of [["axis", "has-axis"], ["side", "has-side"]]) {
      const host = regions[region];
      if (!host) continue;
      const filled = [...host.children].some((c) => !c.hasAttribute("hidden") && c.tagName !== "SCRIPT");
      host.hidden = !filled;
      frame.classList.toggle(cls, filled);
    }
    document.documentElement.classList.add("home-placed");
  };
  place();
  // the reader's MPs' card shows itself later (static/home.js sends "sejmomat:home-place"): look again then
  document.addEventListener("sejmomat:home-place", place);
  new MutationObserver(place).observe(document.documentElement, { attributes: true, attributeFilter: ["data-uklad"] });
  // the broadcast starting or ending, and the window crossing a layout's breakpoint, reorder the blocks
  if (wg) new MutationObserver(place).observe(wg, { attributes: true, attributeFilter: ["class"] });
  for (const px of new Set(Object.values(NARROW))) window.matchMedia(`(max-width: ${px / 16}em)`).addEventListener?.("change", place);
})();
