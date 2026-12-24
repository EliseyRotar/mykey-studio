"""mykey_studio - dump/parse/write tool per chiavi Coges MyKey (SRIX4K/ST25TB04K ISO14443-B)."""
from __future__ import annotations

from .core import BRAND, VERSION

__version__ = VERSION
__all__ = ["BRAND", "VERSION", "__version__"]
