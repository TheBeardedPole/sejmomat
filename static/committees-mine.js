// @ts-check
// The reader's own MPs on the committee pages (templates/committees.html, committee.html): localStorage
// "sejmomat-moi-poslowie" (a list of {id, name, club}, kept by the header and the MP pages) against who sits
// where (dane/komisje.json from the build). On the list a mark by each of their committees and a card; on a
// committee's page a sentence saying whether any of them sits in it, their names lit in the members, the card.
// Also opens a meeting row (a <details>) the address points to (#posiedzenie-N), so bill pages' links land on it.
(function () {
  "use strict";
  const script = /** @type {HTMLScriptElement} */ (document.currentScript);

  const openTarget = () => {
    const el = location.hash ? document.getElementById(decodeURIComponent(location.hash.slice(1))) : null;
    if (el instanceof HTMLDetailsElement) { el.open = true; el.scrollIntoView({ block: "start" }); }
  };
  window.addEventListener("hashchange", openTarget);
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", openTarget); else openTarget();

  /** @type {{id: number, name: string, club?: string}[]} */
  let mine = [];
  try { mine = JSON.parse(localStorage.getItem("sejmomat-moi-poslowie") || "[]"); } catch { mine = []; }
  if (!Array.isArray(mine) || !mine.length) return;
  const root = script.dataset.root || "";
  const t = window.gettext;

  /** @param {string} name */
  const initials = (name) => { const w = name.split(/\s+/).filter(Boolean); return (w[0] || "").slice(0, 1) + (w.length > 1 ? w[w.length - 1].slice(0, 1) : ""); };
  /** @param {string} club */
  const colour = (club) => /** @type {any} */ (window).SM_CLUBS?.colourVar?.(club) || "var(--muted)";
  /** @param {string} f */
  const fn = (f) => f.startsWith("zastęp") ? t("zastępca przewodniczącego") : f;

  SM.json(script.dataset.src || "").then((/** @type {{committees: Record<string, {short: string, name: string}>, seats: Record<string, [string, string][]>}} */ data) => {
    // the card: each MP with their committees
    const list = document.querySelector("[data-mine-list]");
    const card = /** @type {HTMLElement | null} */ (document.querySelector("[data-mine-card]"));
    if (list && card) {
      list.replaceChildren(...mine.map((m) => {
        const seats = data.seats[String(m.id)] || [];
        return SM.el("div", { className: "km-mine-mp" },
          SM.el("p", {}, SM.el("a", { href: `${root}posel/${m.id}.html` }, SM.el("b", {}, m.name))),
          seats.length
            ? SM.el("ul", { className: "km-list" }, seats.map(([code, f]) => SM.el("li", {},
                SM.el("a", { href: `${root}komisja/${code}.html`, title: data.committees[code]?.name || code, lang: "pl" }, data.committees[code]?.short || code),
                f ? SM.el("span", { className: "muted" }, ", ", fn(f)) : "")))
            : SM.el("p", { className: "muted" }, t("Nie zasiada w żadnej komisji.")));
      }));
      card.hidden = false;
    }
    // the list: a mark by each committee one of them sits in
    for (const li of document.querySelectorAll("li[data-code]")) {
      const code = /** @type {HTMLElement} */ (li).dataset.code || "";
      const mark = li.querySelector("[data-mine-mark]");
      if (!mark) continue;
      mark.replaceChildren(...mine.filter((m) => (data.seats[String(m.id)] || []).some(([c]) => c === code))
        .map((m) => {
          const av = SM.el("i", { className: "km-myav", title: m.name }, initials(m.name));
          av.style.setProperty("--kc", colour(m.club || ""));
          return av;
        }));
    }
    // a committee's page: the sentence, and their names lit among the members
    const sentence = /** @type {HTMLElement | null} */ (document.querySelector("[data-mine-sentence]"));
    if (sentence) {
      const code = sentence.dataset.code || "";
      const here = mine.map((m) => ({ m, seat: (data.seats[String(m.id)] || []).find(([c]) => c === code) })).filter((x) => x.seat);
      sentence.replaceChildren(here.length
        ? SM.el("span", {}, t("Z Twoich posłów zasiada tu:") + " ", here.map(({ m, seat }, i) => [i ? ", " : "", SM.el("a", { href: `${root}posel/${m.id}.html` }, SM.el("b", {}, m.name)),
            seat && seat[1] ? ` (${fn(seat[1])})` : ""]), ".")
        : t("Nikt z Twoich posłów nie zasiada w tej komisji."));
      sentence.hidden = false;
      for (const { m } of here) for (const a of document.querySelectorAll(`[data-mp="${m.id}"]`)) a.classList.add("km-me");
    }
  }).catch(() => {});
})();
