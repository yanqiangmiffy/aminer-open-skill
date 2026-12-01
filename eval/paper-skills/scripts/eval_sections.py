"""Section detection vs LaTeX: recall of main-body \\section titles, precision of detected headings.

Usage: python -I eval_sections.py <skill_scripts_dir> <scratch_dir> [ids...]
"""
import glob
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, sys.argv[1])
S = sys.argv[2]
sys.path.insert(1, S + "/eval_scripts")
from build_gt import balanced, find_main, flatten, latex_clean, norm  # noqa: E402
from pdfparse.inputs import parse_input  # noqa: E402

import difflib  # noqa: E402


def gt_sections(src: Path):
    main = find_main(src)
    doc = flatten(main, main.parent)
    b, e = doc.find("\\begin{document}"), doc.find("\\end{document}")
    doc = doc[b:e if e > 0 else None]
    appx = doc.find("\\appendix")
    bib = min([i for i in (doc.find("\\bibliography{"), doc.find("\\begin{thebibliography}")) if i > 0] or [len(doc)])
    end_main = min(i for i in (appx if appx > 0 else len(doc), bib))
    secs, subs = [], []
    for m in re.finditer(r"\\(section|subsection)\*?\s*(?:\[[^\]]*\])?\s*\{", doc):
        title, _ = balanced(doc, m.end() - 1)
        t = latex_clean(title)
        if not t:
            continue
        (secs if m.group(1) == "section" and m.start() < end_main else subs).append(t)
    return secs, subs


def clean_heading(t: str) -> str:
    t = re.sub(r"^\s*(?:\d{1,2}(?:\.\d{1,2})*\.?|[A-Z](?:\.\d{1,2})*\.?|[IVX]{1,5}\.)\s+", "", t)
    return norm(t)


def match(a: str, b: str) -> bool:
    a, b = clean_heading(a), norm(b)
    if not a or not b:
        return False
    if a.replace(" ", "") == b.replace(" ", ""):
        return True
    return difflib.SequenceMatcher(None, a.replace(" ", ""), b.replace(" ", "")).ratio() >= 0.85


ids = sys.argv[3:] or sorted(os.path.basename(f)[:-8] for f in glob.glob(f"{S}/gt/*.gt.json"))
tot_gt = tot_found = tot_det = tot_ok = 0
for aid in ids:
    secs, subs = gt_sections(Path(f"{S}/corpus/{aid}/src"))
    doc = parse_input(Path(f"{S}/corpus/{aid}/paper.pdf"))
    detected = [s.title for s in doc.sections]
    found = [g for g in secs if any(match(d, g) for d in detected)]
    ok = [d for d in detected if any(match(d, g) for g in secs + subs) or re.match(r"^\s*(abstract|references|acknowledg)", d, re.I)]
    tot_gt += len(secs); tot_found += len(found); tot_det += len(detected); tot_ok += len(ok)
    missed = [g for g in secs if g not in found]
    print(f"{aid}: GT sections {len(secs)} | found {len(found)} | detected headings {len(detected)} (match a GT section/subsection: {len(ok)})"
          + (f" | missed: {missed[:4]}" if missed else ""))
print(f"TOTAL: section recall {tot_found}/{tot_gt} = {tot_found / max(tot_gt, 1):.3f} | heading precision {tot_ok}/{tot_det} = {tot_ok / max(tot_det, 1):.3f}")
