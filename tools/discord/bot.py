"""The Sejmomat Discord bot (systemd: sejmomat-discord, on the VPS; laid out by setup_server.py).

- Ping roles: the buttons in #role add or remove 🔔 Posiedzenia / Sejmdle / Nowości.
- Live indicator: every minute asks server/youtube-live.php whether @Sejmomat is on air; the
  indicator channel's name, the bot's "Streaming" status and, on going live, a post in #na-żywo
  pinging 🔔 Posiedzenia with a thread for the day.
- Sejmowa liga (api/v1/fantasy/game.json, every FANTASY_EVERY): in #sejmowa-liga a new kolejka
  (pinging 🔔 Liga), a reminder REMIND_BEFORE its lock, and once a kolejka's points are final its
  best MP per position and the leaderboard's top 5 (server/fantasy.php?a=board).
- AI summaries: reads the readers' requests (server/ai-request.php) every QUEUE_EVERY; each new bill
  goes to #zatwierdzanie-ai (Generuj / Odrzuć / Zablokuj) and to #prośby-o-streszczenia (👍 to add
  weight). /streszczenie <druk> asks from Discord. After "Generuj", tools/discord/summarize.py
  writes the summary with `claude -p`; it comes back for review (Opublikuj / Opublikuj + przebuduj /
  Popraw… / Odrzuć). Publishing adds it to data/ai/bills.json, commits and pushes; the site shows it
  after the next build, the stream at once. Only the owner's clicks count.
- Summaries for the next sitting (sitting_ai.py): from noon a week before it and again the day before, the bills on its
  agenda without a summary are written, read a second time against the print (doubts shown above the buttons) and posted
  to #zatwierdzanie-ai, after a line saying what the agenda has and lacks.
- Kompas after each sitting: from noon on the day after a sitting's last day (the Sejm's planned dates,
  and its votes on sejmomat.pl), tools/kompas_sitting.py writes the sitting's question set (Sonnet;
  positions from the votes) and posts it to #zatwierdzanie-ai with a preview file (Opublikuj /
  Opublikuj + przebuduj / Napisz od nowa / Odrzuć). Publishing commits data/kompas_sittings/<N>.json;
  the set shows on /kompas after the next build. The owner's /kompas <posiedzenie> does one by hand.

- Reports of the VPS's jobs (backups and their weekly test; tools/discord/reports.py): every REPORTS_EVERY, each
  new file in /var/lib/sejmomat/reports is posted to #bot-log once.

Light on the stream's VPS: the service runs at Nice=15 with CPU and memory caps, and summaries
approved while the stream is live wait until it ends (HOLD_WHILE_LIVE).

Environment (/etc/sejmomat-discord.env): DISCORD_TOKEN, SEJMOMAT_AI_KEY; optional DISCORD_OWNER_ID
(default: the application's owner), GITHUB_TOKEN (fine-grained, Actions: write on the repo, for
"Opublikuj + przebuduj"), SEJMOMAT_GIT_SSH (deploy key used to push), CLAUDE_BIN.
"""
import asyncio
import io
import json
import logging
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import reports  # noqa: E402
import sitting_ai  # noqa: E402
import summarize  # noqa: E402

ROOT = summarize.ROOT
SITE = "https://sejmomat.pl"
REPO = "TheBeardedPole/sejmomat"
WARSAW = ZoneInfo("Europe/Warsaw")
STATE = Path(os.environ.get("STATE_DIRECTORY") or Path.home() / ".cache" / "sejmomat-discord") / "state.json"

QUEUE_EVERY = 300            # seconds between reads of the request queue
OPEN_MAX = 10                # bills waiting for a decision in #zatwierdzanie-ai at once
ALERTS_PER_DAY = 20          # new bills posted for a decision per day
GENERATIONS_PER_DAY = 15     # `claude -p` runs per day, whatever is clicked
DISCORD_REQUESTS_PER_DAY = 3 # /streszczenie per member per day
HOLD_WHILE_LIVE = True
LIVE_ANNOUNCE_GAP = 2 * 3600 # no second "on air" ping within this after the last
FANTASY_EVERY = 900
REMIND_BEFORE = 24 * 3600    # the league's reminder before squads lock
KOMPAS_EVERY = 1800         # seconds between checks for a finished sitting
KOMPAS_FROM_HOUR = 12       # on the day after the sitting's last day (transcripts and the build are in by then)
SITTING_AI_EVERY = 1800     # seconds between looks whether a sitting's check for summaries is due (sitting_ai.STAGES)
REPORTS_EVERY = 300         # seconds between looks at the VPS jobs' reports (tools/discord/reports.py)
INDICATOR = {True: "🔴 NA ŻYWO", False: "⚫ transmisja offline"}

log = logging.getLogger("sejmomat-discord")


# --- state kept between restarts

def load_state():
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_state(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(STATE)


def today():
    return datetime.now(WARSAW).date().isoformat()


def counter(s, name):
    day = s.setdefault("days", {}).setdefault(today(), {})
    for old in [d for d in s["days"] if d < (date.today() - timedelta(days=7)).isoformat()]:
        del s["days"][old]
    return day.get(name, 0)


def bump(s, name, by=1):
    counter(s, name)
    s["days"][today()][name] = s["days"][today()].get(name, 0) + by


# --- HTTP (blocking, run in a thread)

def http_json(url, data=None, headers=None, method=None):
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(url, data=body, method=method or ("POST" if body else "GET"), headers={
        "User-Agent": "sejmomat-discord/1.0", "Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
        return json.loads(raw) if raw else None


def queue_url(action, **params):
    return f"{SITE}/srv/ai-request.php?" + urllib.parse.urlencode({"a": action, **params})


# --- git (blocking)

def git(*args, check=True):
    env = dict(os.environ)
    if os.environ.get("SEJMOMAT_GIT_SSH"):
        env["GIT_SSH_COMMAND"] = f"ssh -i {os.environ['SEJMOMAT_GIT_SSH']} -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new"
    run = subprocess.run(["git", "-C", str(ROOT), "-c", "user.name=Sejmomat bot", "-c", "user.email=noreply@sejmomat.pl", *args],
                         capture_output=True, text=True, env=env, timeout=120)
    if check and run.returncode != 0:
        raise RuntimeError(f"git {' '.join(args[:2])}: {(run.stderr or run.stdout).strip()[-400:]}")
    return run.stdout.strip()


def commit_change(path, change, message):
    """Pull, apply change(path) to the file, commit and push; retried if main moved meanwhile."""
    for attempt in range(3):
        git("pull", "--rebase", "--quiet", "origin", "main")
        change(path)
        git("add", str(path.relative_to(ROOT)))
        if not git("status", "--porcelain", str(path.relative_to(ROOT))):
            return git("rev-parse", "--short", "HEAD")
        git("commit", "--quiet", "-m", message)
        push = git("push", "--quiet", "origin", "HEAD:main", check=False)
        if git("status", "-sb").find("ahead") < 0:
            return git("rev-parse", "--short", "HEAD")
        git("reset", "--quiet", "--hard", "origin/main")   # undo the local commit, then try again
        log.warning("push refused (%s), retrying", push)
    raise RuntimeError("push failed three times")


def publish_summary(druk, summary):
    path = ROOT / "data" / "ai" / "bills.json"

    def change(p):
        data = json.loads(p.read_text(encoding="utf-8"))
        data[druk] = summary
        p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return commit_change(path, change, f"AI summary of print {druk}, approved on Discord")


def block_print(druk):
    path = ROOT / "data" / "ai" / "blocked.json"

    def change(p):
        data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else []
        p.write_text(json.dumps(sorted(set(data) | {druk}, key=int)) + "\n", encoding="utf-8")
    return commit_change(path, change, f"No AI summary requests for print {druk}")


def kompas_draft(n):
    return STATE.parent / f"kompas-{n}.json"


def run_kompas(n):
    """tools/kompas_sitting.py for sitting n: (the set, its preview in Markdown)."""
    kompas_draft(n).parent.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "SEJMOMAT_ROOT": str(ROOT), "SEJMOMAT_AI_WORKERS": "2"}
    run = subprocess.run([sys.executable, str(ROOT / "tools" / "kompas_sitting.py"), str(n), "--out", str(kompas_draft(n))],
                         capture_output=True, text=True, env=env, timeout=3600)
    if run.returncode != 0:
        raise RuntimeError(f"kompas_sitting.py: {run.stderr.strip()[-400:]}")
    return json.loads(kompas_draft(n).read_text(encoding="utf-8")), run.stdout


def publish_kompas(n):
    doc = json.loads(kompas_draft(n).read_text(encoding="utf-8"))
    path = ROOT / "data" / "kompas_sittings" / f"{n}.json"

    def change(p):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return commit_change(path, change, f"Kompas: question set of sitting {n}, approved on Discord")


def sitting_dates(n):
    """The sitting's days from the Sejm's API. Fetched with curl: the API drops most of Python's connections
    (urllib, December 2026) and answers curl's."""
    run = subprocess.run(["curl", "-sf", "--max-time", "30", "--retry", "2", "-A", "sejmomat-discord/1.0",
                          f"https://api.sejm.gov.pl/sejm/term10/proceedings/{n}"], capture_output=True, text=True, timeout=120)
    if run.returncode != 0:
        raise OSError(f"curl exited {run.returncode}")
    return (json.loads(run.stdout) or {}).get("dates") or []


def rebuild():
    http_json(f"https://api.github.com/repos/{REPO}/actions/workflows/update.yml/dispatches",
              {"ref": "main", "inputs": {"fetch": "false"}},
              headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"})


# --- messages

def print_link(druk):
    return f"{SITE}/druk/{druk}.html"


def request_embed(druk, r):
    e = discord.Embed(title=f"Druk {druk}: {r.get('title') or 'bez tytułu'}"[:256], url=print_link(druk), color=0x3E63DD)
    e.add_field(name="Prośby ze strony", value=str(r.get("count", 0)))
    e.add_field(name="👍 na Discordzie", value=str(r.get("votes", 0)))
    if r.get("from_discord"):
        e.add_field(name="Z Discorda", value=", ".join(f"<@{u}>" for u in r["from_discord"][:5]))
    status = {"sent": "Czeka na decyzję", "held": "⏸ Czeka na koniec transmisji", "generating": "⏳ Piszę streszczenie…",
              "review": "Streszczenie do sprawdzenia niżej", "published": "✅ Opublikowane", "rejected": "Odrzucone",
              "blocked": "⛔ Zablokowane", "error": "⚠️ Błąd"}.get(r.get("state"), r.get("state"))
    e.set_footer(text=status + (f" · {r['note']}" if r.get("note") else ""))
    return e


def request_buttons(druk, r):
    v = discord.ui.View(timeout=None)
    open_ = r.get("state") in ("sent", "error", "held")
    v.add_item(discord.ui.Button(label="Generuj", style=discord.ButtonStyle.success, custom_id=f"ai:gen:{druk}", disabled=not open_ or r.get("state") == "held"))
    v.add_item(discord.ui.Button(label="Odrzuć", style=discord.ButtonStyle.secondary, custom_id=f"ai:rej:{druk}", disabled=not open_))
    v.add_item(discord.ui.Button(label="Zablokuj na zawsze", style=discord.ButtonStyle.danger, custom_id=f"ai:blk:{druk}",
                                 disabled=r.get("state") in ("published", "blocked", "generating")))
    return v


def review_embed(druk, r):
    s = r["result"]
    if s.get("insufficient"):
        return discord.Embed(title=f"Druk {druk}: za mało tekstu", url=print_link(druk), color=0xE5484D,
                             description="Tekst druku to pismo przewodnie albo załącznik. Streszczenie trzeba by napisać z innych załączników.")
    points = "\n".join(f"• {p}" for p in s["points"])
    e = discord.Embed(title=f"Streszczenie: druk {druk}"[:256], url=print_link(druk), color=0x30A46C,
                      description=f"{s['summary']}\n\n{points}\n\n*{s['who']}*"[:4000])
    if r.get("doubts") and not r.get("edited"):
        e.add_field(name="Do sprawdzenia przed publikacją", value="\n".join(f"⚠️ {d}" for d in r["doubts"])[:1024], inline=False)
    checked = "" if r.get("doubts") is None or r.get("edited") else f" · drugie czytanie, uwagi: {len(r['doubts'])}"
    e.set_footer(text=f"{s['model']} · {s['date']}{checked}" + (" · poprawione ręcznie" if r.get("edited") else ""))
    return e


def review_buttons(druk, r, done=False):
    v = discord.ui.View(timeout=None)
    insufficient = r["result"].get("insufficient")
    if not insufficient:
        v.add_item(discord.ui.Button(label="Opublikuj", style=discord.ButtonStyle.success, custom_id=f"ai:pub:{druk}", disabled=done))
        if os.environ.get("GITHUB_TOKEN"):
            v.add_item(discord.ui.Button(label="Opublikuj + przebuduj", style=discord.ButtonStyle.primary, custom_id=f"ai:pubr:{druk}", disabled=done))
        v.add_item(discord.ui.Button(label="Popraw…", style=discord.ButtonStyle.secondary, custom_id=f"ai:edit:{druk}", disabled=done))
    v.add_item(discord.ui.Button(label="Odrzuć", style=discord.ButtonStyle.secondary, custom_id=f"ai:rej:{druk}", disabled=done))
    if insufficient:
        v.add_item(discord.ui.Button(label="Zablokuj na zawsze", style=discord.ButtonStyle.danger, custom_id=f"ai:blk:{druk}", disabled=done))
    return v


def kompas_embed(n, doc, note=None):
    lines = [f"**{q['short']}**: {q['q']}" for q in doc["questions"]]
    if sum(len(x) + 1 for x in lines) > 4000:   # a full set does not fit in an embed: the labels here, the rest in the file
        lines = [f"{k}. {'poprawka: ' if q.get('text') else ''}{q['short']}" for k, q in enumerate(doc["questions"], 1)]
    e = discord.Embed(title=f"Kompas: posiedzenie {n}", description="\n".join(lines)[:4000], color=0xE6C35C)
    rows = sum(len(v) for v in (doc.get("stances") or {}).values())
    e.set_footer(text=note or f"{len(lines)} pytań, {rows} stanowisk klubów; całość w załączniku")
    return e


def kompas_buttons(n, done=False):
    v = discord.ui.View(timeout=None)
    v.add_item(discord.ui.Button(label="Opublikuj", style=discord.ButtonStyle.success, custom_id=f"kp:pub:{n}", disabled=done))
    if os.environ.get("GITHUB_TOKEN"):
        v.add_item(discord.ui.Button(label="Opublikuj + przebuduj", style=discord.ButtonStyle.primary, custom_id=f"kp:pubr:{n}", disabled=done))
    v.add_item(discord.ui.Button(label="Napisz od nowa", style=discord.ButtonStyle.secondary, custom_id=f"kp:redo:{n}", disabled=done))
    v.add_item(discord.ui.Button(label="Odrzuć", style=discord.ButtonStyle.secondary, custom_id=f"kp:rej:{n}", disabled=done))
    return v


class EditModal(discord.ui.Modal, title="Popraw streszczenie"):
    def __init__(self, bot, druk):
        super().__init__(timeout=1800)
        self.bot, self.druk = bot, druk
        s = bot.state["requests"][druk]["result"]
        self.summary = discord.ui.TextInput(label="Streszczenie", style=discord.TextStyle.paragraph, default=s["summary"][:1500], max_length=1500)
        self.points = discord.ui.TextInput(label="Punkty (jeden w wierszu)", style=discord.TextStyle.paragraph,
                                           default="\n".join(s["points"])[:3000], max_length=3000)
        self.who = discord.ui.TextInput(label="Kogo dotyczy", style=discord.TextStyle.paragraph, default=s["who"][:500], max_length=500)
        for item in (self.summary, self.points, self.who):
            self.add_item(item)

    async def on_submit(self, interaction):
        r = self.bot.state["requests"][self.druk]
        r["result"].update(summary=summarize.tidy(self.summary.value),
                           points=[summarize.tidy(p.lstrip("•-* ")) for p in self.points.value.splitlines() if p.strip()],
                           who=summarize.tidy(self.who.value))
        r["edited"] = True
        save_state(self.bot.state)
        await interaction.response.edit_message(embed=review_embed(self.druk, r), view=review_buttons(self.druk, r))


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)
        self.server = json.loads((HERE / "server.json").read_text(encoding="utf-8"))
        self.guild_id = int(self.server["guild"])
        self.state = load_state()
        self.state.setdefault("requests", {})
        self.state.setdefault("live", {"live": False})
        self.state.setdefault("kompas", {"sets": {}})
        self.state.setdefault("sitting_ai", {})   # sitting -> {"7" or "1": the day its check was made}
        self.owner_id = int(os.environ["DISCORD_OWNER_ID"]) if os.environ.get("DISCORD_OWNER_ID") else None
        self.busy = asyncio.Lock()   # one `claude -p` or git run at a time
        self.eligible, self.eligible_at = set(), 0
        self.live_seen = []          # the last readings, so one odd answer does not flip the indicator

    def channel(self, name):
        return self.get_channel(int(self.server["channels"][name]))

    async def setup_hook(self):
        guild = discord.Object(id=self.guild_id)

        @self.tree.command(name="streszczenie", description="Poproś o streszczenie AI projektu ustawy", guild=guild)
        @app_commands.describe(druk="Numer druku, np. 3278")
        async def streszczenie(interaction: discord.Interaction, druk: app_commands.Range[int, 1, 999999]):
            await self.discord_request(interaction, str(druk))

        # the owner's shortcut: no queue, straight to the summary and its review in #zatwierdzanie-ai
        # (shown only to administrators; the owner check in owner_generate decides)
        @self.tree.command(name="generuj", description="Napisz od razu streszczenie AI druku (tylko właściciel)", guild=guild)
        @app_commands.describe(druk="Numer druku, np. 3278")
        @app_commands.default_permissions(administrator=True)
        async def generuj(interaction: discord.Interaction, druk: app_commands.Range[int, 1, 999999]):
            await self.owner_generate(interaction, str(druk))

        @self.tree.command(name="kompas", description="Napisz zestaw pytań kompasu z posiedzenia (tylko właściciel)", guild=guild)
        @app_commands.describe(posiedzenie="Numer posiedzenia, np. 72")
        @app_commands.default_permissions(administrator=True)
        async def kompas(interaction: discord.Interaction, posiedzenie: app_commands.Range[int, 10, 999]):
            if interaction.user.id != self.owner_id:
                await interaction.response.send_message("Ta komenda jest dla właściciela serwera.", ephemeral=True)
                return
            await interaction.response.send_message(f"Piszę zestaw z posiedzenia {posiedzenie}; pojawi się w #zatwierdzanie-ai (kilka minut).", ephemeral=True)
            asyncio.create_task(self.kompas_make(posiedzenie))

        await self.tree.sync(guild=guild)

    async def on_ready(self):
        if self.owner_id is None:
            app = await self.application_info()
            self.owner_id = app.owner.id
        log.info("ready as %s, owner %s", self.user, self.owner_id)
        for loop in (self.live_loop, self.queue_loop, self.fantasy_loop, self.kompas_loop, self.reports_loop, self.sitting_ai_loop):
            if not loop.is_running():
                loop.start()
        await self.pin_howto()

    async def pin_howto(self):
        """Once: a pinned note in #prośby-o-streszczenia on how to ask from Discord."""
        if self.state.get("howto_pinned"):
            return
        msg = await self.channel("prośby-o-streszczenia").send(
            "ℹ️ **Jak poprosić o streszczenie AI projektu ustawy?**\n"
            "• Na sejmomat.pl: przycisk „Poproś o streszczenie AI” na stronie projektu, który go jeszcze nie ma.\n"
            "• Tutaj: wpisz `/streszczenie` i numer druku, np. `/streszczenie 3278` (do 3 próśb dziennie).\n"
            "Każda prośba pojawia się na tym kanale; 👍 pod nią to głos za. Streszczenia pisze model językowy, "
            "a każde przed publikacją sprawdza człowiek, więc to może potrwać.")
        await msg.pin(reason="instrukcja")
        self.state["howto_pinned"] = msg.id
        save_state(self.state)

    # --- interactions: role buttons and the summary buttons (custom ids survive restarts)

    async def on_interaction(self, interaction: discord.Interaction):
        if interaction.type != discord.InteractionType.component:
            return
        cid = (interaction.data or {}).get("custom_id", "")
        try:
            if cid.startswith("role:"):
                await self.toggle_role(interaction, cid.split(":", 1)[1])
            elif cid.startswith("ai:"):
                _, action, druk = cid.split(":", 2)
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message("Te przyciski są dla właściciela serwera.", ephemeral=True)
                    return
                await self.ai_action(interaction, action, druk)
            elif cid.startswith("kp:"):
                _, action, n = cid.split(":", 2)
                if interaction.user.id != self.owner_id:
                    await interaction.response.send_message("Te przyciski są dla właściciela serwera.", ephemeral=True)
                    return
                await self.kompas_action(interaction, action, int(n))
        except Exception as e:   # noqa: BLE001 - report every failure where it was clicked
            log.exception("interaction %s", cid)
            msg = f"⚠️ {type(e).__name__}: {str(e)[:300]}"
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)

    async def toggle_role(self, interaction, key):
        role_id = self.server["roles"].get(key)
        role = interaction.guild.get_role(int(role_id)) if role_id and interaction.guild else None
        if role is None:
            await interaction.response.send_message("Nie ma takiej roli.", ephemeral=True)
            return
        if role in interaction.user.roles:
            await interaction.user.remove_roles(role, reason="#role")
            await interaction.response.send_message(f"Wyłączone: {role.name}", ephemeral=True)
        else:
            await interaction.user.add_roles(role, reason="#role")
            await interaction.response.send_message(f"Włączone: {role.name}", ephemeral=True)

    async def ai_action(self, interaction, action, druk):
        r = self.state["requests"].get(druk)
        if r is None:
            await interaction.response.send_message("Nie znam tej prośby (stan bota mógł zginąć).", ephemeral=True)
            return
        if action == "gen":
            if counter(self.state, "generations") >= GENERATIONS_PER_DAY:
                await interaction.response.send_message(f"Dzienny limit {GENERATIONS_PER_DAY} streszczeń wyczerpany. Jutro.", ephemeral=True)
                return
            if HOLD_WHILE_LIVE and self.state["live"].get("live"):
                r["state"], r["note"] = "held", "ruszy po transmisji"
                save_state(self.state)
                await interaction.response.edit_message(embed=request_embed(druk, r), view=request_buttons(druk, r))
                return
            await interaction.response.defer()
            await self.generate(druk)
        elif action == "edit":
            await interaction.response.send_modal(EditModal(self, druk))
        elif action in ("pub", "pubr"):
            await interaction.response.defer()
            await self.publish(druk, rebuild_site=action == "pubr", interaction=interaction)
        elif action == "rej":
            await interaction.response.defer()
            await self.close_request(druk, "rejected")
        elif action == "blk":
            await interaction.response.defer()
            async with self.busy:
                await asyncio.to_thread(block_print, druk)
            await self.close_request(druk, "blocked")

    async def generate(self, druk):
        r = self.state["requests"][druk]
        r["state"], r["note"] = "generating", None
        bump(self.state, "generations")
        save_state(self.state)
        await self.refresh_request(druk)
        try:
            async with self.busy:
                await asyncio.to_thread(git, "pull", "--rebase", "--quiet", "origin", "main")   # the latest print texts
                result = await asyncio.to_thread(summarize.summarize, druk, os.environ.get("CLAUDE_BIN", "claude"))
                r["doubts"] = None   # a second reading against the print; without it the summary is still shown
                if not result["insufficient"]:
                    try:
                        r["doubts"] = await asyncio.to_thread(summarize.check, druk, result, os.environ.get("CLAUDE_BIN", "claude"))
                    except Exception:   # noqa: BLE001
                        log.exception("second reading of %s", druk)
        except Exception as e:   # noqa: BLE001
            log.exception("summary of %s", druk)
            r["state"], r["note"] = "error", str(e)[:120]
            save_state(self.state)
            await self.refresh_request(druk)
            return
        r["result"], r["state"], r["edited"] = result, "review", False
        await self.post_state(druk, "review")
        admin = self.channel("zatwierdzanie-ai")
        msg = await admin.send(embed=review_embed(druk, r), view=review_buttons(druk, r),
                               reference=await self.message_ref(admin, r.get("admin_msg")))
        r["review_msg"] = msg.id
        save_state(self.state)
        await self.refresh_request(druk)

    async def publish(self, druk, rebuild_site, interaction):
        r = self.state["requests"][druk]
        async with self.busy:
            sha = await asyncio.to_thread(publish_summary, druk, r["result"])
            note = f"commit {sha}"
            if rebuild_site:
                await asyncio.to_thread(rebuild)
                note += ", przebudowa strony ruszyła (~10 min)"
        r["note"] = note
        await interaction.message.edit(embed=review_embed(druk, r), view=review_buttons(druk, r, done=True))
        await self.close_request(druk, "published")
        public = self.channel("prośby-o-streszczenia")
        ref = await self.message_ref(public, r.get("public_msg"))
        when = "za kilka minut" if rebuild_site else "po najbliższej aktualizacji strony"
        await public.send(f"✅ Streszczenie druku {druk} gotowe, pojawi się na {print_link(druk)} {when}.", reference=ref)

    async def close_request(self, druk, state):
        r = self.state["requests"][druk]
        r["state"] = state
        save_state(self.state)
        await self.post_state(druk, state)
        await self.refresh_request(druk)
        if r.get("review_msg") and state != "published":
            try:
                msg = await self.channel("zatwierdzanie-ai").fetch_message(r["review_msg"])
                await msg.edit(view=review_buttons(druk, r, done=True))
            except discord.HTTPException:
                pass

    async def post_state(self, druk, state):
        site_state = {"held": "sent", "generating": "review", "error": "sent"}.get(state, state)
        try:
            await asyncio.to_thread(http_json, queue_url("state"),
                                    {"key": os.environ["SEJMOMAT_AI_KEY"], "druk": druk, "state": site_state})
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("queue state %s %s: %s", druk, state, e)

    async def message_ref(self, channel, msg_id):
        return discord.MessageReference(message_id=msg_id, channel_id=channel.id, fail_if_not_exists=False) if msg_id else None

    async def refresh_request(self, druk):
        r = self.state["requests"][druk]
        if not r.get("admin_msg"):
            return
        try:
            msg = await self.channel("zatwierdzanie-ai").fetch_message(r["admin_msg"])
            await msg.edit(embed=request_embed(druk, r), view=request_buttons(druk, r))
        except discord.HTTPException as e:
            log.warning("refresh %s: %s", druk, e)

    # --- new requests

    async def load_eligible(self):
        if time.time() - self.eligible_at > 3600:
            try:
                self.eligible = set(await asyncio.to_thread(http_json, f"{SITE}/api/v1/ai-eligible.json"))
                self.eligible_at = time.time()
            except (urllib.error.URLError, OSError, ValueError) as e:
                log.warning("ai-eligible.json: %s", e)
        return self.eligible

    async def discord_request(self, interaction, druk):
        r = self.state["requests"].get(druk)
        if r and r.get("state") in ("published", "rejected", "blocked"):
            await interaction.response.send_message(
                {"published": "To streszczenie już jest gotowe.", "rejected": "Tym razem bez streszczenia.",
                 "blocked": "Ten druk nie dostanie streszczenia."}[r["state"]], ephemeral=True)
            return
        if druk not in await self.load_eligible() and not r:
            await interaction.response.send_message(
                f"Druku {druk} nie da się zgłosić: ma już streszczenie, nie jest projektem albo brakuje jego tekstu.", ephemeral=True)
            return
        users = self.state.setdefault("discord_users", {}).setdefault(today(), {})
        self.state["discord_users"] = {today(): users}   # keep only today
        uid = str(interaction.user.id)
        if users.get(uid, 0) >= DISCORD_REQUESTS_PER_DAY:
            await interaction.response.send_message("Na dziś to już wszystkie Twoje prośby.", ephemeral=True)
            return
        users[uid] = users.get(uid, 0) + 1
        r = self.state["requests"].setdefault(druk, {"count": 0, "state": "queued", "title": summarize.print_title(druk)})
        if interaction.user.id not in r.setdefault("from_discord", []):
            r["from_discord"].append(interaction.user.id)
        save_state(self.state)
        if r.get("admin_msg"):
            await self.refresh_request(druk)
            await interaction.response.send_message("Dopisane do istniejącej prośby. Dzięki!", ephemeral=True)
        else:
            await interaction.response.send_message("Prośba zapisana. Właściciel sprawdza je ręcznie, więc to może potrwać.", ephemeral=True)
            await self.post_new()

    async def owner_generate(self, interaction, druk):
        if interaction.user.id != self.owner_id:
            await interaction.response.send_message("Ta komenda jest dla właściciela serwera.", ephemeral=True)
            return
        r = self.state["requests"].get(druk)
        if r and r.get("state") in ("generating", "review"):
            await interaction.response.send_message(f"Druk {druk} jest już w toku: zobacz <#{self.channel('zatwierdzanie-ai').id}>.", ephemeral=True)
            return
        if not (ROOT / "data" / "prints" / f"{druk}.txt").exists():
            await interaction.response.send_message(f"Nie mam tekstu druku {druk} (może jest za nowy, dane odświeżają się co 10 min).", ephemeral=True)
            return
        if counter(self.state, "generations") >= GENERATIONS_PER_DAY:
            await interaction.response.send_message(f"Dzienny limit {GENERATIONS_PER_DAY} streszczeń wyczerpany.", ephemeral=True)
            return
        has = druk in json.loads((ROOT / "data" / "ai" / "bills.json").read_text(encoding="utf-8"))
        r = self.state["requests"].setdefault(druk, {"count": 0, "title": summarize.print_title(druk)})
        r.update(state="sent", note="zlecone z Discorda" + (", nadpisze obecne streszczenie" if has else ""))
        msg = await self.channel("zatwierdzanie-ai").send(embed=request_embed(druk, r), view=request_buttons(druk, r))
        r["admin_msg"] = msg.id
        save_state(self.state)
        live = HOLD_WHILE_LIVE and self.state["live"].get("live")
        await interaction.response.send_message(
            f"Druk {druk}: " + ("transmisja trwa, streszczenie ruszy po jej końcu." if live else "piszę streszczenie, za chwilę będzie do sprawdzenia.")
            + (" Uwaga: ten druk ma już streszczenie, publikacja je zastąpi." if has else ""), ephemeral=True)
        if live:
            r["state"], r["note"] = "held", "ruszy po transmisji"
            save_state(self.state)
            await self.refresh_request(druk)
        else:
            await self.generate(druk)

    async def post_new(self):
        """Post waiting bills for a decision, within OPEN_MAX open and ALERTS_PER_DAY a day."""
        waiting = sorted((d for d, r in self.state["requests"].items() if r.get("state") == "queued"),
                         key=lambda d: -(self.state["requests"][d].get("count", 0) + len(self.state["requests"][d].get("from_discord", []))))
        open_now = sum(1 for r in self.state["requests"].values() if r.get("state") in ("sent", "held", "generating", "review", "error"))
        admin, public = self.channel("zatwierdzanie-ai"), self.channel("prośby-o-streszczenia")
        for druk in waiting:
            if open_now >= OPEN_MAX or counter(self.state, "alerts") >= ALERTS_PER_DAY:
                break
            r = self.state["requests"][druk]
            r["state"] = "sent"
            r.setdefault("title", summarize.print_title(druk))
            pub = await public.send(f"📄 **Prośba o streszczenie: druk {druk}**\n{r['title'][:300]}\n{print_link(druk)}\n"
                                    "Też chcesz tego streszczenia? Dodaj 👍.")
            await pub.add_reaction("👍")
            r["public_msg"] = pub.id
            msg = await admin.send(embed=request_embed(druk, r), view=request_buttons(druk, r))
            r["admin_msg"] = msg.id
            bump(self.state, "alerts")
            open_now += 1
            save_state(self.state)
            await self.post_state(druk, "sent")

    @tasks.loop(seconds=QUEUE_EVERY)
    async def queue_loop(self):
        try:
            queue = await asyncio.to_thread(http_json, queue_url("queue", key=os.environ["SEJMOMAT_AI_KEY"]))
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("queue: %s", e)
            queue = {}
        for druk, q in (queue or {}).items():
            r = self.state["requests"].get(druk)
            if r is None:
                if q["state"] == "new":
                    self.state["requests"][druk] = {"count": q["count"], "state": "queued", "title": summarize.print_title(druk)}
                continue
            if q["count"] != r.get("count"):
                r["count"] = q["count"]
                r["dirty"] = True
        # 👍 on the public posts of bills still open
        public = self.channel("prośby-o-streszczenia")
        for druk, r in self.state["requests"].items():
            if r.get("public_msg") and r.get("state") in ("sent", "held", "error"):
                try:
                    msg = await public.fetch_message(r["public_msg"])
                    votes = next((x.count - 1 for x in msg.reactions if str(x.emoji) == "👍"), 0)
                    if votes != r.get("votes", 0):
                        r["votes"], r["dirty"] = votes, True
                except discord.HTTPException:
                    pass
            if r.pop("dirty", False):
                await self.refresh_request(druk)
        save_state(self.state)
        await self.post_new()

    # --- the live indicator

    @tasks.loop(seconds=60)
    async def live_loop(self):
        try:
            got = await asyncio.to_thread(http_json, f"{SITE}/srv/youtube-live.php")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("youtube-live: %s", e)
            return
        if got.get("error"):
            return
        self.live_seen = (self.live_seen + [bool(got.get("live"))])[-2:]
        live = self.state["live"]
        now_live = self.live_seen[0] if len(set(self.live_seen)) == 1 and len(self.live_seen) == 2 else live.get("live")
        if now_live == live.get("live") and live.get("indicator") == INDICATOR[now_live]:
            return
        went_live = now_live and not live.get("live")
        live["live"] = now_live
        if now_live:
            live["id"], live["title"] = got.get("id"), got.get("title") or "Sejmomat na żywo"
        url = f"https://www.youtube.com/watch?v={live.get('id')}" if live.get("id") else "https://www.youtube.com/@Sejmomat/live"
        indicator = self.channel("⚫ transmisja offline")
        if indicator and indicator.name != INDICATOR[now_live]:
            await indicator.edit(name=INDICATOR[now_live], reason="youtube-live.php")
        live["indicator"] = INDICATOR[now_live]
        await self.change_presence(activity=discord.Streaming(name=live["title"][:120], url=url) if now_live else None)
        if went_live and time.time() - live.get("announced", 0) > LIVE_ANNOUNCE_GAP:
            live["announced"] = time.time()
            role = self.server["roles"]["posiedzenia"]
            post = await self.channel("na-żywo").send(
                f"🔴 <@&{role}> Sejmomat nadaje: **{live['title']}**\n{url}",
                allowed_mentions=discord.AllowedMentions(roles=True))
            day = datetime.now(WARSAW)
            await post.create_thread(name=f"Posiedzenie {day:%d.%m.%Y}", auto_archive_duration=1440)
        save_state(self.state)
        if not now_live:   # summaries approved during the stream
            for druk, r in list(self.state["requests"].items()):
                if r.get("state") == "held":
                    await self.generate(druk)

    # --- the VPS jobs' reports (backups, their weekly test) in #bot-log

    @tasks.loop(seconds=REPORTS_EVERY)
    async def reports_loop(self):
        if "bot-log" not in self.server["channels"]:
            return
        channel = self.channel("bot-log")
        for path, text in await asyncio.to_thread(reports.waiting):
            try:
                await channel.send(text or path.name, allowed_mentions=discord.AllowedMentions.none())
            except discord.HTTPException as e:
                log.warning("report %s: %s", path.name, e)
                return   # again at the next look
            await asyncio.to_thread(reports.sent, path)

    # --- Sejmowa liga

    @tasks.loop(seconds=FANTASY_EVERY)
    async def fantasy_loop(self):
        channel = self.channel("sejmowa-liga") if "sejmowa-liga" in self.server["channels"] else None
        if channel is None:
            return
        try:
            game = await asyncio.to_thread(http_json, f"{SITE}/api/v1/fantasy/game.json")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("fantasy game.json: %s", e)
            return
        f = self.state.setdefault("fantasy", {})
        first_run = "final" not in f
        f.setdefault("final", [])
        if first_run:   # do not post results of kolejki finished before the bot knew of them
            f["final"] = [k["id"] for k in game.get("played") or [] if k.get("final")]
        role = self.server["roles"].get("liga")
        ping = f"<@&{role}> " if role else ""
        mentions = discord.AllowedMentions(roles=True)
        k = game.get("kolejka") if game.get("state") != "off" else None
        if k and f.get("opened") != k["id"]:
            f["opened"] = k["id"]
            lock = datetime.fromisoformat(k["lock"])
            await channel.send(f"🗳️ {ping}**Kolejka {k['number']} otwarta** (posiedzenie {self.days(k['dates'])}). "
                               f"Składy zamykają się <t:{int(lock.timestamp())}:F> (<t:{int(lock.timestamp())}:R>).\n"
                               f"{SITE}/fantasy", allowed_mentions=mentions)
        if k and f.get("reminded") != k["id"]:
            lock = datetime.fromisoformat(k["lock"])
            left = lock.timestamp() - time.time()
            if 0 < left <= REMIND_BEFORE:
                f["reminded"] = k["id"]
                await channel.send(f"⏰ {ping}Składy na kolejkę {k['number']} zamykają się <t:{int(lock.timestamp())}:R>. "
                                   f"Ostatnia chwila na transfery i kapitana: {SITE}/fantasy", allowed_mentions=mentions)
        for done in game.get("played") or []:
            if done.get("final") and done["id"] not in f["final"]:
                f["final"].append(done["id"])
                await self.fantasy_results(channel, game, done)
        save_state(self.state)

    @staticmethod
    def days(dates):
        d = [datetime.fromisoformat(x) for x in dates]
        months = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca", "sierpnia", "września",
                  "października", "listopada", "grudnia"]
        if len(d) == 1:
            return f"{d[0].day} {months[d[0].month - 1]}"
        return f"{d[0].day}–{d[-1].day} {months[d[-1].month - 1]}" if d[0].month == d[-1].month else \
            f"{d[0].day} {months[d[0].month - 1]} – {d[-1].day} {months[d[-1].month - 1]}"

    async def fantasy_results(self, channel, game, done):
        try:
            pts = await asyncio.to_thread(http_json, f"{SITE}/api/v1/fantasy/points/{done['id']}.json")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("fantasy points %s: %s", done["id"], e)
            return
        positions, names = pts.get("positions") or game.get("positions") or [], game.get("mps") or {}
        best = []
        for i, pos in enumerate(positions):
            scored = [(m["p"][i], mp) for mp, m in (pts.get("mps") or {}).items() if len(m.get("p") or []) > i]
            if scored:
                top = max(p for p, _ in scored)
                who = [names.get(mp, [mp, ""]) for p, mp in scored if p == top][:2]
                best.append(f"**{pos}**: " + ", ".join(f"{n} ({c})" for n, c in who) + f" · {top} pkt")
        lines = [f"🏁 **Kolejka {done['number']}: wyniki ostateczne**", "", "Najlepsi posłowie na pozycjach:", *best]
        try:
            board = (await asyncio.to_thread(http_json, f"{SITE}/srv/fantasy.php?a=board")).get("rows") or []
        except (urllib.error.URLError, OSError, ValueError):
            board = []
        if board:
            # "last" is the latest kolejka scored, which may already be the next one
            lines += ["", "Ranking ogólny:"] + [f"{r['rank']}. {r['nick']}: {r['total']} pkt" for r in board[:5]]
        lines += ["", f"{SITE}/fantasy"]
        await channel.send("\n".join(lines)[:1990], allowed_mentions=discord.AllowedMentions.none())

    # --- Kompas: a question set after each sitting

    async def kompas_make(self, n):
        sets = self.state["kompas"]["sets"]
        ch = self.channel("zatwierdzanie-ai")
        sets[str(n)] = {"state": "generating"}
        save_state(self.state)
        try:
            async with self.busy:
                doc, preview = await asyncio.to_thread(run_kompas, n)
        except Exception as e:   # noqa: BLE001 - reported in the channel, the owner can retry with /kompas
            log.exception("kompas %s", n)
            sets[str(n)] = {"state": "error"}
            save_state(self.state)
            await ch.send(f"⚠️ Kompas, posiedzenie {n}: {type(e).__name__}: {str(e)[:300]}. Ponów: `/kompas {n}`.")
            return
        if not doc["questions"]:
            sets[str(n)] = {"state": "empty"}
            save_state(self.state)
            await ch.send(f"Kompas, posiedzenie {n}: żadnego spornego głosowania nad ustawą ani poprawką, zestawu nie będzie.")
            return
        file = discord.File(io.BytesIO(preview.encode("utf-8")), filename=f"kompas-{n}.md")
        msg = await ch.send(embed=kompas_embed(n, doc), view=kompas_buttons(n), file=file)
        sets[str(n)] = {"state": "review", "msg": msg.id}
        save_state(self.state)

    async def kompas_action(self, interaction, action, n):
        rec = self.state["kompas"]["sets"].get(str(n))
        if rec is None or not kompas_draft(n).exists():
            await interaction.response.send_message("Nie znam tego zestawu (stan bota mógł zginąć). Napisz go od nowa: /kompas.", ephemeral=True)
            return
        await interaction.response.defer()
        doc = json.loads(kompas_draft(n).read_text(encoding="utf-8"))
        if action in ("pub", "pubr"):
            async with self.busy:
                sha = await asyncio.to_thread(publish_kompas, n)
                note = f"opublikowany, commit {sha}"
                if action == "pubr":
                    await asyncio.to_thread(rebuild)
                    note += ", przebudowa strony ruszyła (~10 min)"
                else:
                    note += "; na stronie po najbliższej przebudowie"
            rec["state"] = "published"
        elif action == "rej":
            rec["state"], note = "rejected", "odrzucony"
        elif action == "redo":
            rec["state"], note = "redone", "napisany od nowa niżej"
        else:
            return
        save_state(self.state)
        await interaction.message.edit(embed=kompas_embed(n, doc, note), view=kompas_buttons(n, done=True))
        if action == "redo":
            await self.kompas_make(n)

    @tasks.loop(seconds=KOMPAS_EVERY)
    async def kompas_loop(self):
        k = self.state["kompas"]
        try:
            published = {s["sitting"] for s in await asyncio.to_thread(http_json, f"{SITE}/api/v1/sittings.json")}
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("kompas: %s", e)
            return
        if "seen" not in k:   # the first run: only sittings after those already on the site
            k["seen"] = max(published, default=0)
            save_state(self.state)
            return
        if HOLD_WHILE_LIVE and self.state["live"].get("live"):
            return
        now = datetime.now(WARSAW)
        for n in sorted(x for x in published if x > k["seen"]):
            try:
                dates = await asyncio.to_thread(sitting_dates, n)
            except (urllib.error.URLError, OSError, ValueError) as e:
                log.warning("kompas: dates of %s: %s", n, e)
                return
            if not dates:
                return
            ready = datetime.combine(date.fromisoformat(max(dates)) + timedelta(days=1), datetime.min.time(), WARSAW) \
                + timedelta(hours=KOMPAS_FROM_HOUR)
            if now < ready:
                return
            k["seen"] = n
            save_state(self.state)
            if str(n) not in k["sets"]:
                await self.kompas_make(n)

    # --- summaries for the next sitting's bills, a week and a day before it

    @tasks.loop(seconds=SITTING_AI_EVERY)
    async def sitting_ai_loop(self):
        if HOLD_WHILE_LIVE and self.state["live"].get("live"):
            return
        now = datetime.now(WARSAW)
        try:
            sitting = sitting_ai.next_sitting(await asyncio.to_thread(sitting_ai.api), now.date())
            if not sitting:
                return
            # planned sittings have number 0 until their agenda is out: told apart by their first day
            made = self.state["sitting_ai"].setdefault(min(sitting["dates"]), {})
            stage = sitting_ai.due(min(sitting["dates"]), now, made)
            if stage is None or made.get("wait") == today():
                return
            async with self.busy:
                await asyncio.to_thread(git, "pull", "--rebase", "--quiet", "origin", "main")
            sitting, found = await asyncio.to_thread(sitting_ai.check, now.date())
        except Exception as e:   # noqa: BLE001 - the API or git away for a while: the next look tries again
            log.warning("summaries for the sitting: %s", e)
            return
        if found is None and stage != min(sitting_ai.STAGES):
            return   # no agenda yet: looked at again until the day before
        await self.sitting_ai_check(sitting, found, stage, made)

    async def sitting_ai_check(self, sitting, found, stage, made):
        """Say what the sitting's agenda has and lacks, then write what is missing, within the day's limit."""
        ch = self.channel("zatwierdzanie-ai")
        name = f"**Posiedzenie {sitting.get('number') or ''}** ({min(sitting['dates'])}, {'jutro' if stage == 1 else 'za tydzień'})"
        if found is None:
            await ch.send(f"📋 {name}: nie ma jeszcze porządku obrad z projektami ustaw.")
            made[str(stage)] = today()
            save_state(self.state)
            return
        state_of = {d: self.state["requests"].get(d, {}).get("state") for d in found["missing"]}
        waiting = [d for d, s in state_of.items() if s in ("review", "generating", "held")]
        refused = [d for d, s in state_of.items() if s in ("rejected", "blocked")]
        todo = [d for d in found["missing"] if d not in waiting and d not in refused]
        room = max(0, GENERATIONS_PER_DAY - counter(self.state, "generations"))
        lines = [f"📋 {name}: {len(found['have'])} z {sum(map(len, found.values()))} projektów ma streszczenie."]
        for label, druki in (("Piszę teraz", todo[:room]), ("Ponad dzienny limit", todo[room:]), ("Czekają na Twoją decyzję", waiting),
                             ("Odrzucone wcześniej", refused), ("Bez tekstu druku", found["no_text"])):
            if druki:
                lines.append(f"{label}: " + ", ".join(f"[{d}](<{print_link(d)}>)" for d in druki))
        await ch.send("\n".join(lines)[:2000])
        # made only when nothing is left over, so the rest is written the next day
        if len(todo) <= room:
            made[str(stage)] = today()
        else:
            made["wait"] = today()
        save_state(self.state)
        for druk in todo[:room]:
            if HOLD_WHILE_LIVE and self.state["live"].get("live"):
                made.pop(str(stage), None)   # the stream comes first; the rest once it ends
                save_state(self.state)
                return
            r = self.state["requests"].setdefault(druk, {"count": 0, "title": summarize.print_title(druk)})
            r["note"] = f"posiedzenie {sitting.get('number')}"
            await self.generate(druk)

    @sitting_ai_loop.before_loop
    @kompas_loop.before_loop
    @live_loop.before_loop
    @queue_loop.before_loop
    @fantasy_loop.before_loop
    async def _wait(self):
        await self.wait_until_ready()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        raise SystemExit("DISCORD_TOKEN missing")
    Bot().run(token, log_handler=None)


if __name__ == "__main__":
    main()
