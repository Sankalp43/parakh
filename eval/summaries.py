"""Generate verified summaries for a few reports with a given model, for manual review."""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parakh.extract import analyse
from parakh import explain
model, lang = sys.argv[1], sys.argv[2]
files = sys.argv[3].split(",")
out = []
for fn in files:
    a = analyse(f"eval/reports/{fn}", model_file=model)
    t = time.time()
    text, src, st = explain.summary(a, lang, model_file=model, return_stats=True)
    out.append({"file": fn, "seconds": round(time.time() - t, 1), "stats": st, "text": text})
    print(fn, st["model_ok"], "/", st["sentences"], round(time.time() - t, 1), flush=True)
tag = model.split("-Q")[0].split("-q")[0].replace("google_", "")
Path(f"eval/results/summaries_{tag}_{lang}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False))
