#!/usr/bin/env python3
"""Shim di avvio MyKey Killer (pacchetto in src/mykey_killer)."""
from __future__ import annotations

import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parent
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from mykey_killer.launcher import main

if __name__ == "__main__":
    raise SystemExit(main())
