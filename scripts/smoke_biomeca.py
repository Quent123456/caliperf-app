#!/usr/bin/env python3
"""Wrapper de compatibilité exécutant tests/smoke_biomeca.py."""
import os
import sys

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

from tests.smoke_biomeca import run_smoke_biomeca

if __name__ == "__main__":
    run_smoke_biomeca()
