// "Nagranie" on a sitting's agenda (templates/sitting.html): the debate on an
// item, cut from the Sejm's stream of that day (from the first speech on the
// item to the last), played under the item with hls.js, loaded on the first
// click (an iPhone plays HLS itself); and each speech in an item's list of
// speakers (▶ by the name). One video at a time.
// A recording of a debate gets its chapters (who spoke when, each a jump) under the video; every recording gets
// captions from the transcript (off until turned on in the player's menu): static/captions.js, the day's file
// dane/napisy/<sitting>-<date>.json named by the button's data-cap (and data-num for a single speech).
(() => {
  const script = document.currentScript;
  const D = script.dataset;
  let current = null;
  let chapters = null;
  const loadHls = () => window.Hls ? Promise.resolve() : new Promise((resolve, reject) => {
    const s = Object.assign(document.createElement("script"), { src: script.dataset.hls, onload: resolve, onerror: reject });
    document.head.append(s);
  });

  // a speech in an item's list of speakers: "video,start,stop" (seconds), the
  // videos listed on the list's <details>
  const speechClip = (button) => {
    const [i, start, stop] = button.dataset.c.split(",").map(Number);
    const bases = JSON.parse(button.closest("details[data-bases]").dataset.bases);
    return `${bases[i]}?start=${start * 1000}&stop=${stop * 1000}`;
  };

  // "Nowak (KO)" or, for a minister or the chair, the function
  const who = (st) => st[3] && st[4] ? `${st[2]} (${window.SM_CLUBS ? SM_CLUBS.label(st[4]) : st[4]})` : st[3] ? st[2] : `${st[5]} ${st[2]}`.trim();

  // chapters and captions of a recording, once the day's statements have come: those inside the recording (a
  // debate) or the one speech named by the button
  const decorate = async (button, video, clip) => {
    const key = button.dataset.cap;
    if (!key) return;
    let rows;
    try {
      rows = await SM_CAPTIONS.day(D.cap, key);
    } catch {
      return;   // no captions, nothing else lost
    }
    if (!video.isConnected) return;
    const { start, stop } = SM_CAPTIONS.span(clip);
    const inside = button.dataset.num ? [rows[button.dataset.num]].filter(Boolean)
      : Object.values(rows).filter((st) => st[0] >= start && st[0] < stop).sort((a, b) => a[0] - b[0]);
    if (!inside.length) return;
    SM_CAPTIONS.attach(video, SM_CAPTIONS.cues(inside, start), D.lCaptions, "pl");
    if (button.dataset.num) return;
    const rowsEls = inside.map((st) => {
      const at = Math.max(0, st[0] - start);
      const row = document.createElement("button");
      row.type = "button";
      row.className = "ch-row";
      row.dataset.at = String(at);
      row.append(Object.assign(document.createElement("span"), { className: "ch-time", textContent: SM_CAPTIONS.clock(at) }), ` ${who(st)}`);
      row.addEventListener("click", () => {
        video.currentTime = Math.max(0, at - 1);
        video.play().catch(() => {});
      });
      const li = document.createElement("li");
      li.append(row);
      if (!st[3]) li.className = "ch-other";   // a minister, the chair
      return li;
    });
    const list = Object.assign(document.createElement("ol"), { className: "ch-list" });
    list.append(...rowsEls);
    const note = Object.assign(document.createElement("p"), { className: "muted ch-note", textContent: D.lNote });
    const box = Object.assign(document.createElement("details"), { className: "clip-chapters", open: true });
    box.append(Object.assign(document.createElement("summary"), { textContent: `${D.lChapters}: ${inside.length}` }), list, note);
    video.after(box);
    chapters = box;
    // the one being spoken now lit and kept in view in the list
    const marks = rowsEls.map((li) => li.firstElementChild);
    let lit = null;
    video.addEventListener("timeupdate", () => {
      const t = video.currentTime + 1;
      const now = marks.findLast((m) => Number(m.dataset.at) <= t) || null;
      if (now === lit) return;
      lit?.classList.remove("ch-now");
      now?.classList.add("ch-now");
      if (now && list.scrollHeight > list.clientHeight) list.scrollTop = now.offsetTop - list.clientHeight / 3;
      lit = now;
    });
  };

  document.addEventListener("click", async (e) => {
    const button = e.target.closest("button[data-clip], button[data-c]");
    if (!button) return;
    current?.remove();   // the hls.js instance goes with its video
    chapters?.remove();
    chapters = null;
    document.querySelector(".sp-playing")?.classList.remove("sp-playing");
    const video = Object.assign(document.createElement("video"), { controls: true, playsInline: true, className: "clip-video" });
    const failed = () => video.replaceWith(Object.assign(document.createElement("p"), { className: "muted", textContent: script.dataset.failed }));
    let clip;
    if (button.dataset.c) {
      // a speech: above the list of speakers, which stays as it is, its row marked
      clip = speechClip(button);
      button.closest("details").querySelector("summary").after(video);
      button.closest("li").classList.add("sp-playing");
    } else {
      // the whole debate: under the item's line of links
      clip = button.dataset.clip;
      button.closest("p").after(video);
    }
    current = video;
    // hls.js wherever it can run; the browser's own HLS where it cannot (iPhone)
    if (!window.MediaSource && video.canPlayType("application/vnd.apple.mpegurl")) {
      video.src = clip;
    } else {
      try {
        await loadHls();
      } catch {
        failed();
        return;
      }
      const hls = new window.Hls();
      hls.on(window.Hls.Events.ERROR, (_, d) => d.fatal && failed());
      hls.loadSource(clip);
      hls.attachMedia(video);
      new MutationObserver((_, obs) => {
        if (!video.isConnected) {
          hls.destroy();
          obs.disconnect();
        }
      }).observe(video.parentNode, { childList: true });
    }
    video.play().catch(() => {});
    decorate(button, video, clip);
  });
})();
