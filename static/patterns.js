// The components' sample page (templates/patterns.html): the hall of the page's first vote, each seat its MP's
// vote as a figure in the club's colour (static/hall.js figures, static/frame.css).
(() => {
  const box = document.querySelector("[data-sample-hall]");
  if (!box || !window.SejmHall) return;
  /** @type {Record<string, Record<string, number[]>>} */
  const ballots = JSON.parse(box.dataset.ballots || "{}");
  const vote = new Map(), club = new Map();
  for (const [c, groups] of Object.entries(ballots)) {
    for (const [code, ids] of Object.entries(groups)) for (const id of ids) { vote.set(Number(id), code); club.set(Number(id), c); }
  }
  fetch(box.dataset.plan).then((r) => r.json()).then((plan) => {
    const { svg } = window.SejmHall.draw(plan, {
      label: box.dataset.label, has: (mp) => vote.has(mp),
      figures: { vote: (mp) => vote.get(mp) || "X", colour: (mp) => window.SM_CLUBS.colourVar(club.get(mp) || "") },
    });
    box.append(svg);
  }).catch(() => {});
})();
