// "Poproś o streszczenie AI" (templates/_ai.html ai_request): asks server/ai-request.php for a
// challenge, solves a small proof of work (a second or so; keeps scripts from sending thousands of
// requests) and sends the request. The owner approves each one on Discord (tools/discord/bot.py).
// The browser remembers what it asked for, so the button stays "zgłoszone" on a return visit.
(function () {
  window.gettext ||= (s) => s;   // pages built before templates/base.html defined it: Polish until the rebuild
  const KEY = "sejmomat-ai-prosby";
  const asked = () => { try { return JSON.parse(localStorage.getItem(KEY)) || []; } catch (e) { return []; } };
  const remember = (druk) => {
    try { localStorage.setItem(KEY, JSON.stringify([...new Set([...asked(), druk])].slice(-200))); } catch (e) { /* private mode */ }
  };
  // Polish as written, English from the catalog (gettext, templates/base.html)
  const T = {
    working: gettext("Wysyłam…"), done: gettext("Zgłoszone"), thanks: gettext("Dziękujemy. Prośba czeka na sprawdzenie."),
    count: (n) => n > 1 ? " " + gettext(n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 10 || n % 100 >= 20)
      ? "Prosi o nie {n} osoby." : "Prosi o nie {n} osób.").replace("{n}", n) : "",
    states: { review: gettext("Streszczenie jest w przygotowaniu."),
              published: gettext("Streszczenie jest gotowe i pojawi się po najbliższej aktualizacji strony."),
              rejected: gettext("Tym razem bez streszczenia."), blocked: gettext("Ten druk nie dostanie streszczenia.") },
    failed: gettext("Nie udało się wysłać prośby. Spróbuj później."),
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
        window.smTrack?.("ai_request_result", { item_type: "print", status: ["rejected", "blocked"].includes(out.state) ? "rejected" : out.state === "new" && out.count === 1 ? "accepted" : "already_requested" });
      } catch (e) {
        window.smTrack?.("ai_request_result", { item_type: "print", status: "error", error_type: "request" });
        btn.disabled = false;
        btn.textContent = label;
        box.querySelector(".note").textContent = (e && e.message) || T.failed;
      }
    });
  });
})();
