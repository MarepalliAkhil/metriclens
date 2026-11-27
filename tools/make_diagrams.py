"""Writes the documentation diagrams shown on the Docs pages: python tools/make_diagrams.py"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from diagrams import fig1, fig2, fig3, fig4  # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "docs")
os.makedirs(OUT, exist_ok=True)
for name, fn in [("architecture", fig1), ("data-flow", fig2), ("er-diagram", fig3), ("workflow", fig4)]:
    with open(os.path.join(OUT, f"{name}.svg"), "w", encoding="utf-8") as fh:
        fh.write(fn())
    print("wrote", name)
