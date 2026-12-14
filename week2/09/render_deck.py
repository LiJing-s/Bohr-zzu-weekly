#!/usr/bin/env python3
"""Public entry point for PPTX/PDF/PNG rendering."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.render_deck import main

if __name__ == "__main__":
    raise SystemExit(main())
