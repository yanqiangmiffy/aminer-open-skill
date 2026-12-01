"""Ground truth from arXiv LaTeX sources.

For each paper: parse the .bbl (what is printed in the bibliography) into entries with title / first-author surname /
year / visible arXiv id / visible DOI / visible URL, and count \\cite commands per key in the flattened document body.

Usage: python -I build_gt.py <corpus_dir> <out_dir> <id> [<id> ...]
Writes <out_dir>/<id>.gt.json
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from pathlib import Path

ACCENTS = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303", "=": "\u0304", ".": "\u0307",
           "u": "\u0306", "v": "\u030c", "H": "\u030b", "c": "\u0327", "k": "\u0328", "r": "\u030a"}


def balanced(s: str, i: int, open_ch: str = "{", close_ch: str = "}") -> tuple[str, int]:
    """s[i] == open_ch; return (content, index after the matching close)."""
    depth = 0
    for j in range(i, len(s)):
        c = s[j]
        if c == "\\":
            continue
        if c == open_ch and (j == 0 or s[j - 1] != "\\"):
            depth += 1
        elif c == close_ch and (j == 0 or s[j - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
    return s[i + 1:], len(s)


def strip_comments(s: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", s)


def replace_cmd_with_arg(s: str, cmd: str, n_args: int = 1, keep: int = 0, prefix: str = "") -> str:
    """\\cmd[opt]{a}{b} -> prefix + arg[keep] (balanced)."""
    out, i = [], 0
    pat = re.compile(r"\\" + cmd + r"\b\s*(\[[^\]]*\])?\s*")
    while True:
        m = pat.search(s, i)
        if not m:
            out.append(s[i:])
            break
        out.append(s[i:m.start()])
        j = m.end()
        args = []
        for _ in range(n_args):
            while j < len(s) and s[j] in " \n\t":
                j += 1
            if j < len(s) and s[j] == "{":
                a, j = balanced(s, j)
                args.append(a)
            else:
                break
        out.append(prefix + (args[keep] if len(args) > keep else ""))
        i = j
    return "".join(out)


def latex_clean(s: str) -> str:
    s = strip_comments(s)
    s = s.replace("\\urldef\\tempurl", "").replace("\\tempurl", "")
    s = replace_cmd_with_arg(s, "href", 2, keep=1)
    s = replace_cmd_with_arg(s, "showeprint", 1, prefix="arXiv:")
    s = replace_cmd_with_arg(s, "showDOI", 1, prefix="doi:")
    s = replace_cmd_with_arg(s, "doi", 1, prefix="doi:")
    s = replace_cmd_with_arg(s, "bibinfo", 2, keep=1)
    s = replace_cmd_with_arg(s, "bibfield", 2, keep=1)
    for cmd in ("url", "showURL", "emph", "textit", "textbf", "textsc", "texttt", "mbox", "showarticletitle", "natexlab",
                "textsuperscript", "url", "path", "em", "bf", "it", "sc", "tt", "Bbb", "mathrm", "mathcal", "text"):
        s = replace_cmd_with_arg(s, cmd, 1)
    s = re.sub(r"\\(?:em|it|bf|sc|tt|rm|sf|sl|small|footnotesize|protect|bgroup|egroup|newblock|BIBentryALTinterwordspacing|"
               r"BIBentrySTDinterwordspacing|relax|hskip\s*[\d.]+\w*|penalty\d+|allowbreak|nobreak|unskip|ignorespaces|"
               r"xspace|null|natexlab)\b", " ", s)
    # accents
    s = re.sub(r"\\([\'`^\"~=.])\s*\{?\\?([A-Za-z])\}?",
               lambda m: unicodedata.normalize("NFC", m.group(2) + ACCENTS[m.group(1)]), s)
    s = re.sub(r"\\([uvHckr])\s*\{\\?([A-Za-z])\}",
               lambda m: unicodedata.normalize("NFC", m.group(2) + ACCENTS[m.group(1)]), s)
    s = s.replace("\\i", "i").replace("\\o", "ø").replace("\\O", "Ø").replace("\\ss", "ß").replace("\\aa", "å")
    s = s.replace("\\l ", "ł").replace("\\ae", "æ").replace("\\oe", "œ")
    s = s.replace("\\&", "&").replace("\\%", "%").replace("\\_", "_").replace("\\#", "#").replace("\\$", "$")
    s = s.replace("``", '"').replace("''", '"').replace("---", "—").replace("--", "–")
    s = s.replace("~", " ").replace("\\ ", " ").replace("\\,", " ").replace("\\-", "")
    s = re.sub(r"\\[A-Za-z]+\*?", " ", s)  # any remaining command name
    s = s.replace("{", "").replace("}", "").replace("$", "")
    s = re.sub(r"(?:\d*\.?\d+em\s*)?plus\s*[\d.]+em\s*minus\s*[\d.]+em", " ", s).replace("™", "")
    return re.sub(r"\s+", " ", s).strip()


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", s)).strip()


YEAR = re.compile(r"(?<!\d)(19[5-9]\d|20[0-3]\d)(?!\d)")


def parse_bibitems(bbl: str) -> list[dict]:
    bbl = strip_comments(bbl)
    starts = [m.start() for m in re.finditer(r"\\bibitem\b", bbl)]
    entries = []
    for k, st in enumerate(starts):
        end = starts[k + 1] if k + 1 < len(starts) else bbl.find("\\end{thebibliography}", st)
        chunk = bbl[st + len("\\bibitem"):end if end > 0 else len(bbl)]
        j = 0
        while j < len(chunk) and chunk[j] in " \n\t%":
            j += 1
        label = ""
        if j < len(chunk) and chunk[j] == "[":
            label, j = balanced(chunk, j, "[", "]")
        while j < len(chunk) and chunk[j] in " \n\t%":
            j += 1
        key = ""
        if j < len(chunk) and chunk[j] == "{":
            key, j = balanced(chunk, j)
        body = chunk[j:]
        entries.append({"key": key.strip(), "label": label, "body": body})
    return entries


def first_surname(label: str, body_authors: str, persons: list[str]) -> str:
    lab = latex_clean(label)
    m = re.match(r"^\s*([^\s(][^()]*?)\s*(?:et al\.?|and\b|\(|,|\d{4})", lab)
    if label and m and not re.search(r"\d", m.group(1)):
        name = m.group(1).strip().strip(".")
        if name:
            return re.split(r"\s+(?:and|&)\s+", name)[0].strip()
    first = persons[0] if persons else re.split(r",\s*|\s+and\s+", body_authors.strip())[0]
    toks = first.replace(".", ". ").split()
    if not toks:
        return ""
    if len(toks) >= 2 and re.fullmatch(r"[A-Z]{1,3}", toks[-1]):  # "Mnih V" (surname first)
        return toks[0]
    return toks[-1]


def parse_entry(e: dict) -> dict:
    body = e["body"]
    persons = [latex_clean(p) for p in re.findall(r"\\bibinfo\{person\}\{((?:[^{}]|\{[^{}]*\})*)\}", body)]
    title = ""
    m = re.search(r"\\showarticletitle\{", body) or re.search(r"\\bibinfo\{title\}\{", body)
    if m:
        title, _ = balanced(body, m.end() - 1)
        title = latex_clean(title)
    segs = [sg for sg in re.split(r"\\newblock", body)]
    authors_seg = latex_clean(segs[0]) if segs else ""
    if not title:
        q = re.search(r"``(.+?)(?:,)?''", body, re.S)
        if q:
            title = latex_clean(q.group(1)).rstrip(",")
    if not title and len(segs) > 1:
        cand = [latex_clean(sg) for sg in segs[1:] if latex_clean(sg)]
        if cand:
            title = cand[0]
            title = re.sub(r"[,.]?\s*(?:19|20)\d{2}[a-z]?\.?\s*$", "", title).strip().rstrip(".").strip()
    title = re.sub(r"\s*\([^()]*\bed\.\)\s*$", "", title).strip()
    if not title and authors_seg:  # entries without \newblock: "Authors. Title. Venue"
        parts = re.split(r"(?<=[a-z0-9])\.\s+", authors_seg)
        title = parts[1] if len(parts) > 1 else ""
    visible = latex_clean(body)
    year_m = re.search(r"\((\d{4})[a-z]?\)", latex_clean(e["label"])) or re.search(r"\{(\d{4})[a-z]?\}", e["label"])
    years = YEAR.findall(visible)
    year = int(year_m.group(1)) if year_m else (int(years[-1]) if years else None)
    arx = re.findall(r"(?:arxiv[:\s\-]*(?:preprint\s*)?(?:arxiv[:\s\-]*)?|arxiv\.org/(?:abs|pdf)/|\babs/)(\d{4}\.\d{4,5})", visible, re.I)
    dois = re.findall(r"\b(10\.\d{4,9}/[^\s,;]+)", visible)
    urls = re.findall(r"https?://\S+", visible)
    return {
        "key": e["key"], "title": title, "title_norm": norm(title), "first_surname": first_surname(e["label"], authors_seg, persons),
        "year": year, "arxiv": sorted(set(arx)), "doi": sorted({d.rstrip(".") for d in dois}), "urls": urls[:3],
        "visible": visible[:1500],
    }


# ----------------------------------------------------------------------------- citations in the body
CITE_RE = re.compile(r"\\(cite|citep|citet|citealp|citealt|parencite|textcite|autocite|citenum|citeyearpar|Cite|Citep|Citet|citeauthor|citeyear|nocite)\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}")


def flatten(main: Path, root: Path, depth: int = 0) -> str:
    if depth > 6:
        return ""
    txt = strip_comments(main.read_text(errors="replace"))

    def sub(m: re.Match) -> str:
        name = m.group(2).strip()
        for cand in (root / name, root / (name + ".tex"), main.parent / name, main.parent / (name + ".tex")):
            if cand.is_file():
                return flatten(cand, root, depth + 1)
        return ""

    return re.sub(r"\\(input|include|subfile)\{([^}]+)\}", sub, txt)


def find_main(src: Path) -> Path | None:
    cands = [p for p in src.rglob("*.tex") if "\\begin{document}" in p.read_text(errors="replace")]
    if not cands:
        return None
    return max(cands, key=lambda p: p.stat().st_size)


def cite_counts(src: Path) -> tuple[dict, dict]:
    main = find_main(src)
    if not main:
        return {}, {}
    doc = flatten(main, main.parent)
    b = doc.find("\\begin{document}")
    doc = doc[b:] if b >= 0 else doc
    counts: dict[str, int] = {}
    other: dict[str, int] = {}
    for m in CITE_RE.finditer(doc):
        target = other if m.group(1) in ("citeauthor", "citeyear", "nocite") else counts
        for key in m.group(2).split(","):
            key = key.strip()
            if key:
                target[key] = target.get(key, 0) + 1
    return counts, other


def main() -> None:
    corpus, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for aid in sys.argv[3:]:
        src = corpus / aid / "src"
        bbls = list(src.rglob("*.bbl"))
        if not bbls:
            print(f"{aid}: no bbl")
            continue
        bbl = max(bbls, key=lambda p: p.stat().st_size).read_text(errors="replace")
        entries = [parse_entry(e) for e in parse_bibitems(bbl)]
        counts, other = cite_counts(src)
        for e in entries:
            e["gt_cites"] = counts.get(e["key"], 0)
            e["gt_cites_other"] = other.get(e["key"], 0)
        nocite_all = "*" in other
        res = {"id": aid, "n": len(entries), "nocite_all": nocite_all, "entries": entries}
        (out / f"{aid}.gt.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
        no_title = sum(1 for e in entries if not e["title"])
        uncited = sum(1 for e in entries if not e["gt_cites"])
        print(f"{aid}: {len(entries)} entries | no title {no_title} | arXiv {sum(bool(e['arxiv']) for e in entries)} | "
              f"DOI {sum(bool(e['doi']) for e in entries)} | GT-uncited {uncited} (only citeauthor/nocite: "
              f"{sum(1 for e in entries if not e['gt_cites'] and e['gt_cites_other'])})")


if __name__ == "__main__":
    main()
