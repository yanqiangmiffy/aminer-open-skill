import json, glob, os, sys
S = sys.argv[1]
def load(tag):
    out = {}
    for f in sorted(glob.glob(f"{S}/runs/rule_{tag}/*.score.json")):
        out[os.path.basename(f).split(".score")[0]] = json.load(open(f))
    return out
base, new = load("base"), load(sys.argv[2] if len(sys.argv) > 2 else "v2")
tot = {k: [0, 0] for k in ("gt", "correct_b", "correct_n", "ext_b", "ext_n", "spur_b", "spur_n", "unc_b", "unc_n", "dang_b", "dang_n", "cite_b", "cite_n", "citeN")}
print(f"{'paper':11s} {'gt':>4s} | {'ext b/n':>9s} | {'segR b/n':>11s} | {'segP b/n':>11s} | {'citeLink b/n':>13s} | {'falseUncited b/n':>16s} | {'dangl b/n':>9s} | style b -> n")
for aid in base:
    b, n = base[aid], new[aid]
    print(f"{aid:11s} {b['gt']:4d} | {b['extracted']:4d}/{n['extracted']:<4d} | {b['seg_recall']:.2f} / {n['seg_recall']:.2f} | {b['seg_precision']:.2f} / {n['seg_precision']:.2f} | "
          f"{b['cite_link_recall']:.2f} / {n['cite_link_recall']:.2f} | {b['reported_uncited']:6d} / {n['reported_uncited']:<6d} | {b['reported_dangling']:3d} / {n['reported_dangling']:<3d} | {b['citation_style']} -> {n['citation_style']}")
    for t, r in (("b", b), ("n", n)):
        tot["correct_" + t][0] += round(r["seg_recall"] * r["titled_gt"])
        tot["ext_" + t][0] += r["extracted"]
        tot["spur_" + t][0] += r["spurious"]
        tot["unc_" + t][0] += r["reported_uncited"]
        tot["dang_" + t][0] += r["reported_dangling"]
        tot["cite_" + t][0] += round(r["cite_link_recall"] * round(r["seg_recall"] * r["titled_gt"]))
    tot["gt"][0] += b["titled_gt"]
G = tot["gt"][0]
for t, name in (("b", "BASE"), ("n", "NEW ")):
    c = tot["correct_" + t][0]
    print(f"{name}: entries correctly split {c}/{G} = {c/G:.3f} | extracted {tot['ext_'+t][0]} | spurious {tot['spur_'+t][0]} | "
          f"cite-linked {tot['cite_'+t][0]}/{c} = {tot['cite_'+t][0]/max(c,1):.3f} | false 'uncited' {tot['unc_'+t][0]} | false dangling {tot['dang_'+t][0]}")
