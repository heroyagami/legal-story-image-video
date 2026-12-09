#!/usr/bin/env python3
"""Backward-compatible wrapper forwarding to scripts/render_episode.py."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_episode  # noqa: E402


def main() -> int:
    print(
        "[DEPRECATED] scripts/render_a151_video.py now forwards to scripts/render_episode.py",
        file=sys.stderr,
    )
    return render_episode.main(sys.argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
