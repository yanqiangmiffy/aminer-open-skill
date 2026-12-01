"""Score the reference-extraction agent runs (skill vs bare) against the .bbl ground truth.

For identifiers the agent output but the paper does not print, look them up (arXiv API / Crossref) and classify them
as "correct from memory" or "wrong" (hallucinated).
Usage: python -I score_agent_refs.py <scratch_dir> [tag ...]   -> prints a table, writes runs/agent_refs_scores.json
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

S = Path(sys.argv[1])
TAGS = sys.argv[2:] or ["r1"]
sys.path.insert(0, str(S / "eval_scripts"))
from score_refs import load_pred, score_final, sim, norm  # noqa: E402

UA = {"User-Agent": "skill-eval/0.1"}
CACHE = S / "runs" / "id_lookup_cache.json"
cache = json.loads(CACHE.read_text()) if CACHE.exists() else {}


def arxiv_titles(ids):
    todo = [i for i in ids if f"arxiv:{i}" not in cache]
    for k in range(0, len(todo), 50):
        chunk = todo[k:k + 50]
        url = "https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"id_list": ",".join(chunk), "max_results": 60})
        try:
            xml = urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read().decode()
            ns = "{http://www.w3.org/2005/Atom}"
            for e in ET.fromstring(xml).findall(ns + "entry"):
                aid = re.sub(r"v\d+$", "", e.findtext(ns + "id").split("/abs/")[-1])
                cache[f"arxiv:{aid}"] = " ".join((e.findtext(ns + "title") or "").split())
            for i in chunk:
                cache.setdefault(f"arxiv:{i}", "(not found)")
        except Exception as exc:  # noqa: BLE001
            print("arxiv lookup failed", exc)
            time.sleep(20)
        time.sleep(3)
    return {i: cache.get(f"arxiv:{i}", "") for i in ids}


def doi_title(doi):
    key = f"doi:{doi}"
    if key not in cache:
        try:
            r = urllib.request.urlopen(urllib.request.Request("https://api.crossref.org/works/" + urllib.parse.quote(doi), headers=UA), timeout=30)
            cache[key] = (json.load(r)["message"].get("title") or [""])[0]
        except Exception:  # noqa: BLE001
            cache[key] = ""
        time.sleep(1)
    return cache[key]


def find(task_dir: Path):
    for p in (task_dir / "references.json", task_dir / "ws" / "references.json"):
        if p.exists():
            return p
    return None


def meta(task_dir: Path):
    for d in (task_dir, task_dir / "ws"):
        f = d / "_result.json"
        if f.exists():
            try:
                r = json.loads(f.read_text())
            except json.JSONDecodeError:
                return {}
            t = json.loads((d / "_timing.json").read_text()) if (d / "_timing.json").exists() else {}
            return {"cost": r.get("total_cost_usd"), "turns": r.get("num_turns"), "seconds": t.get("seconds"),
                    "error": bool(r.get("is_error")), "result": str(r.get("result", ""))[:200]}
    return {}


rows = []
for cond in ("skill_claude", "bare_claude"):
    for tag in TAGS:
        base = S / "agent_runs" / "refs" / cond / tag
        if not base.exists():
            continue
        for d in sorted(p for p in base.iterdir() if p.is_dir() and re.match(r"\d{4}\.\d{5}", p.name)):
            aid, m = d.name, meta(d)
            out = find(d)
            row = {"cond": cond, "tag": tag, "id": aid, **m, "ok": bool(out) and not m.get("error")}
            if out and (S / "gt" / f"{aid}.gt.json").exists():
                gt = json.loads((S / "gt" / f"{aid}.gt.json").read_text())
                sc = score_final(gt, load_pred(out))
                # classify identifiers that the paper does not print
                arx = [u["arxiv"] for u in sc["unprinted_ids"] if "arxiv" in u]
                titles = arxiv_titles(arx) if arx else {}
                good = bad = unverified = 0
                for u in sc["unprinted_ids"]:
                    t = titles.get(u["arxiv"], "") if "arxiv" in u else doi_title(u["doi"])
                    if not t:
                        unverified += 1  # lookup failed or id unknown: do not call it a hallucination blindly
                    elif sim(t, u["gt_title"]) >= 0.8:
                        good += 1
                    else:
                        bad += 1
                sc["unprinted_correct"], sc["unprinted_wrong"], sc["unprinted_unverified"] = good, bad, unverified
                sc.pop("unprinted_ids")
                row.update(sc)
            elif out:  # Chinese paper: no .bbl; check grounding of titles in the rule-stage raw text instead
                raw = json.loads((S / "runs" / "rule_v9" / f"{aid}.raw.json").read_text())["references"]
                preds = load_pred(out)
                raws = [norm(r["raw"]).replace(" ", "") for r in raw]
                grounded = sum(1 for p in preds if p["title"] and any(norm(p["title"]).replace(" ", "") in r for r in raws))
                row.update({"pred": len(preds), "gt": len(raw), "titles_grounded": grounded,
                            "with_year": sum(1 for p in preds if p["year"]), "with_arxiv": sum(1 for p in preds if p["arxiv"])})
            rows.append(row)
CACHE.write_text(json.dumps(cache))
(S / "runs" / "agent_refs_scores.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1))
for r in rows:
    if "entry_recall" in r:
        print(f"{r['cond']:12s} {r['tag']:5s} {r['id']} n={r['pred']}/{r['gt']} recall={r['entry_recall']:.3f} prec={r['entry_precision']:.3f} "
              f"title={r['title_acc']:.3f} author={r['author_acc']:.3f} year={r['year_acc']:.3f} arXiv(tp/fn/wrong)={r['arxiv']['tp']}/{r['arxiv']['fn']}/{r['arxiv']['wrong']} "
              f"DOI={r['doi']['tp']}/{r['doi']['fn']}/{r['doi']['wrong']} unprinted ok/wrong/unverified={r['unprinted_correct']}/{r['unprinted_wrong']}/{r['unprinted_unverified']} "
              f"${r.get('cost') or 0:.2f} {r.get('seconds')}s turns={r.get('turns')}")
    elif "titles_grounded" in r:
        print(f"{r['cond']:12s} {r['tag']:5s} {r['id']} n={r['pred']}/{r['gt']} titles grounded={r['titles_grounded']} year={r['with_year']} arXiv={r['with_arxiv']} ${r.get('cost') or 0:.2f} {r.get('seconds')}s")
    else:
        print(f"{r['cond']:12s} {r['tag']:5s} {r['id']} NO OUTPUT ({r.get('result', '')[:60]})")
