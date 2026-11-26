"""Score predictions against ground truth."""
import re

from parakh.catalogue import norm_unit

NUM = r"\d+(?:\.\d+)?"


def _eq(a, b, tol=1e-6):
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) <= tol * max(1.0, abs(float(b)))


def printed(text, x):
    return any(_eq(float(m.group(0)), x) for m in re.finditer(NUM, text)) if x is not None else True


def score(gt_results, pred_results, source_text):
    gt = {g["test_id"]: g for g in gt_results}
    pred = {}
    for p in pred_results:
        pred.setdefault(p["test_id"], p)
    s = dict(gt=len(gt), pred=len(pred), found=0, value_ok=0, unit_ok=0, range_ok=0, flag_ok=0,
             false_pos=0, hallucinated=0, errors=[])
    for tid, p in pred.items():
        if not printed(source_text, p["value"]):
            s["hallucinated"] += 1
        if tid not in gt:
            s["false_pos"] += 1
            s["errors"].append(("false_pos", tid, p.get("value")))
    for tid, g in gt.items():
        p = pred.get(tid)
        if not p:
            s["errors"].append(("missed", tid, g["printed_name"]))
            continue
        s["found"] += 1
        if _eq(p["value"], g["value"]):
            s["value_ok"] += 1
        else:
            s["errors"].append(("value", tid, g["value"], p["value"]))
        if norm_unit(p.get("unit") or "") == norm_unit(g["unit"] or ""):
            s["unit_ok"] += 1
        else:
            s["errors"].append(("unit", tid, g["unit"], p.get("unit")))
        if _eq(p.get("ref_low"), g["ref_low"]) and _eq(p.get("ref_high"), g["ref_high"]):
            s["range_ok"] += 1
        else:
            s["errors"].append(("range", tid, (g["ref_low"], g["ref_high"]), (p.get("ref_low"), p.get("ref_high"))))
        gflag = "high" if g["flag"] == "H" else "low" if g["flag"] == "L" else "normal"
        pst = p.get("status", "")
        pflag = "high" if "high" in pst else "low" if "low" in pst else "normal"
        if gflag == pflag:
            s["flag_ok"] += 1
        else:
            s["errors"].append(("flag", tid, gflag, pst))
    return s
