"""How often does the small model pick the wrong test for a leftover line, and do the checks catch it?

python -m eval.check_picks --model google_gemma-3-1b-it-Q4_K_M.gguf
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parakh import llm  # noqa: E402
from parakh import extract as ex  # noqa: E402
from parakh.ingest import read  # noqa: E402
from parakh.parse import parse_line, looks_like_result, name_part  # noqa: E402

HERE = Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="google_gemma-3-1b-it-Q4_K_M.gguf")
    args = ap.parse_args()
    gt = json.loads((HERE / "reports" / "ground_truth.json").read_text())
    c = Counter()
    examples = []
    for fn, g in gt.items():
        doc = read(HERE / "reports" / fn)
        lines = [l.text for l in doc.lines]
        names = {r["printed_name"].lower(): r["test_id"] for r in g["results"]}
        for i, t in enumerate(lines):
            if parse_line(t, doc.sex, lines[i + 1:i + 4]) or not looks_like_result(t) or ex.CONT_LINE.match(t):
                continue
            nm = " ".join(name_part(t)).lower()
            from rapidfuzz import fuzz
            truth = "none"
            if nm:
                best = max(((fuzz.ratio(nm, pn[:len(nm) + 3]), tid) for pn, tid in names.items()), default=(0, "none"))
                truth = best[1] if best[0] >= 80 else "none"
            # what the model picks, before any check
            cands = ex.candidates(" ".join(name_part(t)))
            if not cands or cands[0][1] < 55:
                continue
            if cands[0][1] >= 95 and (len(cands) == 1 or cands[0][1] - cands[1][1] >= 8):
                continue  # fuzzy, no model
            opts = [x[0] for x in cands]
            from parakh.catalogue import load
            tests, _ = load()
            menu = "\n".join(f"- {o}: {tests[o]['name']} (unit {tests[o]['unit']})" for o in opts)
            out = llm.chat([{"role": "system", "content": ex.FALLBACK_SYSTEM},
                            {"role": "user", "content": f"Printed line: {t}\nPrinted name: {' '.join(name_part(t))}\n\nOptions:\n{menu}\n- none"}],
                           schema={"type": "object", "properties": {"test": {"type": "string", "enum": opts + ["none"]}},
                                   "required": ["test"]}, max_tokens=20, model_file=args.model)
            pick = (out or {}).get("test", "none")
            final, why = ex.model_row(t, lines[i + 1:i + 4], doc.sex, args.model)
            final_id = final.test_id if final else "none"
            c["lines"] += 1
            c["model_right"] += pick == truth
            c["model_wrong"] += pick != truth
            if pick != truth and pick != "none":
                c["wrong_pick_not_none"] += 1
                c["wrong_pick_caught"] += final_id != pick
                examples.append({"line": t, "truth": truth, "model": pick, "after_checks": final_id, "why": why})
            c["final_right"] += final_id == truth
            c["final_wrong_test"] += final_id not in ("none", truth)
    res = {"model": args.model, **c, "examples": examples}
    print(json.dumps(res, indent=1))
    tag = args.model.split("-Q")[0].split("-q")[0].replace("google_", "")
    (HERE / "results" / f"picks_{tag}.json").write_text(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
