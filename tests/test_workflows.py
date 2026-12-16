"""The workflows that check out only part of the repository, run as they run on GitHub.

Some jobs check out only a few paths (sparse-checkout) and run `python3 -m sejmomat.…` with the runner's own
Python, without `pip install -r requirements.txt`. The other tests run on a full checkout with every dependency,
so they cannot see a module that now reads a file outside those paths, or imports a package the job does not
install. (On 16 December 2026 the club logos made sejmomat.clubs read static/logos/index.json, which social.yml
does not check out, and the day summary posts failed three times.)

For each such job this copies only the paths it checks out into a temporary folder and runs each of its commands
there: Python without site-packages (only the packages the job installs itself, in JOB_PACKAGES), no network (a
request fails as if the host were down), nothing posted. A command that cannot run without a login is only
imported. A command this file does not know fails the test: add it to COMMANDS.
"""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"

# How to run each command found in a sparse job, by its module and first argument: "run" with these arguments
# ({out}: a folder, empty or a copy of the checkout's folder named third, as the job's `cp -r` makes it), or "import"
# when it needs a login or a file the job makes first (a video from a release).
COMMANDS = {
    ("sejmomat.social", "post"): ("run", ["post"]),            # reads summaries.json from SITE_URL (here a file)
    ("sejmomat.social", "video"): ("import", None),            # checks the X login first
    ("sejmomat.social", "image"): ("import", None),
    ("sejmomat.sejmdle", "/tmp/sejmdle"): ("run", ["{out}"], "games/sejmdle"),   # after cp -r games/sejmdle
    ("sejmomat.sitting_days", "hourly"): ("run", ["hourly"]),  # the Sejm's calendar unreachable: still answers
    ("sejmomat.sitting_days", None): ("run", []),
}

# Packages a sparse job installs itself (assets.yml: pip install jinja2), by workflow and job.
JOB_PACKAGES = {("assets", "assets"): ["jinja2", "markupsafe"]}

# Run inside the copy: no network, then the module as `python3 -m` runs it.
BOOT = """
import runpy, socket, sys
def offline(*a, **k):
    raise OSError("no network in tests/test_workflows.py")
socket.socket.connect = offline
socket.create_connection = offline
socket.getaddrinfo = offline
module, *args = sys.argv[1:]
sys.argv = [module, *args]
runpy.run_module(module, run_name="__main__", alter_sys=True)
"""


def sparse_jobs():
    """(workflow, job, cone mode, paths, commands) for every job whose checkout is sparse. The workflow files are
    read line by line (the repository has no YAML parser): jobs are the two-space keys under `jobs:`."""
    found = []
    for wf in sorted(WORKFLOWS.glob("*.yml")):
        lines = wf.read_text(encoding="utf-8").splitlines()
        try:
            start = lines.index("jobs:")
        except ValueError:
            continue
        jobs, name = {}, None
        for line in lines[start + 1:]:
            m = re.match(r"^  ([\w-]+):\s*$", line)
            if m:
                name = m.group(1)
                jobs[name] = []
            elif name:
                jobs[name].append(line)
        for job, body in jobs.items():
            paths, cone, i = None, True, 0
            while i < len(body):
                line = body[i]
                if re.match(r"^\s+sparse-checkout-cone-mode:\s*false", line):
                    cone = False
                m = re.match(r"^(\s+)sparse-checkout:\s*(\|)?\s*(\S.*)?$", line)
                if m:
                    if m.group(3) and not m.group(2):
                        paths = [m.group(3).strip()]
                    else:
                        indent, paths = None, []
                        while i + 1 < len(body):
                            nxt = body[i + 1]
                            if not nxt.strip():
                                i += 1
                                continue
                            lead = len(nxt) - len(nxt.lstrip())
                            if indent is None:
                                indent = lead
                            if lead < indent or lead <= len(m.group(1)):
                                break
                            paths.append(nxt.strip())
                            i += 1
                i += 1
            if paths is None:
                continue
            text = "\n".join(l for l in body if not l.strip().startswith("#"))
            commands = sorted({(mod, (rest.split() or [None])[0].strip("\"'") if rest.split() else None)
                               for mod, rest in re.findall(r"python3? -m (sejmomat(?:\.\w+)?)([^\n;&|)]*)", text)},
                              key=str)
            found.append((wf.stem, job, cone, paths, commands))
    return found


def checkout(dest, cone, paths):
    """What actions/checkout leaves with these sparse paths: in cone mode the files at the top and the folders
    named; otherwise each pattern as written (here: a folder or a file, from the top)."""
    if cone:
        for f in ROOT.iterdir():
            if f.is_file():
                shutil.copy2(f, dest / f.name)
    for p in paths:
        src = ROOT / p.strip("/")
        if src.is_dir():
            shutil.copytree(src, dest / p.strip("/"), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
        elif src.is_file():
            (dest / p.strip("/")).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest / p.strip("/"))


JOBS = sparse_jobs()


def test_found_the_sparse_jobs():
    # if this fails the workflow files changed shape and the reader above needs a look
    names = {(w, j) for w, j, *_ in JOBS}
    assert {("social", "post"), ("assets", "assets"), ("update", "check")} <= names, names


@pytest.mark.parametrize("workflow,job,cone,paths,commands", JOBS, ids=[f"{w}:{j}" for w, j, *_ in JOBS])
def test_sparse_job_runs(tmp_path, workflow, job, cone, paths, commands):
    repo = tmp_path / "repo"
    repo.mkdir()
    checkout(repo, cone, paths)
    deps = tmp_path / "deps"
    deps.mkdir()
    for pkg in JOB_PACKAGES.get((workflow, job), []):
        mod = __import__(pkg)
        shutil.copytree(Path(mod.__file__).parent, deps / pkg, ignore=shutil.ignore_patterns("__pycache__"))
    # social.py's post reads the published summaries: here an empty list from a file, so nothing is due
    site = tmp_path / "site"
    (site / "api" / "v1").mkdir(parents=True)
    (site / "api" / "v1" / "summaries.json").write_text("[]", encoding="utf-8")
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), "SITE_URL": site.as_uri() + "/",
           "SOCIAL_DRY_RUN": "true", "PYTHONPATH": str(deps), "PYTHONDONTWRITEBYTECODE": "1"}
    for module, first in commands:
        how = COMMANDS.get((module, first))
        assert how, f"{workflow}.yml ({job}) runs `python3 -m {module} {first or ''}`: add it to COMMANDS"
        mode, args, start = (*how, None)[:3]
        if mode == "import":
            cmd = [sys.executable, "-S", "-c", f"import {module}"]
        else:
            out = tmp_path / f"out-{len(list(tmp_path.iterdir()))}"
            if start:
                shutil.copytree(repo / start, out)
            else:
                out.mkdir()
            cmd = [sys.executable, "-S", "-c", BOOT, module, *[a.format(out=out) for a in args]]
        # -S: no site-packages, as on the runner; PYTHONPATH holds only what the job installs
        r = subprocess.run(cmd, cwd=repo, env=env, capture_output=True, text=True, timeout=120)
        assert r.returncode == 0, (f"{workflow}.yml ({job}): `python3 -m {module} {first or ''}` failed with only "
                                   f"{', '.join(paths)} checked out:\n{r.stderr[-3000:]}")
