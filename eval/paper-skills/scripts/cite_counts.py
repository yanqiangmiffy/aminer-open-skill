"""Compare per-reference citation counts (skill: citing sentences; LaTeX: \\cite commands) on correctly split entries."""
import json, sys
sys.path.insert(0, sys.argv[1] + "/eval_scripts")
from score_refs import title_in_raw
S, tag = sys.argv[1], sys.argv[2]
tot = {"n": 0, "exact": 0, "within1": 0, "over": 0, "under": 0, "sum_skill": 0, "sum_gt": 0}
import glob, os
ids = sys.argv[3:] or sorted(os.path.basename(f)[:-8] for f in glob.glob(f"{S}/gt/*.gt.json"))
for aid in ids:
    gt = json.load(open(f"{S}/gt/{aid}.gt.json")); raw = json.load(open(f"{S}/runs/rule_{tag}/{aid}.raw.json"))
    E = raw["references"]
    if not E: continue
    per = {"n": 0, "over": 0}
    for g in gt["entries"]:
        if not g["title"]: continue
        best = max(range(len(E)), key=lambda i: title_in_raw(g["title"], E[i]["raw"]))
        if title_in_raw(g["title"], E[best]["raw"]) < 0.85: continue
        sk, gc = E[best]["cite_count"], g["gt_cites"]
        tot["n"] += 1; per["n"] += 1
        tot["exact"] += sk == gc; tot["within1"] += abs(sk - gc) <= 1
        tot["over"] += sk > gc; per["over"] += sk > gc; tot["under"] += sk < gc
        tot["sum_skill"] += sk; tot["sum_gt"] += gc
    print(f"{aid}: over-counted refs {per['over']}/{per['n']}")
print({k: (round(v / tot['n'], 3) if k in ('exact', 'within1', 'over', 'under') else v) for k, v in tot.items()})
