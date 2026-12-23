import sys

from . import build, fetch, speeches

COMMANDS = {"build": build.run, "ocr": fetch.ocr_scanned, "acts": fetch.fetch_acts, "speeches": speeches.fetch}

if __name__ == "__main__":
    if sys.argv[1:2] == ["fetch"]:
        fetch.main(sys.argv[2:])
    elif sys.argv[1:2] == ["szukaj"]:
        from . import search
        search.main(sys.argv[2:])
    elif sys.argv[1:2] == ["zmiany"]:
        from . import history
        history.main(sys.argv[2:])
    elif len(sys.argv) == 2 and sys.argv[1] in COMMANDS:
        COMMANDS[sys.argv[1]]()
    else:
        sys.exit(f"usage: python -m sejmomat {{fetch [--help]|szukaj [--help]|zmiany [--help]|{'|'.join(COMMANDS)}}}")
