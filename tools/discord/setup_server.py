"""Lays out the Sejmomat Discord server: roles, channels, permissions, AutoMod, the rules and the
ping-role picker. Safe to run again: what already exists (by name) is updated, not duplicated.

    DISCORD_TOKEN=... python tools/discord/setup_server.py <guild id> [--dry-run]

On the VPS the token is in /etc/sejmomat-discord.env (read when DISCORD_TOKEN is not set).
Standard library only. The bot needs Administrator for this run; afterwards the narrower
permissions in BOT_PERMISSIONS are enough (tools/discord/bot.py).
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://discord.com/api/v10"
HERE = Path(__file__).resolve().parent

# permission bits
VIEW, SEND, REACT, HISTORY = 1 << 10, 1 << 11, 1 << 6, 1 << 16
CONNECT = 1 << 20
MANAGE_MESSAGES, MANAGE_THREADS, MODERATE = 1 << 13, 1 << 34, 1 << 40
KICK, BAN = 1 << 1, 1 << 2
THREADS = (1 << 35) | (1 << 38)   # create public threads, send in threads
BOT_PERMISSIONS = VIEW | SEND | HISTORY | REACT | MANAGE_MESSAGES | MANAGE_THREADS | THREADS \
    | (1 << 4) | (1 << 28) | (1 << 33) | (1 << 14)   # manage channels, roles, events; embed links

# channel types
TEXT, VOICE, CATEGORY, NEWS, FORUM = 0, 2, 4, 5, 15

ROLES = [   # name, colour, hoisted, permissions beyond @everyone
    ("Moderacja", 0xE5484D, True, MANAGE_MESSAGES | MANAGE_THREADS | MODERATE | KICK | BAN),
    ("Polityk / sztab", 0x3E63DD, True, 0),
    ("🔔 Posiedzenia", 0, False, 0),
    ("🔔 Sejmdle", 0, False, 0),
    ("🔔 Nowości", 0, False, 0),
    ("🔔 Liga", 0, False, 0),
]
PING_ROLES = {"posiedzenia": "🔔 Posiedzenia", "sejmdle": "🔔 Sejmdle", "liga": "🔔 Liga", "nowosci": "🔔 Nowości"}

# Read-only for everyone (only moderators and the bot post), private (moderators only),
# or open. The live indicator is a voice channel nobody joins: its name is the indicator.
LAYOUT = [
    # on its own at the top: Discord lists voice channels below a section's text channels
    ("📺 TRANSMISJA", None, [
        ("⚫ transmisja offline", VOICE, "indicator", None),
    ]),
    ("📢 SEJMOMAT", None, [
        ("ogłoszenia", NEWS, "readonly", "Nowe funkcje i dane na sejmomat.pl."),
        ("zasady", TEXT, "readonly", None),
        ("role", TEXT, "readonly", "Wybierz, o czym chcesz dostawać powiadomienia."),
        ("sugestie-i-pomysły", FORUM, "open", "Pomysły na sejmomat.pl i ten serwer. Jeden wątek na pomysł."),
        ("zgłoszenia-błędów", FORUM, "open",
         "Coś nie działa na sejmomat.pl? Napisz, na której stronie, co się dzieje i co powinno się stać."),
    ]),
    ("🏛️ SEJM", None, [
        ("na-żywo", TEXT, "open", "Posiedzenia na żywo: wątek na każdy dzień obrad, wyniki głosowań."),
        ("ustawy", FORUM, "open", "Jeden wątek na ustawę. W tytule numer druku."),
        ("prośby-o-streszczenia", TEXT, "readonly",
         "Prośby o streszczenia AI z sejmomat.pl. Dodaj 👍, jeśli też chcesz streszczenia."),
    ]),
    ("🗳️ POLITYKA", None, [
        ("kampanie", TEXT, "open", "Agitacja partyjna, kampanie, wydarzenia partii. Tu wolno."),
        ("dyskusje", TEXT, "open", "Polityka ogólnie, poza konkretnymi ustawami."),
    ]),
    ("🎮 GRY", None, [
        ("sejmdle", TEXT, "open", "Codzienne zagadki: sejmomat.pl/sejmdle"),
        ("twarze-w-minutę", TEXT, "open", "Wyniki i rekordy."),
        ("sejmowa-liga", TEXT, "open", "Sejmowa liga (sejmomat.pl/fantasy): nowe kolejki, przypomnienia przed zamknięciem składów, wyniki."),
    ]),
    ("💬 SPOŁECZNOŚĆ", None, [
        ("ogólny", TEXT, "open", None),
        ("Rozmowy", VOICE, "open", None),
    ]),
    ("🔒 ADMIN", "private", [
        ("zatwierdzanie-ai", TEXT, "private", "Prośby o streszczenia do zatwierdzenia."),
        ("bot-log", TEXT, "private", "Co zrobił bot, co złapała AutoModeracja."),
    ]),
]
FORUM_TAGS = {
    "ustawy": ["w Sejmie", "w Senacie", "uchwalona", "weto", "odrzucona"],
    "sugestie-i-pomysły": ["strona", "gry", "dane", "serwer", "zrobione", "nie teraz"],
    "zgłoszenia-błędów": ["telefon", "komputer", "dane", "naprawione", "nie da się odtworzyć"],
}
SLOWMODE = {"ogólny": 10, "dyskusje": 30, "kampanie": 60, "ustawy": 30}
# Discord's own defaults, renamed into the layout rather than left as duplicates
RENAME = {"general": "ogólny", "General": "Rozmowy"}


class Discord:
    def __init__(self, token, dry=False):
        self.token, self.dry = token, dry

    def call(self, method, path, body=None):
        if self.dry and method != "GET":
            print(f"  [dry] {method} {path} {json.dumps(body, ensure_ascii=False)[:160]}")
            return {"id": "0"}
        data = json.dumps(body).encode() if body is not None else None
        for _ in range(5):
            req = urllib.request.Request(API + path, data=data, method=method, headers={
                "Authorization": f"Bot {self.token}", "Content-Type": "application/json",
                "User-Agent": "DiscordBot (https://sejmomat.pl, 1.0)",
                "X-Audit-Log-Reason": "tools/discord/setup_server.py"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    time.sleep(float(json.loads(e.read()).get("retry_after", 1)) + 0.2)
                    continue
                raise SystemExit(f"{method} {path}: {e.code} {e.read().decode()[:400]}")
        raise SystemExit(f"{method} {path}: still rate limited")


def overwrites(kind, everyone, mod, bot):
    """Permission overwrites for a channel of this kind."""
    ow = lambda i, allow=0, deny=0: {"id": i, "type": 0, "allow": str(allow), "deny": str(deny)}
    if kind == "readonly":
        return [ow(everyone, VIEW | HISTORY | REACT, SEND | THREADS), ow(mod, SEND | THREADS),
                ow(bot, SEND | THREADS | VIEW)]
    if kind == "private":
        return [ow(everyone, deny=VIEW), ow(mod, VIEW | SEND | HISTORY), ow(bot, VIEW | SEND | HISTORY)]
    if kind == "indicator":
        return [ow(everyone, VIEW, CONNECT), ow(bot, VIEW | CONNECT)]
    return []


def setup(guild, d):
    g = d.call("GET", f"/guilds/{guild}")
    me = d.call("GET", "/users/@me")
    print(f"Server: {g['name']}  Bot: {me['username']}")
    everyone = guild   # the @everyone role has the guild's id

    # roles
    roles = {r["name"]: r for r in d.call("GET", f"/guilds/{guild}/roles")}
    for name, colour, hoist, perms in ROLES:
        body = {"name": name, "color": colour, "hoist": hoist, "permissions": str(perms),
                "mentionable": name.startswith("🔔")}
        if name in roles:
            d.call("PATCH", f"/guilds/{guild}/roles/{roles[name]['id']}", body)
        else:
            roles[name] = d.call("POST", f"/guilds/{guild}/roles", body)
            print(f"  + role {name}")
    # @everyone: no @everyone pings, no creating emoji/stickers or events (Discord's own
    # "Stop @everyone spam" advice)
    base = roles.get("@everyone") or {"permissions": "0"}
    risky = (1 << 17) | (1 << 43) | (1 << 44)
    if int(base["permissions"]) & risky:
        d.call("PATCH", f"/guilds/{guild}/roles/{guild}", {"permissions": str(int(base["permissions"]) & ~risky)})
    mod = roles["Moderacja"]["id"]
    bot_role = next((r["id"] for r in roles.values() if r.get("tags", {}).get("bot_id") == me["id"]), me["id"])

    # channels
    existing = d.call("GET", f"/guilds/{guild}/channels")
    for c in existing:
        if c["name"] in RENAME and not any(x["name"] == RENAME[c["name"]] for x in existing):
            d.call("PATCH", f"/channels/{c['id']}", {"name": RENAME[c["name"]]})
            c["name"] = RENAME[c["name"]]
    by_name = {(c["name"], c["type"] == CATEGORY): c for c in existing}
    made = {}
    for pos, (cat_name, cat_kind, channels) in enumerate(LAYOUT):
        cat_body = {"name": cat_name, "type": CATEGORY, "position": pos,
                    "permission_overwrites": overwrites(cat_kind, everyone, mod, bot_role) if cat_kind else []}
        cat = by_name.get((cat_name, True))
        cat = d.call("PATCH", f"/channels/{cat['id']}", cat_body) if cat else \
            d.call("POST", f"/guilds/{guild}/channels", cat_body)
        for cpos, (name, ctype, kind, topic) in enumerate(channels):
            old = by_name.get((name, False))
            if name.startswith(("⚫", "🔴")):   # the indicator, whatever state it was left in
                old = next((c for c in existing if c["name"].startswith(("⚫", "🔴")) and c["type"] == VOICE), None)
            body = {"name": old["name"] if old and ctype == VOICE and kind == "indicator" else name,
                    "parent_id": cat["id"], "position": cpos,
                    "permission_overwrites": overwrites(kind, everyone, mod, bot_role)}
            if ctype in (TEXT, NEWS, FORUM):
                body["topic"] = topic or ""
                body["rate_limit_per_user"] = SLOWMODE.get(name, 0)
            if ctype == FORUM:
                body["available_tags"] = [{"name": t} for t in FORUM_TAGS.get(name, [])]
                if old:   # keep existing tags' ids so posts keep theirs
                    have = {t["name"]: t for t in old.get("available_tags", [])}
                    body["available_tags"] = [have.get(t["name"], t) for t in body["available_tags"]]
            if old:
                if old["type"] != ctype and {old["type"], ctype} == {TEXT, NEWS}:
                    body["type"] = ctype   # text <-> announcement needs Community, set below
                made[name] = d.call("PATCH", f"/channels/{old['id']}", body)
            else:
                body["type"] = TEXT if ctype == NEWS else ctype   # announcement after Community
                made[name] = d.call("POST", f"/guilds/{guild}/channels", body)
                print(f"  + #{name}")

    # Discord's default categories, once their channels have moved into the layout
    for c in d.call("GET", f"/guilds/{guild}/channels"):
        if c["type"] == CATEGORY and c["name"] in ("Text Channels", "Voice Channels", "Kanały tekstowe", "Kanały głosowe"):
            if not any(x.get("parent_id") == c["id"] for x in d.call("GET", f"/guilds/{guild}/channels")):
                d.call("DELETE", f"/channels/{c['id']}")
                print(f"  - category {c['name']}")

    # Community: needed for announcement channels and membership screening. Mod notices from
    # Discord go to the private #bot-log.
    features = set(g.get("features", [])) | {"COMMUNITY"}
    d.call("PATCH", f"/guilds/{guild}", {
        "features": sorted(features), "verification_level": 3,   # 3: on Discord 5 min, here 10 min
        "explicit_content_filter": 2, "default_message_notifications": 1,
        "rules_channel_id": made["zasady"]["id"], "public_updates_channel_id": made["bot-log"]["id"],
        "system_channel_id": made["ogólny"]["id"], "preferred_locale": "pl",
        "description": "Społeczność sejmomat.pl: posiedzenia na żywo, ustawy, głosowania, gry."})
    if made["ogłoszenia"].get("type") == TEXT:
        made["ogłoszenia"] = d.call("PATCH", f"/channels/{made['ogłoszenia']['id']}", {"type": NEWS})

    automod(guild, d, made["bot-log"]["id"], mod)
    post_once(d, made["zasady"]["id"], me["id"], rules_message())
    post_once(d, made["role"]["id"], me["id"], roles_message())
    state = {"guild": guild, "channels": {k: v["id"] for k, v in made.items()},
             "roles": {k: roles[v]["id"] for k, v in PING_ROLES.items()} | {"moderacja": mod}}
    if not d.dry:
        (HERE / "server.json").write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n")
    print("Done. Channel and role ids in tools/discord/server.json (read by the bot).")


def automod(guild, d, log, mod):
    """Discord's own filters: spam, mass mentions, invite links and slurs. Each logs to #bot-log;
    moderators are exempt."""
    block = lambda msg: [{"type": 1, "metadata": {"custom_message": msg}}, {"type": 2, "metadata": {"channel_id": log}}]
    rules = [
        {"name": "Spam", "trigger_type": 3, "actions": block("Wiadomość wygląda na spam.")},
        {"name": "Masowe oznaczenia", "trigger_type": 5,
         "trigger_metadata": {"mention_total_limit": 5, "mention_raid_protection_enabled": True},
         "actions": block("Za dużo oznaczeń w jednej wiadomości.")
                    + [{"type": 3, "metadata": {"duration_seconds": 600}}]},
        {"name": "Zaproszenia i linki skracane", "trigger_type": 1,
         "trigger_metadata": {"regex_patterns": [r"discord(app)?\.(gg|com/invite)/", r"\b(bit\.ly|tinyurl\.com|t\.ly)/"]},
         "actions": block("Zaproszenia na inne serwery i skrócone linki są wyłączone.")},
        {"name": "Wulgaryzmy wobec grup", "trigger_type": 4,
         "trigger_metadata": {"presets": [3]},   # 3: slurs (1, profanity, left off: politics swears)
         "actions": block("Ta wiadomość łamie zasady serwera.")},
    ]
    have = {r["name"]: r for r in d.call("GET", f"/guilds/{guild}/auto-moderation/rules")}
    for r in rules:
        r |= {"event_type": 1, "enabled": True, "exempt_roles": [mod]}
        if r["name"] in have:
            d.call("PATCH", f"/guilds/{guild}/auto-moderation/rules/{have[r['name']]['id']}",
                   {k: v for k, v in r.items() if k != "trigger_type"})
        else:
            d.call("POST", f"/guilds/{guild}/auto-moderation/rules", r)
            print(f"  + AutoMod: {r['name']}")


def post_once(d, channel, bot_id, message):
    """Post the message, or edit the bot's earlier one in that channel."""
    mine = [m for m in d.call("GET", f"/channels/{channel}/messages?limit=20") or []
            if m["author"]["id"] == bot_id]
    if mine:
        d.call("PATCH", f"/channels/{channel}/messages/{mine[-1]['id']}", message)
    else:
        d.call("POST", f"/channels/{channel}/messages", message)


def rules_message():
    text = (HERE / "zasady.md").read_text(encoding="utf-8").strip()
    return {"embeds": [{"title": "Zasady serwera", "description": text, "color": 0x3E63DD}]}


def roles_message():
    buttons = [{"type": 2, "style": 2, "label": label, "custom_id": f"role:{key}"}
               for key, label in PING_ROLES.items()]
    return {"embeds": [{"title": "Powiadomienia", "color": 0x3E63DD, "description":
                        "Włącz albo wyłącz oznaczenia:\n"
                        "**Posiedzenia**: start transmisji i ważne głosowania\n"
                        "**Sejmdle**: nowa zagadka dnia\n"
                        "**Liga**: nowa kolejka Sejmowej ligi i przypomnienie przed zamknięciem składów\n"
                        "**Nowości**: nowe funkcje sejmomat.pl"}],
            "components": [{"type": 1, "components": buttons}]}


def token():
    if os.environ.get("DISCORD_TOKEN"):
        return os.environ["DISCORD_TOKEN"]
    for line in Path("/etc/sejmomat-discord.env").read_text().splitlines():
        if line.startswith("DISCORD_TOKEN="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("no DISCORD_TOKEN")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        raise SystemExit(__doc__)
    setup(args[0], Discord(token(), dry="--dry-run" in sys.argv))
