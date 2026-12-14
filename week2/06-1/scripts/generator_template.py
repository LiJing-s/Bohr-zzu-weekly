#!/usr/bin/env python3
"""Named entry point required by the submission specification.

Delegates to generate_deck.py; keep generation logic in that audited module.
"""
from __future__ import annotations

import sys

from generate_deck import main


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(2)
