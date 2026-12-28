// @ts-check
// "Porównaj" on MP and club pages (templates/_profile.html versus): two MPs, or two clubs, vote by vote. The build
// writes every vote of the term in order (dane/glosowania-indeks.json: [sitting, number, day, short name, agenda]),
// each MP's ballot in every vote as one letter (dane/glosy-posla/<id>.json: Y, N, A, X; "." when not an MP then) and
// each club's line (dane/linie-klubow.json: Y, N, A; "s" split; "." no line or not there), sejmomat/profiles.py.
// Two MPs agree in a vote both cast (Y, N, A) the same way; two clubs in a vote where both had a line (as the club
// page's "Zgodność" counts it). The other one is kept in the address (?porownaj=<id>), so a comparison can be linked.
(() => {
  const found = /** @type {HTMLDetailsElement | null} */ (document.querySelector("[data-versus]"));
  const SM = /** @type {any} */ (window).SM, C = /** @type {any} */ (window).SM_CLUBS;
  if (!found || !SM) return;
  const box = found;
  const { el } = SM;
  const kind = box.dataset.kind, id = box.dataset.id || "", src = box.dataset.src || "", base = box.dataset.root || "";
  const L = JSON.parse(box.dataset.labels || "{}");
  const pick = /** @type {HTMLInputElement | HTMLSelectElement} */ (box.querySelector("[data-versus-other]"));
  const out = /** @type {HTMLElement} */ (box.querySelector(".versus-out"));
  const SHOWN = 20;
  const dayFmt = new Intl.DateTimeFormat(document.documentElement.lang === "en" ? "en-GB" : "pl-PL", { day: "numeric", month: "short", year: "numeric" });
  /** @type {Promise<any[]> | null} */
  let index = null;
  /** @type {Promise<Record<string, string>> | null} */
  let lines = null;
  /** @type {Record<string, string>} */
  let names = {};
  const fmt = new Intl.NumberFormat(document.documentElement.lang === "en" ? "en-GB" : "pl-PL", { style: "percent", minimumFractionDigits: 1, maximumFractionDigits: 1 });

  /** @param {string} who @returns {Promise<string>} */
  const ballotsOf = (who) => (kind === "mp" ? SM.json(`${src}glosy-posla/${who}.json`)
    : (lines ||= SM.json(`${src}linie-klubow.json`)).then((/** @type {Record<string, string>} */ all) => all[who] || ""));

  // an MP's name picked from the list: the names come from dane/poslowie.json
  if (kind === "mp") {
    const list = /** @type {HTMLDataListElement | null} */ (box.querySelector("datalist"));
    SM.json(`${src}poslowie.json`).then((/** @type {Record<string, string>} */ all) => {
      names = all;
      const sorted = Object.entries(all).filter(([k]) => k !== id)
        .sort((a, b) => a[1].split(" ").slice(-1)[0].localeCompare(b[1].split(" ").slice(-1)[0], "pl"));
      list?.append(...sorted.map(([, n]) => el("option", { value: n })));
      fromAddress();
    }).catch(() => {});
  }

  /** @param {string} value @returns {string} the id of what was picked, or "" */
  const idOf = (value) => {
    if (kind !== "mp") return value;
    const v = value.trim().toLowerCase();
    return Object.keys(names).find((k) => names[k].toLowerCase() === v && k !== id) || "";
  };
  /** @param {string} who */
  const nameOf = (who) => (kind === "mp" ? names[who] || who : C ? C.label(who) : who);
  /** @param {string} code @param {string} who */
  const figure = (code, who) => {
    const i = el("i", { className: `vfig ${code === "s" ? "A" : code}`, role: "img", ariaLabel: L.vote_names[code] || code });
    if (kind === "club" && C) i.style.setProperty("--kc", C.colourVar(who));
    return i;
  };

  /** @param {string} other */
  const show = async (other) => {
    out.replaceChildren(el("p", { className: "muted", textContent: L.loading }));
    try {
      const [idx, a, b] = await Promise.all([(index ||= SM.json(`${src}glosowania-indeks.json`)), ballotsOf(id), ballotsOf(other)]);
      const cast = "YNA";   // a ballot cast, or a club's line
      let both = 0, same = 0;
      /** @type {number[]} */
      const diffs = [];
      for (let i = 0; i < idx.length; i++) {
        const x = a[i], y = b[i];
        if (!x || !y || !cast.includes(x) || !cast.includes(y)) continue;
        both++;
        if (x === y) same++;
        else diffs.push(i);
      }
      const url = new URL(location.href);
      url.searchParams.set("porownaj", other);
      history.replaceState(null, "", url);
      if (!both) {
        out.replaceChildren(el("p", { className: "muted", textContent: L.none }));
        return;
      }
      const rows = diffs.reverse().map((i) => {
        const [s, n, day, short, agenda] = idx[i];
        return el("tr", {}, el("td", { className: "nowrap", textContent: dayFmt.format(new Date(`${day}T12:00`)) }),
          el("td", {}, el("a", { href: `${base}glosowanie/${s}-${n}.html`, textContent: short }), el("div", { className: "snippet", textContent: agenda })),
          el("td", { className: "fig-cell" }, figure(a[i], id), " ", L.vote_names[a[i]] || ""),
          el("td", { className: "fig-cell" }, figure(b[i], other), " ", L.vote_names[b[i]] || ""));
      });
      const body = el("tbody", {}, rows.slice(0, SHOWN));
      const more = rows.length > SHOWN ? el("button", { type: "button", className: "btn2", textContent: `${L.more} (${rows.length - SHOWN})` }) : null;
      more?.addEventListener("click", () => { body.append(...rows.slice(SHOWN)); more.remove(); });
      out.replaceChildren(
        el("p", { className: "versus-sum" }, el("b", { textContent: fmt.format(same / both) }), ` ${L.same}: ${same} / ${both}. ${L.both}: ${both}; ${L.diff}: ${both - same}.`),
        el("div", { className: "versus-bar", ariaHidden: "true" }, el("i", { style: `width:${(same / both * 100).toFixed(1)}%` })),
        diffs.length ? el("h3", { textContent: L.list }) : null,
        diffs.length ? el("div", { className: "table-scroll" }, el("table", {},
          el("thead", {}, el("tr", {}, el("th", { textContent: L.date }), el("th", { textContent: L.vote }),
            el("th", { textContent: nameOf(id) }), el("th", { textContent: nameOf(other) }))), body)) : null,
        more,
        el("p", { className: "muted small" }, el("a", { href: url.href, textContent: L.share })),
      );
      /** @type {any} */ (window).smTrack?.("compare_open", { feature: kind });
    } catch {
      out.replaceChildren(el("p", { className: "muted", textContent: L.failed }));
    }
  };

  pick.addEventListener("change", () => {
    const other = idOf(pick.value);
    if (other) show(other);
  });
  if (pick instanceof HTMLInputElement) {
    pick.addEventListener("input", () => {
      const other = idOf(pick.value);
      if (other) show(other);
    });
  }
  if (kind !== "mp") fromAddress();   // an MP's comparison waits for the names (above)
  function fromAddress() {
    const other = new URLSearchParams(location.search).get("porownaj");
    if (!other || other === id) return;
    box.open = true;
    pick.value = kind === "mp" ? names[other] || "" : other;
    show(other);
  }
})();
