"""Hace importables los modulos del firmware (MicroPython) desde CPython."""
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
for p in (RAIZ, RAIZ / "firmware"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
