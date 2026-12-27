"""CLI entrypoint for SnapText."""

from __future__ import annotations

import sys

from snaptext.app import SnapTextApplication


def main(argv: list[str] | None = None) -> int:
    app = SnapTextApplication()
    return app.run(sys.argv if argv is None else argv)


if __name__ == "__main__":
    raise SystemExit(main())
