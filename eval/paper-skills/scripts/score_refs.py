"""Score reference extraction against the .bbl ground truth.

  raw mode  : skill stage-1 output (references.raw.json) -> segmentation, year/arXiv/DOI extraction, citation linking
  final mode: any structured output (skill references.json, or a baseline JSON list) -> entry recall/precision and
              field accuracy (title / first author / year / arXiv / DOI), plus identifiers that are not printed

Usage:
  python -I score_refs.py raw   <gt.json> <references.raw.json>
  python -I score_refs.py final <gt.json> <output.json> [--json out.json]
"""
from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", s)).strip()


def compact(s: str) -> str:
    return norm(s).replace(" ", "").replace("_", "")


def toks(s: str) -> list[str]:
    return [t for t in norm(s).split() if t]


def title_in_raw(title: str, raw: str) -> float:
    """1.0 if the compact title is a substring of the compact raw text, else token coverage."""
    ct, cr = compact(title), compact(raw)
    if len(ct) >= 8 and ct in cr:
        return 1.0
    tt = toks(title)
    if 1 <= len(tt) <= 2 and len(ct) >= 4 and all(t in set(toks(raw)) for t in tt):
        return 1.0  # one/two-word titles ("DemoGPT", "AutoGPT"): whole-token match
    if len(tt) < 2:
        return 0.0
    rt = set(toks(raw))
    return sum(t in rt for t in tt) / len(tt)


def sim(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if compact(a) == compact(b):
        return 1.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def arx_norm(x: str) -> str:
    x = str(x or "").strip().lower()
    x = re.sub(r"^(?:arxiv:\s*|https?://arxiv\.org/(?:abs|pdf)/)", "", x)
    return re.sub(r"v\d+$", "", x).strip()


def doi_norm(x: str) -> str:
    x = str(x or "").strip().lower()
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", x).rstrip(".")


# ----------------------------------------------------------------------------- raw mode
def score_raw(gt: dict, raw: dict) -> dict:
    G = [g for g in gt["entries"]]
    E = raw.get("references", [])
    g2e: dict[int, int] = {}
    for gi, g in enumerate(G):
        if not g["title_norm"]:
            continue
        best, best_s = None, 0.0
        for ei, e in enumerate(E):
            s = title_in_raw(g["title"], e.get("raw", ""))
            # small preference for the expected position
            s_adj = s - 0.02 * abs(ei / max(len(E), 1) - gi / max(len(G), 1))
            if s >= 0.85 and s_adj > best_s:
                best, best_s = ei, s_adj
        if best is not None:
            g2e[gi] = best
    e_hits: dict[int, list[int]] = {}
    for gi, ei in g2e.items():
        e_hits.setdefault(ei, []).append(gi)
    titled = [gi for gi, g in enumerate(G) if g["title_norm"]]
    correct = [gi for gi in titled if gi in g2e and len(e_hits[g2e[gi]]) == 1]
    merged = sum(len(v) for v in e_hits.values() if len(v) > 1)
    missed = [gi for gi in titled if gi not in g2e]
    spurious = [ei for ei in range(len(E)) if ei not in e_hits]
    # identifier / year accuracy on correctly segmented pairs
    yr_ok = yr_n = 0
    ax_tp = ax_fn = ax_fp = 0
    doi_tp = doi_fn = doi_fp = 0
    cite_found = 0
    for gi in correct:
        g, e = G[gi], E[g2e[gi]]
        if g["year"]:
            yr_n += 1
            yr_ok += int(e.get("year") == g["year"])
        ga = {arx_norm(a) for a in g["arxiv"]}
        pa = arx_norm(e.get("arxiv", ""))
        if pa:
            if pa in ga:
                ax_tp += 1
            else:
                ax_fp += 1
        elif ga:
            ax_fn += 1
        gd = {doi_norm(d) for d in g["doi"]}
        pdoi = doi_norm(e.get("doi", ""))
        if pdoi:
            if pdoi in gd:
                doi_tp += 1
            else:
                doi_fp += 1
        elif gd:
            doi_fn += 1
        cite_found += int(e.get("cite_count", 0) > 0)
    st = raw.get("stats", {})
    return {
        "gt": len(G), "extracted": len(E), "titled_gt": len(titled),
        "seg_recall": round(len(correct) / max(len(titled), 1), 4),
        "seg_precision": round(sum(1 for v in e_hits.values() if len(v) == 1) / max(len(E), 1), 4),
        "merged": merged, "missed": len(missed), "spurious": len(spurious),
        "year_acc": round(yr_ok / max(yr_n, 1), 4),
        "arxiv": {"tp": ax_tp, "fp": ax_fp, "fn": ax_fn}, "doi": {"tp": doi_tp, "fp": doi_fp, "fn": doi_fn},
        "cite_link_recall": round(cite_found / max(len(correct), 1), 4),
        "reported_uncited": len(st.get("uncited_ref_ids", [])), "reported_dangling": len(st.get("dangling_markers", [])),
        "citation_style": raw.get("citation_style"), "citing_sentences": st.get("citing_sentences"),
        "missed_titles": [G[gi]["title"][:70] for gi in missed[:6]],
        "spurious_raw": [E[ei].get("raw", "")[:100] for ei in spurious[:6]],
        "merged_examples": [E[ei].get("raw", "")[:140] for ei, v in e_hits.items() if len(v) > 1][:4],
    }


# ----------------------------------------------------------------------------- final mode
def load_pred(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        for k in ("references", "items", "bibliography", "refs"):
            if isinstance(data.get(k), list):
                data = data[k]
                break
    if not isinstance(data, list):
        raise ValueError("cannot find a list of references")
    out = []
    for r in data:
        if not isinstance(r, dict):
            continue
        authors = r.get("authors") or r.get("author") or []
        if isinstance(authors, str):
            authors = [a.strip() for a in re.split(r"\s+and\s+|;\s*", authors) if a.strip()]
        authors = [a if isinstance(a, str) else " ".join(str(v) for v in (a.values() if isinstance(a, dict) else [a])) for a in authors]
        out.append({"title": r.get("title") or "", "authors": authors, "year": r.get("year"),
                    "arxiv": r.get("arxiv") or r.get("arxiv_id") or r.get("eprint") or "",
                    "doi": r.get("doi") or "", "url": r.get("url") or "", "raw": r.get("raw") or "",
                    "title_source": r.get("title_source", ""), "quality": r.get("quality", "")})
    return out


def year_int(y) -> int | None:
    m = re.search(r"(19|20)\d{2}", str(y or ""))
    return int(m.group(0)) if m else None


def score_final(gt: dict, preds: list[dict]) -> dict:
    G = gt["entries"]
    pairs = []
    for gi, g in enumerate(G):
        if not g["title_norm"]:
            continue
        for pi, p in enumerate(preds):
            s = sim(g["title"], p["title"])
            if s < 0.8 and p.get("raw"):
                s = max(s, 0.79 * title_in_raw(g["title"], p["raw"]))  # fallback via raw text (placeholder titles)
            if s >= 0.6:
                pairs.append((s, gi, pi))
    pairs.sort(reverse=True)
    g2p, used = {}, set()
    for s, gi, pi in pairs:
        if gi in g2p or pi in used:
            continue
        g2p[gi] = (pi, s)
        used.add(pi)
    titled = [gi for gi, g in enumerate(G) if g["title_norm"]]
    matched = [gi for gi in titled if gi in g2p and g2p[gi][1] >= 0.75]
    c = {"title": 0, "author": 0, "year": 0}
    ax = {"tp": 0, "fn": 0, "wrong": 0, "unprinted": []}
    dx = {"tp": 0, "fn": 0, "wrong": 0, "unprinted": []}
    for gi in matched:
        g, (pi, s) = G[gi], g2p[gi]
        p = preds[pi]
        c["title"] += int(s >= 0.9)
        sur = norm(g["first_surname"])
        a0 = norm(p["authors"][0]) if p["authors"] else ""
        c["author"] += int(bool(sur) and sur in a0.split() or (bool(sur) and compact(sur) in compact(a0)))
        c["year"] += int(year_int(p["year"]) == g["year"])
        ga = {arx_norm(a) for a in g["arxiv"]}
        pa = arx_norm(p["arxiv"])
        if pa:
            if pa in ga:
                ax["tp"] += 1
            elif ga:
                ax["wrong"] += 1
            else:
                ax["unprinted"].append({"arxiv": pa, "gt_title": g["title"]})
        elif ga:
            ax["fn"] += 1
        gd = {doi_norm(d) for d in g["doi"]}
        pdoi = doi_norm(p["doi"])
        if pdoi:
            if pdoi in gd:
                dx["tp"] += 1
            elif gd:
                dx["wrong"] += 1
            else:
                dx["unprinted"].append({"doi": pdoi, "gt_title": g["title"]})
        elif gd:
            dx["fn"] += 1
    n = max(len(matched), 1)
    unmatched_preds = [preds[pi]["title"][:80] for pi in range(len(preds)) if pi not in {g2p[g][0] for g in matched}]
    return {
        "gt": len(G), "pred": len(preds), "matched": len(matched),
        "entry_recall": round(len(matched) / max(len(titled), 1), 4),
        "entry_precision": round(len(matched) / max(len(preds), 1), 4),
        "title_acc": round(c["title"] / n, 4), "author_acc": round(c["author"] / n, 4), "year_acc": round(c["year"] / n, 4),
        "arxiv": {"tp": ax["tp"], "fn": ax["fn"], "wrong": ax["wrong"], "unprinted": len(ax["unprinted"])},
        "doi": {"tp": dx["tp"], "fn": dx["fn"], "wrong": dx["wrong"], "unprinted": len(dx["unprinted"])},
        "unprinted_ids": ax["unprinted"] + dx["unprinted"],
        "unmatched_pred_titles": unmatched_preds[:8], "n_unmatched_pred": len(unmatched_preds),
        "missed_gt_titles": [G[gi]["title"][:70] for gi in titled if gi not in matched][:8],
    }


def main() -> None:
    mode, gt_path, out_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    gt = json.loads(gt_path.read_text())
    if mode == "raw":
        res = score_raw(gt, json.loads(out_path.read_text(encoding="utf-8")))
    else:
        res = score_final(gt, load_pred(out_path))
    if "--json" in sys.argv:
        Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
