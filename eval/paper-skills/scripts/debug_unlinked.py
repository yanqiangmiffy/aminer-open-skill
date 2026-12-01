"""For references the skill left uncited although LaTeX cites them: show how the surname appears in the parsed body."""
import json
import re
import sys

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2] + "/eval_scripts")
from score_refs import title_in_raw  # noqa: E402
from pdfparse.inputs import parse_input  # noqa: E402
from pathlib import Path  # noqa: E402

S = sys.argv[2]
for aid in sys.argv[3:]:
    gt = json.load(open(f"{S}/gt/{aid}.gt.json"))
    raw = json.load(open(f"{S}/runs/rule_v2/{aid}.raw.json"))
    E = raw["references"]
    doc = parse_input(Path(f"{S}/corpus/{aid}/paper.pdf"))
    body = " ".join(p.text for p in doc.paragraphs)
    print("=====", aid, raw["citation_style"])
    for g in gt["entries"]:
        best = max(range(len(E)), key=lambda i: title_in_raw(g["title"], E[i]["raw"]))
        if E[best]["cite_count"]:
            continue
        sur = g["first_surname"]
        hits = [m.start() for m in re.finditer(re.escape(sur), body)]
        ctx = [body[max(0, h - 40):h + 60].replace("\n", " ") for h in hits[:2]]
        print(f"  [{E[best]['id']}] {sur} {g['year']} (latex cites {g['gt_cites']}) raw: {E[best]['raw'][:60]!r}")
        for c in ctx:
            print(f"        body: ...{c}...")
        if not ctx:
            print("        body: (surname not found in parsed body text)")
