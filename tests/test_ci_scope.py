"""tools/ci_scope.py: which pull requests the site job builds and checks."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from ci_scope import needs_build  # noqa: E402


@pytest.mark.parametrize("files", [
    ["CLAUDE.md"],
    ["README.md", "docs/kadencje.md", "tools/logos/README.md"],
    ["server/ai-request.php", "tests/test_server.py"],
    ["tools/vps/site.sh", "CLAUDE.md"],
    ["tools/livestream.py", "tools/live_overlay.py", "tools/discord/bot.py"],
    ["tests/sm.test.js", "tsconfig.json", "types/globals.d.ts"],
    [".github/workflows/update.yml"],
])
def test_nothing_to_build(files):
    assert not needs_build(files)


@pytest.mark.parametrize("files", [
    ["sejmomat/build.py"],
    ["templates/base.html"],
    ["static/sm.js"],
    ["static/notes.md"],                      # copied into the site, whatever it is
    ["games/sejmdle/sejmdle.js"],
    ["locale/en/LC_MESSAGES/messages.po"],
    ["data/votings/70.json"],
    ["requirements.txt"],
    ["CLAUDE.md", "templates/base.html"],     # one file that matters is enough
    ["tools/check_site.py"],                  # the site job's own checks
    ["tools/check_pages.js"],
    ["tools/ci_scope.py"],
    [".github/workflows/tests.yml"],
    ["package.json"],                         # a file nobody thought of
    ["newfolder/thing.py"],
    [],                                       # no list: build
    ["", "  "],
])
def test_build(files):
    assert needs_build(files)


def test_command_line():
    run = lambda text: subprocess.run([sys.executable, str(ROOT / "tools/ci_scope.py")], input=text,
                                      capture_output=True, text=True, check=True).stdout.strip()
    assert run("CLAUDE.md\nserver/fantasy.php\n") == "false"
    assert run("CLAUDE.md\nstatic/app.js\n") == "true"
    assert run("") == "true"
