// "Poproś o streszczenie AI" (templates/_ai.html ai_request): asks server/ai-request.php for a
// challenge, solves a small proof of work (a second or so; keeps scripts from sending thousands of
// requests) and sends the request. The owner approves each one on Discord (tools/discord/bot.py).
// The browser remembers what it asked for, so the button stays "zgłoszone" on a return visit.
(function () {
  const KEY = "sejmomat-ai-prosby";
  const asked = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch (e) { return []; } };
  const remember = (druk) => {
    try { localStorage.setItem(KEY, JSON.stringify([...new Set([...asked(), druk])].slice(-200))); } catch (e) { /* private mode */ }
  };
  const pl = document.documentElement.lang !== "en";
  const T = pl ? {
    working: "Wysyłam…", done: "Zgłoszone", thanks: "Dziękujemy. Prośba czeka na sprawdzenie.",
    count: (n) => n > 1 ? ` Prosi o nie ${n} ${n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20) ? "osoby" : "osób"}.` : "",
    states: { review: "Streszczenie jest w przygotowaniu.", published: "Streszczenie jest gotowe i pojawi się po najbliższej aktualizacji strony.",
              rejected: "Tym razem bez streszczenia.", blocked: "Ten druk nie dostanie streszczenia." },
    failed: "Nie udało się wysłać prośby. Spróbuj później.",
  } : {
    working: "Sending…", done: "Requested", thanks: "Thank you. The request is waiting to be checked.",
    count: (n) => n > 1 ? ` ${n} people asked for it.` : "",
    states: { review: "The summary is being prepared.", published: "The summary is ready and appears with the next site update.",
              rejected: "No summary this time.", blocked: "This print will not get a summary." },
    failed: "The request could not be sent. Please try later.",
  };

  async function sha256(text) {
    return new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)));
  }
  function zeroBits(bytes, bits) {
    for (let i = 0; i < bits; i++) if (bytes[i >> 3] & (0x80 >> (i & 7))) return false;
    return true;
  }
  async function solve(challenge, bits) {
    for (let n = 0; ; n++) {
      if (zeroBits(await sha256(`${challenge}:${n}`), bits)) return n;
    }
  }
  function show(box, message, done) {
    box.querySelector(".note").textContent = message;
    const btn = box.querySelector("button");
    if (done) { btn.disabled = true; btn.textContent = T.done; }
  }

  document.querySelectorAll(".ai-request").forEach((box) => {
    const druk = box.dataset.druk, url = box.dataset.endpoint, btn = box.querySelector("button");
    if (asked().includes(druk)) {
      show(box, T.thanks, true);
      fetch(`${url}?a=status&druk=${encodeURIComponent(druk)}`).then((r) => r.json()).then((s) => {
        if (T.states[s.state]) show(box, T.states[s.state], true);
      }).catch(() => {});
    }
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const label = btn.textContent;
      btn.textContent = T.working;
      try {
        const ch = await (await fetch(`${url}?a=challenge&druk=${encodeURIComponent(druk)}`)).json();
        if (ch.error) throw new Error(ch.error);
        const nonce = await solve(ch.challenge, ch.bits);
        const res = await fetch(`${url}?a=request`, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ druk, challenge: ch.challenge, nonce, website: box.querySelector(".hp").value }),
        });
        const out = await res.json();
        if (!res.ok) throw new Error(out.error || T.failed);
        remember(druk);
        show(box, (T.states[out.state] || T.thanks) + (T.states[out.state] ? "" : T.count(out.count || 1)), true);
        if (window.smTrack) window.smTrack("ai_request", { item_id: druk });
      } catch (e) {
        btn.disabled = false;
        btn.textContent = label;
        box.querySelector(".note").textContent = (e && e.message) || T.failed;
      }
    });
  });
})();
