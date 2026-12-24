#!/usr/bin/env python3
"""Shim CLI: mykey_studio (pacchetto in src/)."""
from __future__ import annotations

import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from mykey_studio.cli import build_parser, main  # noqa: F401

if __name__ == "__main__":
    raise SystemExit(main())
