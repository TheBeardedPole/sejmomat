// @ts-check
// A bill's page (templates/bill.html): the hall in the bill's decisive vote, each seat its MP's vote as a figure in
// the club's colour (static/hall.js figures, static/frame.css), in the page's side column.
(() => {
  "use strict";
  const w = /** @type {any} */ (window);
  const box = /** @type {HTMLElement | null} */ (document.querySelector("[data-vote-hall]"));
  if (!box || !w.SejmHall) return;
  /** @type {Record<string, Record<string, number[]>>} */
  const ballots = JSON.parse(box.dataset.ballots || "{}");
  /** @type {Map<number, string>} */
  const vote = new Map();
  /** @type {Map<number, string>} */
  const club = new Map();
  for (const [c, groups] of Object.entries(ballots)) {
    for (const [code, ids] of Object.entries(groups)) for (const id of ids) { vote.set(Number(id), code); club.set(Number(id), c); }
  }
  w.SM.json(box.dataset.plan).then((/** @type {any} */ plan) => {
    const { svg } = w.SejmHall.draw(plan, {
      label: box.dataset.label, has: (/** @type {number} */ mp) => vote.has(mp),
      figures: { vote: (/** @type {number} */ mp) => vote.get(mp) || "X", colour: (/** @type {number} */ mp) => w.SM_CLUBS.colourVar(club.get(mp) || "") },
    });
    box.append(svg);
  }).catch(() => { box.hidden = true; });
})();
