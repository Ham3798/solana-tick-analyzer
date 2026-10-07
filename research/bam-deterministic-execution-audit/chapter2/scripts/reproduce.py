#!/usr/bin/env python3
"""Recompute, validate, and render the complete chapter 2 bundle."""
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[1]
for script in ("recompute.py", "verify_tables.py", "render_core.py", "render_case.py", "verify_figures.py"):
    subprocess.run([sys.executable, str(ROOT / "scripts" / script)], cwd=ROOT, check=True)
print("PASS: numerical references, 4 main figures and 2 appendix figures reproduced.")
