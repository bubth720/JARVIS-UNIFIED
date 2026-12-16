"""LEGACY (GENESIS 1.2): Athena was renamed Pandore; this name stays importable and runnable."""
import runpy
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_pandore_pack import *  # noqa: F401,F403

if __name__ == "__main__":
    runpy.run_path(str(Path(__file__).with_name("check_pandore_pack.py")), run_name="__main__")
