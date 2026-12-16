#!/usr/bin/env python3
"""LEGACY (GENESIS 1.2): former name of check_pandore_distribution.py, kept runnable."""
import runpy
from pathlib import Path
runpy.run_path(str(Path(__file__).with_name("check_pandore_distribution.py")), run_name="__main__")
