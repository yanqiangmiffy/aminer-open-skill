"""Score the insight-classification agent runs.

Per run: completion, sentences / opinions / scored, paper-level means, evidence coverage, cost.
Gold check (3 papers x 40 sentences): skill labels vs gold (3 classes), rule prior vs gold, and for every condition the
binary "opinion vs not" decision (bare runs only list their opinion sentences, matched to our sentences by text).
Stability: r1 vs r2 of the same condition.
Usage: python -I score_agent_insight.py <scratch_dir> <skill_scripts_dir>
"""
import difflib
import json
import re
import statistics
import sys
from collections import Counter
from pathlib import Path

S, SK = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(SK))
from insight_lib import load_scores, load_stage1  # noqa: E402

GOLD = {**json.loads((S / "gold/gold_en.json").read_text()), **json.loads((S / "gold/gold_zh.json").read_text())}
CLASSES = ("context", "citation", "opinion")


def norm(t: str) -> str:
    return re.sub(r"[\W_]+", "", (t or "").lower())


def run_dir(cond, tag, aid):
    d = S / "agent_runs" / "insight" / cond / tag / aid
    return d / "ws" if (d / "ws").exists() else d


def meta(d: Path) -> dict:
    f = d / "_result.json"
    if not f.exists():
        return {}
    try:
        r = json.loads(f.read_text())
    except json.JSONDecodeError:
        return {"error": True}
    t = json.loads((d / "_timing.json").read_text()) if (d / "_timing.json").exists() else {}
    return {"cost": r.get("total_cost_usd") or 0, "turns": r.get("num_turns"), "seconds": t.get("seconds"),
            "error": bool(r.get("is_error")), "result": str(r.get("result", ""))[:160]}


def bare_items(d: Path) -> list[dict]:
    f = d / "insight_scores.json"
    if not f.exists():
        return []
    data = json.loads(f.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        data = next((v for v in data.values() if isinstance(v, list)), [])
    out = []
    for it in data:
        if not isinstance(it, dict):
            continue
        txt = it.get("text") or it.get("sentence") or ""
        try:
            sc = {k: float(it[k]) for k in ("depth", "breadth", "height")}
        except (KeyError, TypeError, ValueError):
            continue
        out.append({"text": txt, **sc, "rationale": str(it.get("rationale", ""))})
    return out


def skill_state(d: Path) -> dict | None:
    """Find the skill's work products under the run directory."""
    sent = sorted(d.rglob("sentences.json"), key=lambda p: len(str(p)))
    rep = sorted(d.rglob("insight_report.json"), key=lambda p: len(str(p)))
    if not sent:
        return None
    data = json.loads(sent[0].read_text(encoding="utf-8"))
    work = sent[0].parent
    label_dirs = [p for p in work.rglob("stage1*.json")]
    labels, covered, _ = load_stage1([p for p in label_dirs]) if label_dirs else ({}, set(), [])
    score_files = [p for p in work.rglob("stage2*.json") if p.parent.name != "stage2"]
    scores, _ = load_scores(score_files) if score_files else ({}, [])
    plan = work / "stage2" / "plan.json"
    return {"data": data, "labels": labels, "covered": covered, "scores": scores,
            "report": json.loads(rep[0].read_text(encoding="utf-8")) if rep else None,
            "plan": json.loads(plan.read_text()) if plan.exists() else None}


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    return (po - pe) / (1 - pe) if pe < 1 else 1.0


def prf(pred: list[bool], gold: list[bool]) -> tuple[float, float, float]:
    tp = sum(p and g for p, g in zip(pred, gold))
    p = tp / max(sum(pred), 1)
    r = tp / max(sum(gold), 1)
    return p, r, (2 * p * r / (p + r) if p + r else 0.0)


def match_opinions(texts: list[str], sentences: dict[int, str]) -> set[int]:
    """Map free-text opinion sentences (bare runs) to sentence ids of the parsed paper."""
    ids = set()
    nsent = {i: norm(t) for i, t in sentences.items()}
    for t in texts:
        nt = norm(t)
        if len(nt) < 12:
            continue
        best, best_r = None, 0.0
        for i, ns in nsent.items():
            if nt[:80] in ns or ns[:80] in nt:
                best, best_r = i, 1.0
                break
            r = difflib.SequenceMatcher(None, nt[:200], ns[:200]).quick_ratio()
            if r > 0.75:
                r = difflib.SequenceMatcher(None, nt[:200], ns[:200]).ratio()
                if r > best_r:
                    best, best_r = i, r
        if best is not None and best_r >= 0.75:
            ids.add(best)
    return ids


rows, states, bare = [], {}, {}
for cond in ("skill_claude", "bare_claude"):
    for tag in ("r1", "r2"):
        base = S / "agent_runs" / "insight" / cond / tag
        if not base.exists():
            continue
        for p in sorted(x for x in base.iterdir() if x.is_dir()):
            d = run_dir(cond, tag, p.name)
            m = meta(d)
            row = {"cond": cond, "tag": tag, "id": p.name, **m, "report_md": (d / "insight_report.md").exists()}
            items = bare_items(d)
            row["n_scores_file"] = len(items)
            if items:
                row["file_means"] = {k: round(statistics.mean(x[k] for x in items), 2) for k in ("depth", "breadth", "height")}
            if cond == "skill_claude":
                st = skill_state(d)
                if st:
                    states[(tag, p.name)] = st
                    rep = st["report"]
                    row["sentences"] = len(st["data"]["sentences"])
                    row["labeled"] = len(st["covered"] & {s["id"] for s in st["data"]["sentences"]})
                    if rep:
                        row["types"] = rep["sentence_types"]["counts"]
                        row["scored"] = rep["overall"]["n_scored"]
                        row["composite"] = rep["overall"]["composite_mean"]
                        row["level"] = rep["overall"]["level"]
                        row["means"] = {k: rep["dimensions"]["stats"][k]["mean"] for k in ("depth", "breadth", "height")}
                        row["confidence"] = rep["confidence"]
                        row["section_types"] = {k: v["n"] for k, v in rep["section_types"].items()}
                    if st["plan"]:
                        items_p = st["plan"]["items"]
                        row["evidence_share"] = round(sum(1 for x in items_p if x["with_evidence"]) / max(len(items_p), 1), 3)
                        row["sampled"] = st["plan"].get("sampled")
                    rats = [v["rationale"] for v in st["scores"].values()]
                    row["rationale_names_R"] = round(sum(1 for r in rats if re.search(r"\bR\d+", r)) / max(len(rats), 1), 3)
            else:
                bare[(tag, p.name)] = items
            rows.append(row)

# ---------------------------------------------------------------- gold agreement
gold_rows = []
for aid, gold in GOLD.items():
    ids = [int(i) for i in gold]
    g = [gold[str(i)] for i in ids]
    sent_json = S / "runs" / "sent_new" / aid / "sentences.json"
    data = json.loads(sent_json.read_text(encoding="utf-8"))
    texts = {s["id"]: s["text"] for s in data["sentences"]}
    rule = {s["id"]: s["rule"]["type"] for s in data["sentences"]}
    res = {"id": aid, "n": len(ids)}
    r = [rule[i] for i in ids]
    res["rule_acc"] = round(sum(x == y for x, y in zip(r, g)) / len(g), 3)
    res["rule_kappa"] = round(kappa(r, g), 3)
    res["rule_opinion_prf"] = [round(x, 3) for x in prf([x == "opinion" for x in r], [y == "opinion" for y in g])]
    for tag in ("r1", "r2"):
        st = states.get((tag, aid))
        if st:
            stexts = {s["id"]: s["text"] for s in st["data"]["sentences"]}
            same = all(stexts.get(i) == texts.get(i) for i in ids)
            lab = [st["labels"].get(i, st["data"]["sentences"][i - 1]["rule"]["type"]) if i in st["covered"] else "UNLABELED" for i in ids]
            res[f"skill_{tag}_same_sentences"] = same
            res[f"skill_{tag}_acc"] = round(sum(x == y for x, y in zip(lab, g)) / len(g), 3)
            res[f"skill_{tag}_kappa"] = round(kappa(lab, g), 3)
            res[f"skill_{tag}_opinion_prf"] = [round(x, 3) for x in prf([x == "opinion" for x in lab], [y == "opinion" for y in g])]
        items = bare.get((tag, aid))
        if items:
            ops = match_opinions([x["text"] for x in items], texts)
            res[f"bare_{tag}_opinions_listed"] = len(items)
            res[f"bare_{tag}_opinions_matched"] = len(ops)
            res[f"bare_{tag}_opinion_prf"] = [round(x, 3) for x in prf([i in ops for i in ids], [y == "opinion" for y in g])]
    gold_rows.append(res)

# ---------------------------------------------------------------- stability r1 vs r2
stab = []
for aid in sorted({a for (t, a) in states} | {a for (t, a) in bare}):
    s1, s2 = states.get(("r1", aid)), states.get(("r2", aid))
    if s1 and s2:
        common = sorted(s1["covered"] & s2["covered"])
        l1 = [s1["labels"].get(i, "context") for i in common]
        l2 = [s2["labels"].get(i, "context") for i in common]
        o1 = {i for i in common if s1["labels"].get(i) == "opinion"}
        o2 = {i for i in common if s2["labels"].get(i) == "opinion"}
        both = sorted(set(s1["scores"]) & set(s2["scores"]))
        comp = lambda sc: (sc["depth"] + sc["breadth"] + sc["height"]) / 3  # noqa: E731
        diffs = [abs(comp(s1["scores"][i]) - comp(s2["scores"][i])) for i in both]
        within1 = [all(abs(s1["scores"][i][k] - s2["scores"][i][k]) <= 1 for k in ("depth", "breadth", "height")) for i in both]
        r1c = s1["report"]["overall"]["composite_mean"] if s1["report"] else None
        r2c = s2["report"]["overall"]["composite_mean"] if s2["report"] else None
        stab.append({"cond": "skill", "id": aid, "label_kappa": round(kappa(l1, l2), 3), "label_agree": round(sum(a == b for a, b in zip(l1, l2)) / len(common), 3),
                     "opinion_jaccard": round(len(o1 & o2) / max(len(o1 | o2), 1), 3), "both_scored": len(both),
                     "mean_abs_composite_diff": round(statistics.mean(diffs), 3) if diffs else None,
                     "all_dims_within_1": round(sum(within1) / len(within1), 3) if within1 else None,
                     "paper_composite": [r1c, r2c]})
    b1, b2 = bare.get(("r1", aid)), bare.get(("r2", aid))
    if b1 and b2:
        data = json.loads((S / "runs" / "sent_new" / aid / "sentences.json").read_text(encoding="utf-8"))
        texts = {s["id"]: s["text"] for s in data["sentences"]}
        o1, o2 = match_opinions([x["text"] for x in b1], texts), match_opinions([x["text"] for x in b2], texts)
        m1 = statistics.mean((x["depth"] + x["breadth"] + x["height"]) / 3 for x in b1)
        m2 = statistics.mean((x["depth"] + x["breadth"] + x["height"]) / 3 for x in b2)
        stab.append({"cond": "bare", "id": aid, "n_opinions": [len(b1), len(b2)], "opinion_jaccard": round(len(o1 & o2) / max(len(o1 | o2), 1), 3),
                     "paper_composite": [round(m1, 3), round(m2, 3)]})

out = {"runs": rows, "gold": gold_rows, "stability": stab}
(S / "runs" / "agent_insight_scores.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
for r in rows:
    print({k: v for k, v in r.items() if k not in ("result",)})
print("---- gold")
for g in gold_rows:
    print(g)
print("---- stability")
for s in stab:
    print(s)
