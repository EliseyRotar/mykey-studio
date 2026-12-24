#!/usr/bin/env python3
"""Shim di avvio mykey_studio (pacchetto in src/).

Senza argomenti: selettore interattivo GUI / CLI (TUI) / CLI classica.
Con argomenti: CLI classica (es. `python mikav5.py selftest`).
"""
from __future__ import annotations

import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from mykey_studio.cli import build_parser  # noqa: F401
from mykey_studio.launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
