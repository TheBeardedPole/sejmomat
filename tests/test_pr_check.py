"""The real-data checks of pull requests on the VPS (tools/vps/pr-check.sh): which are built, that the stream comes
first, that a head is checked once, and that the token reaches nothing the pull request's code runs."""
import json
import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SLUG = "TheBeardedPole/sejmomat"


def pr(n, sha, association="OWNER", repo=SLUG):
    return {"number": n, "head": {"sha": sha, "repo": {"full_name": repo} if repo else None},
            "author_association": association}


@pytest.fixture
def vps(tmp_path):
    """Runs pr-check.sh with a made-up curl (GitHub: the open pull requests in `prs.json`; statuses posted are written
    to `statuses`), git (a fetch fails, so nothing is built) and pgrep (on air while `air` is there)."""
    (tmp_path / "bin").mkdir()

    def program(name, text):
        (tmp_path / "bin" / name).write_text("#!/bin/bash\n" + text)
        (tmp_path / "bin" / name).chmod(0o755)
    program("pgrep", f"[ -e {tmp_path}/air ]")
    program("curl", f'''env | grep -c STATUS_TOKEN >> {tmp_path}/token-seen || true
case "$*" in
  *"-X POST"*) for a in "$@"; do case "$a" in "{{"*) echo "${{*: -1}} $a" >> {tmp_path}/statuses;; esac; done;;
  *pulls*) cat {tmp_path}/prs.json;;
esac''')
    program("git", f'echo "$*" >> {tmp_path}/git\ncase "$1" in clone) mkdir -p "${{@: -1}}/.git";; fetch) exit 1;; esac')

    def run(prs, only=None):
        (tmp_path / "prs.json").write_text(json.dumps(prs))
        env = {**os.environ, "PATH": f"{tmp_path}/bin:{os.environ['PATH']}", "PR_CHECK_STATE": str(tmp_path / "state"),
               "SEJMOMAT_STATUS_TOKEN": "secret", "PR_CHECK_POLL": "0.1"}
        env.pop("PR_CHECK_DRY", None)
        args = ["bash", ROOT / "tools/vps/pr-check.sh"] + ([str(only)] if only else [])
        return subprocess.run(args, env=env, text=True, capture_output=True, timeout=20).stdout
    run.path = tmp_path
    run.statuses = lambda: [(line.split(" ", 1)[0], json.loads(line.split(" ", 1)[1]))
                            for line in (tmp_path / "statuses").read_text().splitlines()] \
        if (tmp_path / "statuses").exists() else []
    return run


def test_only_collaborators_branches_are_built(vps):
    out = vps([pr(1, "a" * 40, "CONTRIBUTOR"), pr(2, "b" * 40, repo="someone/fork"), pr(3, "c" * 40, repo=None),
               pr(4, "d" * 40)])
    posted = vps.statuses()
    assert [s["description"] for _, s in posted[:3]] == ["Not built: only branches of this repository by its "
                                                          "collaborators are"] * 3
    assert all(s["context"] == "site (real data)" and s["state"] == "pending" for _, s in posted)
    assert posted[3][1]["description"] == "Building with the real data"   # #4: the owner's own branch
    assert "#4" in out and "git fetch failed" in out
    done = {p.name for p in (vps.path / "state/done").iterdir()}
    assert done == {"a" * 40, "b" * 40, "c" * 40}                      # #4 is tried again next time


def test_a_head_is_checked_once(vps):
    vps([pr(1, "a" * 40, "NONE")])
    vps([pr(1, "a" * 40, "NONE")])
    assert len(vps.statuses()) == 1
    vps([pr(1, "e" * 40, "NONE")])                                       # a new commit
    assert len(vps.statuses()) == 2


def test_the_stream_comes_first(vps):
    (vps.path / "air").touch()
    assert vps([pr(4, "d" * 40)]) == "" and vps.statuses() == []
    assert "on air" in vps([pr(4, "d" * 40)], only=4)
    assert not (vps.path / "git").exists()


def test_the_token_is_not_passed_on(vps):
    vps([pr(1, "a" * 40, "NONE")])
    assert set((vps.path / "token-seen").read_text().split()) == {"0"}


def test_without_a_token_it_stops(vps, monkeypatch):
    env = {k: v for k, v in os.environ.items() if k not in ("SEJMOMAT_STATUS_TOKEN", "PR_CHECK_DRY")}
    p = subprocess.run(["bash", ROOT / "tools/vps/pr-check.sh"], env=env, text=True, capture_output=True)
    assert p.returncode != 0 and "SEJMOMAT_STATUS_TOKEN" in p.stderr
