#!/usr/bin/env python3
"""Thin root launcher for running Paper Animator directly from a source checkout."""

from pathlib import Path
import sys

_SRC_DIR = Path(__file__).resolve().parent / "src"
if _SRC_DIR.is_dir() and str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from paper_animator.cli.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
