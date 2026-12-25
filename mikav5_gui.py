#!/usr/bin/env python3
"""Shim GUI MyKey Killer (nascosto, mykey_killer.gui)."""
from __future__ import annotations

import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from mykey_killer.gui import main

if __name__ == "__main__":
    raise SystemExit(main())
