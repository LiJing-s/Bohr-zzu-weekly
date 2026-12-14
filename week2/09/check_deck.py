#!/usr/bin/env python3
"""Public entry point for full-deck structure, evidence, and render checks."""
from __future__ import annotations

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scripts.check_deck import main

if __name__ == "__main__":
    raise SystemExit(main())
