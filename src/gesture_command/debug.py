"""The browser dashboard replaces the old mandatory OpenCV window."""

from __future__ import annotations

from gesture_command.cli import main


def run() -> int:
    return main(["dashboard"])


if __name__ == "__main__":
    raise SystemExit(run())
