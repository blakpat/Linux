#!/usr/bin/env python3
"""MiraBox Control — GTK4 + libadwaita entry point.

Thin wrapper around ui.py: keeps imports lazy so missing system packages
(GTK4/libadwaita) are reported gracefully instead of a traceback.
"""
import sys


def main():
    try:
        import ui
    except ImportError as exc:
        print(str(exc))
        return 1
    return ui.main()


if __name__ == "__main__":
    sys.exit(main())
