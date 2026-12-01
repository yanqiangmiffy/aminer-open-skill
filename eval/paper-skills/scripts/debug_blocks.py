"""Print the parser's blocks around a regex (to debug section / reference boundary detection).
Usage: python -I debug_blocks.py <skill_scripts_dir> <pdf> <regex> [context]"""
import re
import sys

sys.path.insert(0, sys.argv[1])
import pymupdf  # noqa: E402
from pdfparse import parser as P  # noqa: E402

doc = pymupdf.open(sys.argv[2])
blocks, body, _rot = P._extract_blocks(doc)
pat = re.compile(sys.argv[3], re.I)
ctx = int(sys.argv[4]) if len(sys.argv) > 4 else 2
print("body size", body)
for i, b in enumerate(blocks):
    t = P._plain(b.text).strip()
    if pat.search(t):
        for j in range(max(0, i - ctx), min(len(blocks), i + ctx + 1)):
            bb = blocks[j]
            tt = P._plain(bb.text).strip()
            print(f"{'>>' if j == i else '  '} [{j}] p{bb.page} y{bb.y0:.0f} x{bb.x0:.0f} size={bb.size} bold={bb.bold_ratio:.2f} "
                  f"head={P._is_heading(bb, body)} lines={len(bb.lines)} | {tt[:110]!r}")
        print("-----")
