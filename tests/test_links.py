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
    rules = re.findall(r"RewriteRule (\S+) \S+ \[R=(\d+),L\]", htaccess())
    assert [code for pattern, code in rules if pattern != "^"] == ["302"] * (len(rules) - 1)


def test_www_keeps_the_address():
    """www.sejmomat.pl/kompas?x goes to the same path and query on sejmomat.pl (the browser keeps a #k=…)."""
    text = htaccess()
    assert "RewriteCond %{HTTP_HOST} ^www\\.(.+)$ [NC]\n  RewriteRule ^ https://%1%{REQUEST_URI} [R=301,L]" in text
