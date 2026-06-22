#!/usr/bin/env python
"""Wrapper to run exploratory pipeline with proper sys.path setup."""

import sys
from pathlib import Path

# Set up sys.path so scripts/ imports work
_ROOT = Path(__file__).resolve().parent
_SCRIPTS = _ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

# Now safe to import
from tooling.run_fitmatch_scan_to_comfort import main

if __name__ == "__main__":
    main()
