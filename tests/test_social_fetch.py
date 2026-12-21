"""The posting job reads the update's own files, else the site with retries (sejmomat/social.py _fetch)."""
import urllib.error

import pytest

from sejmomat import social

URL = "https://sejmomat.pl/dane/podsumowania/2026-12-18.png"


@pytest.fixture
def net(monkeypatch):
    """Answers in turn: an exception to raise or bytes to give; records the waits."""
    answers, waits = [], []

    class Reply:
        def __init__(self, body): self.body = body
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def read(self): return self.body

    def urlopen(url, timeout):
        got = answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return Reply(got)
    monkeypatch.setattr(social.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(social.time, "sleep", waits.append)
    monkeypatch.setattr(social, "SITE_URL", "https://sejmomat.pl/")
    monkeypatch.setattr(social, "_unreachable", False)
    monkeypatch.delenv("SOCIAL_SITE_DIR", raising=False)
    return answers, waits


def down():
    return urllib.error.URLError(OSError(101, "Network is unreachable"))


def test_the_updates_own_file_first(net, tmp_path, monkeypatch):
    (tmp_path / "dane" / "podsumowania").mkdir(parents=True)
    (tmp_path / "dane" / "podsumowania" / "2026-12-18.png").write_bytes(b"png")
    monkeypatch.setenv("SOCIAL_SITE_DIR", str(tmp_path))
    answers, _ = net
    assert social._fetch(URL) == b"png" and answers == []
    answers.append(b"from the site")   # a file the update did not hand over
    assert social._fetch(URL.replace("18", "17")) == b"from the site"


def test_tried_again_until_it_answers(net):
    answers, waits = net
    answers += [down(), urllib.error.HTTPError(URL, 403, "Forbidden", {}, None), b"png"]
    assert social._fetch(URL) == b"png" and waits == [30, 90]


def test_once_it_gave_up_the_rest_are_tried_once(net):
    answers, waits = net
    answers += [down()] * 4 + [down()]
    with pytest.raises(urllib.error.URLError):
        social._fetch(URL)
    assert waits == [30, 90, 180]
    with pytest.raises(urllib.error.URLError):
        social._fetch(URL)
    assert waits == [30, 90, 180] and answers == []


def test_a_missing_file_is_not_waited_for(net):
    answers, waits = net
    answers.append(urllib.error.HTTPError(URL, 404, "Not Found", {}, None))
    assert social._image({"day": "2026-12-18", "image": URL}) is None and waits == [] and not social._unreachable
