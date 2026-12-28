"""The short addresses printed on the cards and said on the stream (sejmomat.pl/kompas, /3242): the site's .htaccess
(build.htaccess) must keep sending them where they have always gone. The share links' own form is in
tests/links.test.js."""
import re

from sejmomat.build import htaccess


def redirect(path):
    """Where the .htaccess sends a path on sejmomat.pl, as Apache reads its rules there (the path without its
    leading /, the first rule that matches)."""
    for pattern, target in re.findall(r"^\s*RewriteRule (\S+) (\S+) \[R=30[12],L\]$", htaccess(), re.M):
        if pattern == "^":   # the www host's rule: needs its RewriteCond
            continue
        m = re.match(pattern, path)
        if m:
            return re.sub(r"\$(\d)", lambda g: m[int(g[1])] or "", target)
    return None


def test_short_addresses():
    assert redirect("kompas") == "/kompas.html"
    assert redirect("kompas/") == "/kompas.html"
    assert redirect("przewiduj") == "/przewiduj.html"
    assert redirect("co-gdyby") == "/gdyby-wszyscy-byli.html"
    assert redirect("fantasy") == "/liga.html"
    assert redirect("wrapped") == redirect("wrapped/") == "/wrapped/2026.html"
    assert redirect("discord").startswith("https://discord.gg/")


def test_print_numbers():
    assert redirect("3242") == "/druk/3242.html"
    assert redirect("3242-A") == "/druk/3242-A.html"
    assert redirect("1") == "/druk/1.html"
    # pages and longer numbers are left alone
    assert redirect("kompas.html") is None
    assert redirect("123456") is None
    assert redirect("posel/1.html") is None


def test_redirects_are_temporary():
    """A 302 is not kept by browsers, so an address can be pointed elsewhere later; only www -> sejmomat.pl is 301."""
    rules = [r for r in re.findall(r"RewriteRule (\S+) \S+ \[R=(\d+),L\]", htaccess()) if r[1] != "503"]   # 503: the notice
    assert [code for pattern, code in rules if pattern != "^"] == ["302"] * (len(rules) - 1)


def test_www_keeps_the_address():
    """www.sejmomat.pl/kompas?x goes to the same path and query on sejmomat.pl (the browser keeps a #k=…)."""
    text = htaccess()
    assert "RewriteCond %{HTTP_HOST} ^www\\.(.+)$ [NC]\n  RewriteRule ^ https://%1%{REQUEST_URI} [R=301,L]" in text


def test_maintenance_notice():
    """While .konserwacja is on the host every page answers 503 with the notice, before any other rule; what other
    programs read stays open. update.yml puts the file there and takes it away."""
    from sejmomat.build import MAINTENANCE
    from sejmomat.config import ROOT, STATIC
    text = htaccess()
    rule = text.index("RewriteRule ^ - [R=503,L]")
    assert text.index(f"RewriteCond %{{DOCUMENT_ROOT}}/{MAINTENANCE} -f") < rule < text.index("[R=30")
    closed = re.compile(re.search(r"REQUEST_URI\} !(\S+)", text)[1])
    assert all(closed.search(u) for u in ("/api/v1/mps.json", "/srv/fantasy.php", "/dane/sala.json", "/static/konserwacja.html"))
    assert not any(closed.search(u) for u in ("/", "/index.html", "/posel/1.html", "/en/api.html", "/sejmdle/"))
    assert "ErrorDocument 503 /static/konserwacja.html" in text
    notice = (STATIC / "konserwacja.html").read_text(encoding="utf-8")
    assert not re.search(r'(?:src|href)="', notice)   # it stands alone
    workflow = (ROOT / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
    assert f"touch '${{SSH_DIR}}{MAINTENANCE}'" in workflow and f"rm -f '${{SSH_DIR}}{MAINTENANCE}'" in workflow
    assert "if: always() && inputs.maintenance" in workflow
