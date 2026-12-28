"""Builds report/report.pdf.

    pip install typst matplotlib scipy
    python3 report/build.py

Results that exist in results/ are filled in. What is still missing is printed in yellow.
"""
import subprocess
import sys
from pathlib import Path

import typst

ROOT = Path(__file__).resolve().parents[1]
RESULTS = {"test": "results/test_results.json", "sweep": "results/logs/threshold_sweep.json",
           "timing": "results/board_timing.json"}

subprocess.run([sys.executable, ROOT / "report" / "figures.py"], check=True)
found = {k: "/" + p for k, p in RESULTS.items() if (ROOT / p).exists()}
out = ROOT / "report" / "report.pdf"
typst.compile(ROOT / "report" / "report.typ", output=out, root=ROOT, sys_inputs=found)
print(f"{out}\nFilled in: {', '.join(found)}. Not there yet: {', '.join(RESULTS.keys() - found.keys()) or 'nothing'}")
