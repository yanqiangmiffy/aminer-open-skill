import re
import sys
from pathlib import Path

corpus = Path(sys.argv[1])
ids = sys.argv[2:]
for aid in ids:
    bbls = list((corpus / aid / "src").rglob("*.bbl"))
    b = max(bbls, key=lambda p: p.stat().st_size).read_text(errors="replace")
    items = re.split(r"(?=\\bibitem)", b)
    print(f"===== {aid} ({len(items) - 1} items)")
    for it in items[1:3] + items[-1:]:
        print(it.strip()[:520])
        print("--")
