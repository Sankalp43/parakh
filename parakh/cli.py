"""Command line: download a model, read a report, or start the app.

  python -m parakh.cli download [llama-3.2-3b|gemma-3-1b|qwen2.5-1.5b]
  python -m parakh.cli read report.pdf [--hindi] [--no-model] [--json]
  python -m parakh.cli app
"""
import argparse
import json
import sys
import time


def main(argv=None):
    ap = argparse.ArgumentParser(prog="parakh")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("download", help="download a small model (one time, ~2 GB)")
    d.add_argument("name", nargs="?", default="llama-3.2-3b", help="llama-3.2-3b (default), gemma-3-1b or qwen2.5-1.5b")
    r = sub.add_parser("read", help="read and explain a report")
    r.add_argument("file")
    r.add_argument("--hindi", action="store_true")
    r.add_argument("--no-model", action="store_true", help="rules and templates only, no model")
    r.add_argument("--json", action="store_true", help="print the raw analysis as JSON")
    r.add_argument("--save", action="store_true", help="save to local history")
    sub.add_parser("app", help="start the local web app")
    a = ap.parse_args(argv)

    if a.cmd == "download":
        from .llm import download
        print(download(a.name))
        return
    if a.cmd == "app":
        from .app import main as app_main
        app_main()
        return

    from . import explain, store, llm
    from .extract import analyse
    lang = "hi" if a.hindi else "en"
    t = time.time()
    res = analyse(a.file, use_llm=not a.no_model)
    if a.save:
        store.save(res, a.file)
    if a.json:
        print(json.dumps(res, indent=1, ensure_ascii=False))
        return
    g = explain.group(res, lang)
    print(f"\n{len(res['results'])} results read in {time.time() - t:.1f}s "
          f"(sex: {res['sex'] or 'unknown'}, OCR: {res['used_ocr']})\n")
    for key in ("critical", "out", "border", "ok"):
        if not g[key]:
            continue
        print(f"== {explain.T[lang][key]} ==")
        for c in g[key]:
            band = f" [{c['band']}]" if c["band"] else ""
            print(f"  {c['name']}: {c['value']} - {c['status']}{band}  ({explain.T[lang]['range']} {c['range']})")
            if key != "ok":
                print(f"     {c['text']}")
            if c["warning"]:
                print(f"     ! {c['warning']}")
    text, src, st = explain.summary(res, lang, use_llm=not a.no_model, return_stats=True)
    print(f"\n== Summary ==\n{text.replace('**', '')}")
    if st["sentences"]:
        print(f"  ({st['model_ok']} of {st['sentences']} explanations by the model, {st['replaced']} replaced by the curated note)")
    qs = explain.doctor_questions(res, lang)
    if qs:
        print("\n== Questions for your doctor ==")
        for i, q in enumerate(qs, 1):
            print(f"  {i}. {q}")
    if res["needs_review"]:
        print("\n== Lines I couldn't read ==")
        for x in res["needs_review"]:
            print(f"  {x['line']}  ({x['reason']})")
    print(f"\n{explain.T[lang]['disclaimer']}\nModel calls: {llm.Stats.calls}, model time {llm.Stats.seconds:.1f}s")


if __name__ == "__main__":
    sys.exit(main())
