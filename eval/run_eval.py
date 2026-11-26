"""Evaluate extraction on the synthetic set.

Modes:
  rules     - rule parser only, no model
  pipeline  - Parakh: rules + shortlist-and-pick model fallback + checks
  llm_only  - baseline: give the whole report text to the small model, ask for JSON

python -m eval.run_eval --mode pipeline --model google_gemma-3-1b-it-Q4_K_M.gguf
"""
import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parakh import llm  # noqa: E402
from parakh.extract import analyse, assess, candidates  # noqa: E402
from parakh.ingest import read  # noqa: E402
from parakh.catalogue import match_test  # noqa: E402
from parakh.parse import Row  # noqa: E402
from eval.score import score  # noqa: E402

HERE = Path(__file__).resolve().parent
KEYS = ["gt", "pred", "found", "value_ok", "unit_ok", "range_ok", "flag_ok", "false_pos", "hallucinated"]

BASELINE_SYSTEM = ("You extract lab test results from the text of a medical lab report. List EVERY test result row "
                   "in the report, in order, as JSON: name as printed, numeric value, unit, and the reference range "
                   "low and high numbers (null if not printed). Skip patient details and headings.\n"
                   "Example input line: 'Haemoglobin (Hb) 11.2 L gm/dl 12.0 - 15.0'\n"
                   "Example output item: {\"name\": \"Haemoglobin (Hb)\", \"value\": 11.2, \"unit\": \"gm/dl\", "
                   "\"ref_low\": 12.0, \"ref_high\": 15.0}")
BASELINE_SCHEMA = {"type": "object", "properties": {"results": {"type": "array", "items": {
    "type": "object", "properties": {"name": {"type": "string"}, "value": {"type": "number"},
                                     "unit": {"type": "string"}, "ref_low": {"type": ["number", "null"]},
                                     "ref_high": {"type": ["number", "null"]}},
    "required": ["name", "value", "unit", "ref_low", "ref_high"]}, "minItems": 1}}, "required": ["results"]}


def llm_only(path, model_file):
    doc = read(path)
    from llama_cpp import Llama
    if not hasattr(llm_only, "m") or llm_only.mf != model_file:
        llm_only.m = Llama(str(llm.MODELS_DIR / model_file), n_ctx=8192, n_threads=os.cpu_count(), verbose=False)
        llm_only.mf = model_file
    t = time.time()
    out = llm_only.m.create_chat_completion(
        messages=[{"role": "system", "content": BASELINE_SYSTEM}, {"role": "user", "content": doc.text}],
        response_format={"type": "json_object", "schema": BASELINE_SCHEMA}, max_tokens=2600, temperature=0.0)
    llm.Stats.calls += 1
    llm.Stats.seconds += time.time() - t
    llm.Stats.completion_tokens += out["usage"]["completion_tokens"]
    try:
        items = json.loads(out["choices"][0]["message"]["content"])["results"]
    except Exception:
        items = []
    results, seen = [], set()
    for it in items:
        tid = match_test(it.get("name", ""))
        if not tid:  # be generous to the baseline: accept a close fuzzy match
            c = candidates(it.get("name", ""))
            tid = c[0][0] if c and c[0][1] >= 85 else None
        if not tid or tid in seen or it.get("value") is None:
            continue
        seen.add(tid)
        r = Row(tid, it["name"], float(it["value"]), str(it["value"]), it.get("unit") or "",
                it.get("ref_low"), it.get("ref_high"), "", "", "llm_only")
        results.append(assess(r, doc.sex))
    return {"results": results, "needs_review": []}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default="pipeline", choices=["rules", "pipeline", "llm_only"])
    ap.add_argument("--model", default="google_gemma-3-1b-it-Q4_K_M.gguf")
    ap.add_argument("--subset", default="", help="comma list of file names; default all")
    ap.add_argument("--reports", default=str(HERE / "reports"))
    args = ap.parse_args()

    gt = json.loads((Path(args.reports) / "ground_truth.json").read_text())
    files = args.subset.split(",") if args.subset else list(gt)
    proc = psutil.Process()
    tot, by_layout, per = Counter(), {}, []
    peak = proc.memory_info().rss
    llm.Stats.reset()
    t_all = time.time()
    for fn in files:
        path = Path(args.reports) / fn
        t = time.time()
        if args.mode == "llm_only":
            r = llm_only(path, args.model)
        else:
            r = analyse(path, use_llm=(args.mode == "pipeline"), model_file=args.model)
        dt = time.time() - t
        peak = max(peak, proc.memory_info().rss)
        s = score(gt[fn]["results"], r["results"], read(path).text)
        lay = gt[fn]["meta"]["layout"]
        by_layout.setdefault(lay, Counter())
        for k in KEYS:
            tot[k] += s[k]
            by_layout[lay][k] += s[k]
        warned_wrong = sum(1 for e in s["errors"] if e[0] == "value"
                           and any(x["test_id"] == e[1] and x.get("warning") for x in r["results"]))
        tot["wrong_value_warned"] += warned_wrong
        tot["needs_review"] += len(r.get("needs_review", []))
        per.append({"file": fn, "layout": lay, "seconds": round(dt, 2), **{k: s[k] for k in KEYS},
                    "errors": [list(map(str, e)) for e in s["errors"]]})
        print(f"{fn:24s} {lay:18s} {dt:6.1f}s found {s['found']}/{s['gt']} value_ok {s['value_ok']} fp {s['false_pos']} hall {s['hallucinated']}", flush=True)
    summary = dict(mode=args.mode, model=args.model if args.mode != "rules" else None, reports=len(files),
                   seconds_total=round(time.time() - t_all, 1),
                   seconds_per_report=round((time.time() - t_all) / len(files), 2),
                   model_calls=llm.Stats.calls, model_seconds=round(llm.Stats.seconds, 1),
                   peak_rss_mb=round(peak / 2 ** 20), totals=dict(tot),
                   by_layout={k: dict(v) for k, v in by_layout.items()})
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    tag = f"{args.mode}" + ("" if args.mode == "rules" else "_" + args.model.split("-Q")[0].split("-q")[0].replace("google_", ""))
    if args.subset:
        tag += "_subset"
    (out_dir / f"{tag}.json").write_text(json.dumps({"summary": summary, "per_report": per}, indent=1))
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
