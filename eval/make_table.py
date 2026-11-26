"""Build the results tables (markdown) from eval/results/*.json."""
import json
from pathlib import Path

R = Path(__file__).resolve().parent / "results"
SUB = (Path(__file__).resolve().parent / "subset.txt").read_text().strip().split(",")
K = ["gt", "found", "value_ok", "range_ok", "flag_ok", "false_pos", "hallucinated"]


def load(name, subset):
    d = json.loads((R / f"{name}.json").read_text())
    per = [p for p in d["per_report"] if (p["file"] in SUB) or not subset]
    t = {k: sum(p[k] for p in per) for k in K}
    t["sec"] = sum(p["seconds"] for p in per) / len(per)
    t["n"] = len(per)
    t["rss"] = d["summary"]["peak_rss_mb"]
    return t


def pct(a, b):
    return f"{100 * a / b:.0f}%"


def row(label, t, mem=True):
    return (f"| {label} | {pct(t['found'], t['gt'])} | {pct(t['value_ok'], t['gt'])} | {pct(t['flag_ok'], t['gt'])} | "
            f"{t['false_pos']} | {t['hallucinated']} | {t['sec']:.1f} s |" + (f" {t['rss'] / 1024:.1f} GB |" if mem else ""))


def main():
    sub = [("Ask the model to read the whole report: Gemma-3-1B", "llm_only_gemma-3-1b-it_subset"),
           ("Ask the model to read the whole report: Qwen2.5-1.5B", "llm_only_qwen2.5-1.5b-instruct_subset"),
           ("Parakh, rules only (no model)", "rules"),
           ("Parakh with Gemma-3-1B", "pipeline_gemma-3-1b-it"),
           ("Parakh with Llama-3.2-3B (default)", "pipeline_Llama-3.2-3B-Instruct")]
    out = ["**Same 13 reports (356 values), all methods**", "",
           "| Method | Tests found | Values right | Flag right | Wrong test | Invented numbers | Time / report |",
           "|---|---|---|---|---|---|---|"]
    for label, f in sub:
        out.append(row(label, load(f, True), mem=False))
    out += ["", "**All 36 reports (860 values)**", "",
            "| Method | Tests found | Values right | Flag right | Wrong test | Invented numbers | Time / report | Peak RAM |",
            "|---|---|---|---|---|---|---|---|"]
    for label, f in [("Parakh, rules only (no model)", "rules"), ("Parakh with Gemma-3-1B", "pipeline_gemma-3-1b-it"),
                     ("Parakh with Qwen2.5-1.5B", "pipeline_qwen2.5-1.5b-instruct"),
                     ("Parakh with Llama-3.2-3B (default)", "pipeline_Llama-3.2-3B-Instruct")]:
        out.append(row(label, load(f, False)))
    picks = ["", "**Leftover lines: the model's pick vs. what the checks let through (49 lines, 41 of them not a listed test)**", "",
             "| Model | Said \"none\" when it should | Wrong picks | Wrong picks the checks stopped |", "|---|---|---|---|"]
    for label, f in [("Gemma-3-1B", "picks_gemma-3-1b-it"), ("Qwen2.5-1.5B", "picks_qwen2.5-1.5b-instruct"),
                     ("Llama-3.2-3B", "picks_Llama-3.2-3B-Instruct")]:
        d = json.loads((R / f"{f}.json").read_text())
        real = lambda e: e["line"].startswith(("lron", "Basophils")) or e["truth"] != "none"
        nontest = [e for e in d["examples"] if not real(e)]
        stopped = sum(1 for e in nontest if e["after_checks"] == "none")
        picks.append(f"| {label} | {41 - len(nontest)} of 41 | {len(nontest)} | {stopped} of {len(nontest)} |")
    text = "\n".join(out + picks)
    (R / "tables.md").write_text(text)
    print(text)


if __name__ == "__main__":
    main()
