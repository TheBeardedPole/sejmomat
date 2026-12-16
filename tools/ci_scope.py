"""Whether a pull request's changes can change the built site: decides if tests.yml's site job builds and checks it.

    git diff --name-only HEAD^1 HEAD | python tools/ci_scope.py      prints "true" (build) or "false" (nothing to build)

Only files listed here as never read by the build are left out: notes and documents, the tests (their own job runs
them), the server's PHP (copied into the site as it is, tested by tests/test_server.py), and tools that run apart from
the build (the stream, the VPS, the Discord bot, the scripts that make data or logos, whose output is itself a change
the build sees). Anything else, including a file nobody thought of, builds, and so does an empty or unreadable list:
a check skipped by mistake costs more than ten minutes. The job still reports a result either way, so a required
check never waits for a job that did not run.
"""
import sys
from fnmatch import fnmatch

# what the build reads, whatever the file (a note in static/ is copied into the site)
READ = ["sejmomat/*", "static/*", "templates/*", "games/*", "locale/*", "data/*", "cache/*", "requirements.txt"]
# what the build never reads (server/ it copies as it is: nothing in the site job looks at it)
NOT_BUILT = [
    "*.md", "docs/*", "tests/*", ".claude/*", "analytics/*", "brand/*", "server/*",
    "tools/*",
    ".github/*",
    "LICENSE", "tsconfig.json", "types/*", "babel.cfg",
]
# ...except these, which the site job itself runs, or which change what it does
BUILT = [
    "tools/check_site.py", "tools/check_data.py", "tools/check_pages.js", "tools/ci_scope.py",
    ".github/workflows/tests.yml",
]


def needs_build(files: list[str]) -> bool:
    files = [f.strip() for f in files if f.strip()]
    if not files:
        return True
    for f in files:
        if f in BUILT or any(fnmatch(f, p) for p in READ) or not any(fnmatch(f, p) for p in NOT_BUILT):
            return True
    return False


if __name__ == "__main__":
    print("true" if needs_build(sys.stdin.read().splitlines()) else "false")
