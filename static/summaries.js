// @ts-check
// The day summaries (templates/summaries.html): the calendar's days and the axis's list pick the day shown under the
// calendar (its address keeps it, #YYYY-MM-DD), the latest at first; and "Udostępnij" a day: the system's share
// sheet with the image where it takes files (phones, mostly), else with the link only; where there is no share
// sheet, the link is copied.
(() => {
  const days = /** @type {HTMLElement[]} */ ([...document.querySelectorAll("section.day[data-day]")]);
  if (!days.length) return;
  const copied = document.getElementById("sum-page")?.dataset.copied || "";
  document.documentElement.classList.add("sum-one");

  /** shows one day (the hash's, else the latest); the links to it marked */
  const show = (/** @type {string} */ want, /** @type {boolean} */ scroll) => {
    const day = days.find((d) => d.dataset.day === want) || days[0];
    for (const d of days) d.hidden = d !== day;
    for (const a of document.querySelectorAll("[data-day-link]")) {
      if (a.getAttribute("data-day-link") === day.dataset.day) a.setAttribute("aria-current", "true");
      else a.removeAttribute("aria-current");
    }
    if (scroll) day.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  };
  show(location.hash.slice(1), false);
  window.addEventListener("hashchange", () => show(location.hash.slice(1), true));

  document.addEventListener("click", async (e) => {
    const button = /** @type {HTMLElement | null} */ (/** @type {HTMLElement} */ (e.target).closest("[data-share]"));
    if (!button) return;
    const id = button.dataset.share || "";
    const url = new URL(`#${id}`, location.href).href;
    if (navigator.share) {
      /** @type {File[] | undefined} */
      let files;
      try {
        if (button.dataset.image) {
          const blob = await (await fetch(button.dataset.image)).blob();
          const file = new File([blob], `sejmomat-${id}.png`, { type: "image/png" });
          if (navigator.canShare?.({ files: [file] })) files = [file];
        }
      } catch { /* share without the image */ }
      navigator.share({ title: document.title, url, ...(files && { files }) }).catch(() => {});
      return;
    }
    try {
      await navigator.clipboard.writeText(url);
      const label = button.textContent;
      button.textContent = copied;
      setTimeout(() => { button.textContent = label; }, 2000);
    } catch { location.hash = id; }
  });
})();
