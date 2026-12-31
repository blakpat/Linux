"""Module entrypoint for `python -m meetnote`."""

from __future__ import annotations

import sys


def main() -> int:
    from meetnote.app import MeetNoteApplication

    app = MeetNoteApplication()
    return int(app.run(sys.argv))


if __name__ == "__main__":
    raise SystemExit(main())

