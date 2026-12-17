"""The server's PHP (server/*.php, copied by the build to /srv/), run in PHP's built-in server against a temporary
site: the rules that protect readers' data and keep the leaderboards honest.

- fantasy.php (Sejmowa liga, Kompas on the account): Kompas answers are kept only with explicit consent (GDPR art.
  9: they can show political views), removing them withdraws it, deleting an account removes everything; requests
  that change data need JSON from the same site; the test login only where configured; squad rules; nicknames.
- speedrun.php (Twarze w minutę): no answer revealed before it is given, a face answered once, nothing after the
  minute, a run finished once, a result named once.
- ai-request.php (requests for an AI summary): only eligible prints, the proof of work, the hidden field, a
  challenge used once, one request per bill per address, the bot's side closed without its key.
- youtube-live.php: the stream server's report needs its key; a fresh report or cached answer is served as is;
  the ?why diagnosis asks YouTube at most once a minute.

Each test gets its own server and data folders; nothing goes out to Google, YouTube or a mail server (mail is
pointed at a closed port). Needs `php` (8.1 or newer) with openssl; skipped without it, unless
SEJMOMAT_REQUIRE_PHP is set (CI), where a missing PHP fails.
"""
import hashlib
import hmac
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.cookiejar import CookieJar
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PHP = shutil.which("php")
if not PHP:
    if os.environ.get("SEJMOMAT_REQUIRE_PHP"):
        raise RuntimeError("php is not installed, and SEJMOMAT_REQUIRE_PHP asks for these tests")
    pytest.skip("php not installed", allow_module_level=True)

CONSENT = "kompas-1"   # KOMPAS_CONSENT in server/fantasy.php, CONSENT in static/kompas.js
POSITIONS = ["Mówca", "Buntownik", "Lojalista", "Klikacz", "Zwycięzca", "Opozycjonista"]
SQUAD = {"Mówca": 2, "Buntownik": 2, "Lojalista": 2, "Klikacz": 2, "Zwycięzca": 1, "Opozycjonista": 1}
CLUBS = ["KO", "PiS", "Lewica", "PSL-TD", "Konfederacja", "Polska2050"]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class Browser:
    """One visitor: its own cookies, no redirects followed (the server's go to sejmomat.pl)."""

    def __init__(self, base):
        self.base = base
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()), NoRedirect())

    def call(self, script, a=None, method="GET", body=None, raw=None, headers=None, **params):
        q = urllib.parse.urlencode({**({"a": a} if a else {}), **params})
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        h = {"Content-Type": "application/json"} if body is not None else {}
        req = urllib.request.Request(f"{self.base}/srv/{script}?{q}", data=data, method=method, headers={**h, **(headers or {})})
        try:
            with self.opener.open(req, timeout=20) as r:
                status, text, hdrs = r.status, r.read(), r.headers
        except urllib.error.HTTPError as e:
            status, text, hdrs = e.code, e.read(), e.headers
        try:
            payload = json.loads(text) if text else None
        except ValueError:
            payload = text
        return status, payload, hdrs

    def get(self, script, a=None, **params):
        return self.call(script, a, **params)

    def post(self, script, a=None, body=None, **kw):
        return self.call(script, a, method="POST", body=body if body is not None else {}, **kw)


class Server:
    def __init__(self, root, port, db=None):
        self.root, self.base, self.db = root, f"http://127.0.0.1:{port}", db
        self.site = root / "site"
        self.fantasy = root / "fantasy-data"   # dirname(srv, 2): outside the web folder, as on the host
        self.speedrun = root / "speedrun-data"

    def browser(self):
        return Browser(self.base)

    def collection(self, folder, name):
        """server/store.php's name for what was the JSON file `name` in `folder`."""
        stem = name.removesuffix(".json")
        if folder == self.fantasy:
            return f"fantasy:{stem}"
        return f"speedrun:{stem}" if stem.startswith("minute-") else stem

    def read(self, folder, name):
        """A data file's contents, or, with a database, its collection once moved there (before that, the file)."""
        if self.db and self.db.exists():
            with sqlite3.connect(self.db) as c:
                coll = self.collection(folder, name)
                if c.execute("SELECT 1 FROM sm_moved WHERE coll = ?", (coll,)).fetchone():
                    rows = c.execute("SELECT k, v FROM sm_records WHERE coll = ? ORDER BY seq", (coll,)).fetchall()
                    return {k: json.loads(v) for k, v in rows}
        f = folder / name
        return json.loads(f.read_text()) if f.exists() else {}

    def secret(self, folder):
        return bytes.fromhex((folder / "secret.key").read_text().strip())

    def unseal(self, folder, token):
        """A speedrun token's contents, opened with the server's key (as only the server can)."""
        code = ("$k=hex2bin(trim(file_get_contents($argv[1])));$r=base64_decode(strtr($argv[2],'-_','+/'),true);"
                "echo openssl_decrypt(substr($r,28),'aes-256-gcm',$k,OPENSSL_RAW_DATA,substr($r,0,12),substr($r,12,16));")
        out = subprocess.run([PHP, "-r", code, str(folder / "secret.key"), token], capture_output=True, text=True, check=True)
        return json.loads(out.stdout)


def game(lock_in_hours=24, mps=None):
    """api/v1/fantasy/game.json: an open kolejka locking in `lock_in_hours`, 36 MPs (6 a club), every price 8.0."""
    lock = datetime.now(timezone.utc) + timedelta(hours=lock_in_hours)
    mps = mps or {str(i): [f"Poseł {i}", CLUBS[(i - 1) // 6]] for i in range(1, 37)}
    return {"state": "open", "kolejka": {"id": lock.strftime("%Y-%m-%d"), "number": 72, "lock": lock.isoformat()},
            "live": None, "played": [], "positions": POSITIONS, "squad": SQUAD, "budget": 80.5, "clubCap": 2,
            "mps": mps, "prices": {m: [8.0] * 6 for m in mps}}


@pytest.fixture(params=["files", "database"])
def make_server(tmp_path, request):
    """Each test runs twice: readers' data in JSON files (no database configured), and in a database through
    server/store.php (SQLite here, standing in for the hosting's MySQL)."""
    procs = []

    def start(config=None, game_json=None):
        root = tmp_path / f"s{len(procs)}"
        srv = root / "site" / "srv"
        srv.mkdir(parents=True)
        for f in (ROOT / "server").glob("*.php"):
            shutil.copy(f, srv / f.name)
        api = root / "site" / "api" / "v1"
        (api / "fantasy").mkdir(parents=True)
        (api / "fantasy" / "game.json").write_text(json.dumps(game_json or game()))
        (api / "games.json").write_text(json.dumps({"mps": [{"id": i, "name": n} for i, n in enumerate(
            ["Anna Nowak", "Ewa Kowalska", "Maria Wiśniewska", "Zofia Wójcik", "Jan Nowak", "Piotr Kowalski",
             "Adam Wiśniewski", "Marek Wójcik"], 1)]}))
        (api / "ai-eligible.json").write_text(json.dumps(["100", "200"]))
        (root / "fantasy-data").mkdir()
        cfg = {"google_id": "dev", "dev_login": True, "cron_key": "cron-secret", "smtp_host": "127.0.0.1", "smtp_port": 9,
               "base": "https://sejmomat.pl/"} if config is None else dict(config)
        db = root / "readers.sqlite" if request.param == "database" else None
        if db:
            cfg["db_dsn"] = f"sqlite:{db}"
        (root / "fantasy-data" / "config.php").write_text("<?php return " + php_array(cfg) + ";\n")
        port = free_port()
        p = subprocess.Popen([PHP, "-S", f"127.0.0.1:{port}", "-t", str(root / "site")], cwd=root,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        procs.append(p)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.1).close()
                break
            except OSError:
                time.sleep(0.05)
        return Server(root, port, db)

    yield start
    for p in procs:
        p.terminate()
        p.wait()


def php_array(d):
    def val(v):
        if isinstance(v, bool):
            return "true" if v else "false"
        if isinstance(v, int):
            return str(v)
        return "'" + str(v).replace("\\", "\\\\").replace("'", "\\'") + "'"
    return "[" + ", ".join(f"'{k}' => {val(v)}" for k, v in d.items()) + "]"


@pytest.fixture
def server(make_server):
    return make_server()


def signed_in(server, sub="tester"):
    b = server.browser()
    status, out, _ = b.get("fantasy.php", "devlogin", sub=sub)
    assert status == 200, out
    return b, out["uid"]


def test_every_php_file_parses():
    for f in sorted((ROOT / "server").glob("*.php")):
        r = subprocess.run([PHP, "-l", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, f"{f.name}: {r.stdout}{r.stderr}"


# ---- fantasy.php: Kompas on the account

STATE = {"len": 1, "answers": {"1-1": "Y", "2-5": "N"}, "imp": {"1-1": 1}, "i": 2, "done": False, "t": 1_700_000_000_000}


def test_kompas_is_kept_only_with_consent(server):
    anon = server.browser()
    assert anon.get("fantasy.php", "kompas")[1]["user"] is None
    assert anon.post("fantasy.php", "kompas", {"state": STATE, "consent": CONSENT})[0] == 401
    b, uid = signed_in(server)
    for consent in (None, "kompas-0", "yes"):
        status, out, _ = b.post("fantasy.php", "kompas", {"state": STATE, "consent": consent})
        assert status == 403, out
    assert uid not in server.read(server.fantasy, "kompas.json")
    status, out, _ = b.post("fantasy.php", "kompas", {"state": STATE, "consent": CONSENT})
    assert status == 200, out
    kept = server.read(server.fantasy, "kompas.json")[uid]
    assert kept["consent"]["v"] == CONSENT and abs(kept["consent"]["at"] - time.time()) < 60
    assert kept["state"]["answers"] == STATE["answers"]
    # later saves need not repeat it
    assert b.post("fantasy.php", "kompas", {"state": {**STATE, "t": STATE["t"] + 1}})[0] == 200
    assert b.get("fantasy.php", "kompas")[1]["saved"]["t"] == STATE["t"] + 1


def test_removing_kompas_withdraws_consent(server):
    b, uid = signed_in(server)
    assert b.post("fantasy.php", "kompas", {"state": STATE, "consent": CONSENT})[0] == 200
    assert b.post("fantasy.php", "kompas", {"state": None})[0] == 200
    assert uid not in server.read(server.fantasy, "kompas.json")
    assert b.post("fantasy.php", "kompas", {"state": STATE})[0] == 403   # asked again


def test_kompas_answers_are_cleaned(server):
    b, uid = signed_in(server)
    dirty = {**STATE, "answers": {"1-1": "Y", "x": "Y", "2-2": "Q", "3-3": "<b>"}, "imp": {"1-1": 1, "9-9": 1},
             "t": (time.time() + 86400) * 1000, "extra": "kept?"}
    assert b.post("fantasy.php", "kompas", {"state": dirty, "consent": CONSENT})[0] == 200
    kept = server.read(server.fantasy, "kompas.json")[uid]["state"]
    assert kept["answers"] == {"1-1": "Y"} and kept["imp"] == {"1-1": 1} and "extra" not in kept
    assert kept["t"] <= (time.time() + 301) * 1000   # no time from the future
    for bad in ({**STATE, "len": 5000}, {**STATE, "answers": {f"{i // 100}-{i}": "Y" for i in range(2500)}}, "x"):
        assert b.post("fantasy.php", "kompas", {"state": bad, "consent": CONSENT})[0] == 400


def test_deleting_the_account_removes_everything(server):
    b, uid = signed_in(server)
    other, other_uid = signed_in(server, "someone")
    assert b.post("fantasy.php", "nick", {"nick": "Gracz"})[0] == 200
    assert b.post("fantasy.php", "kompas", {"state": STATE, "consent": CONSENT})[0] == 200
    assert other.post("fantasy.php", "kompas", {"state": STATE, "consent": CONSENT})[0] == 200
    (server.fantasy / "emails.json").write_text(json.dumps({uid: {"email": "a@example.org", "confirmed": True}}))
    assert b.post("fantasy.php", "delete")[0] == 200
    for name in ("users.json", "emails.json", "kompas.json"):
        assert uid not in server.read(server.fantasy, name), name
    assert all(s["uid"] != uid for s in server.read(server.fantasy, "sessions.json").values())
    assert b.get("fantasy.php", "kompas")[1]["user"] is None
    assert other_uid in server.read(server.fantasy, "kompas.json")   # nobody else's


# ---- fantasy.php: requests and sign-in

def test_changes_need_json_from_the_same_site(server):
    b, _ = signed_in(server)
    form = b.call("fantasy.php", "nick", method="POST", raw=b"nick=Gracz",
                  headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert form[0] == 415
    elsewhere = b.post("fantasy.php", "nick", {"nick": "Gracz"}, headers={"Origin": "https://evil.example"})
    assert elsewhere[0] == 403
    assert b.post("fantasy.php", "nick", {"nick": "Gracz"}, headers={"Origin": server.base})[0] == 200


def test_the_test_login_exists_only_where_configured(make_server):
    s = make_server({"google_id": "real-client-id", "base": "https://sejmomat.pl/"})
    b = s.browser()
    assert b.get("fantasy.php", "devlogin")[0] == 404
    status, _, headers = b.get("fantasy.php", "login")
    assert status == 302 and headers["Location"].startswith("https://accounts.google.com/")
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(headers["Location"]).query)
    assert q["scope"] == ["openid"] and q["code_challenge_method"] == ["S256"]   # the ID and nothing else
    assert not s.read(s.fantasy, "users.json")
    # Google's answer without the state the login cookie holds goes nowhere
    status, _, headers = b.get("fantasy.php", code="x", state="forged")
    assert status == 302 and "login=failed" in headers["Location"]


def test_keys_for_mail_jobs(server):
    b = server.browser()
    assert b.get("fantasy.php", "remind", key="wrong")[0] == 403
    assert b.post("fantasy.php", "newsletter", {"key": "wrong", "subject": "s", "text": "t"})[0] == 403


def test_unsubscribe_needs_the_signed_link(server):
    b, uid = signed_in(server)
    (server.fantasy / "emails.json").write_text(json.dumps({uid: {"email": "a@example.org", "confirmed": True}}))
    status, _, headers = b.get("fantasy.php", "unsub", u=uid, s="0" * 32)
    assert "email=failed" in headers["Location"] and uid in server.read(server.fantasy, "emails.json")
    sig = hmac.new(server.secret(server.fantasy), f"unsub|{uid}".encode(), hashlib.sha256).hexdigest()[:32]
    status, _, headers = b.get("fantasy.php", "unsub", u=uid, s=sig)
    assert "email=removed" in headers["Location"] and uid not in server.read(server.fantasy, "emails.json")


def test_email_needs_a_valid_address_and_a_choice(server):
    b, uid = signed_in(server)
    assert b.post("fantasy.php", "email", {"email": "not an address", "newsletter": True})[0] == 400
    (server.fantasy / "emails.json").write_text(json.dumps({uid: {"email": "a@example.org", "confirmed": True}}))
    assert b.post("fantasy.php", "email", {"email": "a@example.org", "newsletter": False, "reminders": False})[0] == 200
    assert uid not in server.read(server.fantasy, "emails.json")


# ---- fantasy.php: nicknames and squads

def test_nicknames(server):
    b, _ = signed_in(server)
    other, _ = signed_in(server, "other")
    for bad in ("x", "a" * 21, "<script>", "kurwa", "h u j", "K.u.r.w.4", "HITLER88"):
        assert b.post("fantasy.php", "nick", {"nick": bad})[0] == 400, bad
    assert b.post("fantasy.php", "nick", {"nick": "Żaneta K."})[0] == 200
    assert other.post("fantasy.php", "nick", {"nick": "żANETA k."})[0] == 409   # taken, whatever the case


def squad(mps, captain=0):
    """Ten slots in the positions SQUAD asks for, from the MP ids given in order."""
    pos = [p for p, n in SQUAD.items() for _ in range(n)]
    return {"slots": [{"mp": m, "pos": p} for m, p in zip(mps, pos)], "captain": captain}


GOOD = [1, 2, 7, 8, 13, 14, 19, 20, 25, 31]   # two from each of five clubs, one from the sixth


def test_squad_rules(server):
    b, _ = signed_in(server)
    status, out, _ = b.post("fantasy.php", "squad", squad(GOOD))
    assert status == 200 and out["bank"] == 805 - 800, out
    assert b.post("fantasy.php", "squad", squad([1, 2, 3] + GOOD[3:]))[0] == 400      # three from KO
    assert b.post("fantasy.php", "squad", squad([1, 1] + GOOD[2:]))[0] == 400         # the same MP twice
    assert b.post("fantasy.php", "squad", squad(GOOD[:9]))[0] == 400                  # nine
    assert b.post("fantasy.php", "squad", squad(GOOD[:9] + [999]))[0] == 400          # no such MP
    assert b.post("fantasy.php", "squad", squad(GOOD, captain=10))[0] == 400


def test_squad_over_budget(make_server):
    g = game()
    g["prices"]["1"] = [9.0] * 6   # 80.0 + 1.0 > 80.5
    s = make_server(game_json=g)
    b, _ = signed_in(s)
    status, out, _ = b.post("fantasy.php", "squad", squad(GOOD))
    assert status == 400 and "budżecie" in out["error"]


def test_squads_closed_after_the_lock(make_server):
    s = make_server(game_json=game(lock_in_hours=-1))
    b, _ = signed_in(s)
    assert b.post("fantasy.php", "squad", squad(GOOD))[0] == 409


# ---- speedrun.php

def start_run(server):
    b = server.browser()
    status, out, _ = b.get("speedrun.php", "start")
    assert status == 200
    return b, out["token"], out["rounds"], server.unseal(server.speedrun, out["token"])["r"]


def test_a_run_reveals_no_answers(server):
    b, token, rounds, _ = start_run(server)
    assert len(rounds) == 8 and all(len(r["options"]) == 4 for r in rounds)   # all 8 test MPs, 4 names each
    assert all(set(r) == {"options"} for r in rounds)
    assert b.post("speedrun.php", "answer", {"t": token, "i": 0, "choice": 0})[1]["error"] == "not started"
    assert b.get("speedrun.php", "photo", t="forged", i=0)[0] == 400


def test_a_run_is_timed_and_finished_once(server):
    b, token, _, faces = start_run(server)
    assert b.post("speedrun.php", "go", {"t": token})[0] == 200
    assert b.post("speedrun.php", "go", {"t": token})[0] == 400                    # the clock starts once
    right, wrong = faces[0][1], (faces[1][1] + 1) % 4
    assert b.post("speedrun.php", "answer", {"t": token, "i": 0, "choice": right})[1] == {"ok": True, "answer": right}
    assert b.post("speedrun.php", "answer", {"t": token, "i": 0, "choice": right})[0] == 409   # once a face
    assert b.post("speedrun.php", "answer", {"t": token, "i": 1, "choice": wrong})[1]["ok"] is False
    assert b.post("speedrun.php", "answer", {"t": token, "i": 2, "choice": faces[2][1]})[1]["ok"] is True
    # the minute is over: move the run's start back past it and its grace
    run = next((server.speedrun / "runs").glob("*.json"))
    state = json.loads(run.read_text())
    state["go"] -= 64
    run.write_text(json.dumps(state))
    status, out, _ = b.post("speedrun.php", "answer", {"t": token, "i": 3, "choice": faces[3][1]})
    assert status == 409 and out["error"] == "late"
    status, out, _ = b.post("speedrun.php", "finish", {"t": token})
    assert (out["score"], out["correct"], out["wrong"], out["counted"]) == (1, 2, 1, True)
    assert b.post("speedrun.php", "finish", {"t": token})[0] == 409
    claim = out["claim"]
    assert b.post("speedrun.php", "name", {"claim": claim, "nick": "kurwa"})[0] == 400
    status, out, _ = b.post("speedrun.php", "name", {"claim": claim, "nick": "Szybka"})
    assert status == 200 and out["rank"] == 1 and out["today"][0]["nick"] == "Szybka"
    assert b.post("speedrun.php", "name", {"claim": claim, "nick": "Znowu"})[0] == 404   # named once
    assert [e["nick"] for e in b.get("speedrun.php", "board")[1]["all"]] == ["Szybka"]


def test_a_forged_token_is_refused(server):
    b, token, _, _ = start_run(server)
    raw = bytearray(token.encode())
    raw[-5] = ord("A") if raw[-5] != ord("A") else ord("B")
    assert b.post("speedrun.php", "go", {"t": raw.decode()})[0] == 400


# ---- ai-request.php

def solve(challenge, bits=16):
    for nonce in range(10_000_000):
        d = hashlib.sha256(f"{challenge}:{nonce}".encode()).digest()
        if int.from_bytes(d[:4], "big") >> (32 - bits) == 0:
            return str(nonce)
    raise AssertionError("no nonce")


def test_ai_requests(server):
    b = server.browser()
    assert b.get("ai-request.php", "challenge", druk="300")[0] == 404           # not eligible
    assert b.get("ai-request.php", "challenge", druk="1; rm")[0] == 400
    challenge = b.get("ai-request.php", "challenge", druk="100")[1]["challenge"]
    nonce = solve(challenge)
    # answered at once (a script), even when a new second begins in between: the case whole seconds let through
    for _ in range(5):
        time.sleep(0.82 - time.time() % 1 if time.time() % 1 < 0.82 else 1.82 - time.time() % 1)   # late in a second
        quick = b.get("ai-request.php", "challenge", druk="100")[1]["challenge"]
        asked = time.time()
        quick_nonce = solve(quick)
        time.sleep(max(0.0, 1.05 - time.time() % 1) if time.time() % 1 > 0.5 else 0.0)   # into the next second
        if time.time() - asked < 0.9:
            break
    assert int(time.time()) > int(asked) and time.time() - asked < 1
    assert b.post("ai-request.php", "request", {"druk": "100", "challenge": quick, "nonce": quick_nonce,
                                                "website": ""})[0] == 400
    time.sleep(1.1)
    assert b.post("ai-request.php", "request", {"druk": "100", "challenge": challenge, "nonce": nonce,
                                                "website": "spam.example"})[0] == 400   # the hidden field
    assert b.post("ai-request.php", "request", {"druk": "100", "challenge": challenge, "nonce": "0",
                                                "website": ""})[0] == 400       # no proof of work
    assert b.post("ai-request.php", "request", {"druk": "200", "challenge": challenge, "nonce": nonce,
                                                "website": ""})[0] == 400       # another print's challenge
    status, out, _ = b.post("ai-request.php", "request", {"druk": "100", "challenge": challenge, "nonce": nonce, "website": ""})
    assert (status, out) == (200, {"state": "new", "count": 1}), out
    assert b.post("ai-request.php", "request", {"druk": "100", "challenge": challenge, "nonce": nonce,
                                                "website": ""})[0] == 400       # a challenge is used once
    again = b.get("ai-request.php", "challenge", druk="100")[1]["challenge"]
    time.sleep(1.1)
    status, out, _ = b.post("ai-request.php", "request", {"druk": "100", "challenge": again, "nonce": solve(again), "website": ""})
    assert out["count"] == 1                                                     # one per bill per address
    assert b.get("ai-request.php", "status", druk="100")[1] == {"state": "new", "count": 1}
    queue = server.read(server.speedrun, "ai-requests.json")
    assert all(len(w) == 64 and "127.0.0.1" not in w for w in queue["100"]["who"])   # addresses only hashed


def test_ai_challenges_from_before_milliseconds_still_work(server):
    # handed out in whole seconds by the code before (for MAX_AGE after the deploy that changed it)
    b = server.browser()
    b.get("ai-request.php", "challenge", druk="100")   # makes the key
    payload = f"100.{int(time.time()) - 5}.0123456789abcdef"
    mac = hmac.new(server.secret(server.speedrun), f"ai|{payload}".encode(), hashlib.sha256).hexdigest()[:32]
    challenge = f"{payload}.{mac}"
    status, out, _ = b.post("ai-request.php", "request", {"druk": "100", "challenge": challenge, "nonce": solve(challenge), "website": ""})
    assert (status, out) == (200, {"state": "new", "count": 1}), out


def test_ai_queue_needs_the_bots_key(server):
    b = server.browser()
    assert b.get("ai-request.php", "queue", key="guess")[0] == 403
    assert b.post("ai-request.php", "state", {"key": "guess", "druk": "100", "state": "published"})[0] == 403


# ---- youtube-live.php

def test_youtube_live_reports_need_the_key(server):
    b = server.browser()
    status, _, _ = b.post("youtube-live.php", body={"live": True, "title": "x"}, headers={"X-Sejmomat-Key": "guess"})
    assert status == 403
    assert not (server.speedrun / "stream-ping.json").exists()


def test_youtube_live_diagnosis_is_reused_within_a_minute(server):
    # ?why asks YouTube afresh at most once a TTL: a recent diagnosis is served again (here YouTube is never asked)
    server.speedrun.mkdir(exist_ok=True)
    (server.speedrun / "youtube-why.json").write_text(json.dumps({"answer": {"live": False}, "youtube": {"status": 200}}))
    out = server.browser().get("youtube-live.php", why=1)[1]
    assert out["reused"] is True and out["youtube"] == {"status": 200} and out["age"] < 60


def test_youtube_live_serves_a_fresh_report_or_cache(server):
    b = server.browser()
    server.speedrun.mkdir(exist_ok=True)
    (server.speedrun / "stream-ping.json").write_text(json.dumps({"live": True, "title": "Sejm na żywo", "at": int(time.time())}))
    out = b.get("youtube-live.php")[1]
    assert out["live"] is True and out["via"] == "stream" and out["title"] == "Sejm na żywo"
    (server.speedrun / "stream-ping.json").unlink()
    (server.speedrun / "youtube-live.json").write_text(json.dumps({"live": False, "checked": 1}))
    assert b.get("youtube-live.php")[1] == {"live": False, "checked": 1}   # from the cache, YouTube not asked


# ---- store.php: readers' data in the database

def test_store_is_not_served(server):
    assert server.browser().get("store.php", "x")[0] == 404


def test_files_move_into_the_database_once(server):
    """The first use of a collection imports its JSON file, checks it and deletes it; later files are not imported."""
    if not server.db:
        pytest.skip("no database in this run")
    b, uid = signed_in(server)
    old = {"u-old": {"state": STATE, "consent": {"v": CONSENT, "at": 1}}}
    (server.fantasy / "kompas.json").write_text(json.dumps(old))
    assert b.post("fantasy.php", "kompas", {"state": STATE, "consent": CONSENT})[0] == 200
    assert not (server.fantasy / "kompas.json").exists()   # personal data: not left behind in a file
    kept = server.read(server.fantasy, "kompas.json")
    assert list(kept) == ["u-old", uid] and kept["u-old"] == old["u-old"]   # first-added order kept
    (server.fantasy / "kompas.json").write_text(json.dumps({"u-late": {"state": STATE}}))
    assert b.post("fantasy.php", "kompas", {"state": None})[0] == 200
    assert list(server.read(server.fantasy, "kompas.json")) == ["u-old"]   # the late file was not imported
