"""Print template / bibliography format / entry counts for every paper in corpus/."""
import re
import sys
from pathlib import Path

corpus = Path(sys.argv[1])
for d in sorted(p for p in corpus.iterdir() if p.is_dir()):
    src = d / "src"
    texs = list(src.rglob("*.tex"))
    bbls = list(src.rglob("*.bbl"))
    alltex = "\n".join(t.read_text(errors="replace") for t in texs)
    dc = re.search(r"^\s*\\documentclass(\[[^\]]*\])?\{([^}]*)\}", alltex, re.M)
    bst = re.search(r"\\bibliographystyle\{([^}]*)\}", alltex)
    nat = re.search(r"\\usepackage(\[[^\]]*\])?\{natbib\}", alltex)
    sty_pkgs = re.findall(r"\\usepackage(?:\[[^\]]*\])?\{([^}]*(?:iclr|neurips|acl|colm|ijcai|acm|icml|aaai)[^}]*)\}", alltex, re.I)
    fmt, n = "-", 0
    if bbls:
        b = max(bbls, key=lambda p: p.stat().st_size).read_text(errors="replace")
        if "\\entry{" in b:
            fmt, n = "biblatex", len(re.findall(r"\\entry\{", b))
        else:
            fmt = "acm-bibinfo" if "\\bibinfo" in b else "bibtex"
            n = len(re.findall(r"\\bibitem", b))
    inline = len(re.findall(r"\\bibitem", alltex))
    print(f"{d.name} | {fmt} items={n} inline_bibitems={inline} | class={dc.group(2) if dc else '-'}{dc.group(1) or '' if dc else ''} "
          f"| bst={bst.group(1) if bst else '-'} | natbib={nat.group(1) or '[]' if nat else 'no'} | sty={sty_pkgs[:2]}")
