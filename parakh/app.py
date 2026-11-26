"""Parakh local web app. Runs at http://127.0.0.1:7860, no internet needed after setup."""
import os
import time
import html

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
os.environ.setdefault("HF_HUB_OFFLINE", "1")

import gradio as gr  # noqa: E402
import pandas as pd  # noqa: E402

from . import explain, store, llm  # noqa: E402
from .catalogue import load  # noqa: E402
from .extract import analyse  # noqa: E402

COLORS = {"critical": "#b42318", "out": "#b54708", "border": "#a15c07", "ok": "#067647"}
BG = {"critical": "#fef3f2", "out": "#fffaeb", "border": "#fefbe8", "ok": "#f6fef9"}

CSS = """
.pk-group h3 {margin: 14px 0 6px 0; font-size: 15px;}
.pk-card {border-radius: 10px; padding: 10px 12px; margin: 6px 0; border: 1px solid #e4e7ec;}
.pk-top {display:flex; justify-content:space-between; gap:10px; font-weight:600;}
.pk-meta {font-size: 12px; color:#475467; margin-top:2px;}
.pk-text {font-size: 13.5px; margin-top:6px; line-height:1.45;}
.pk-warn {font-size: 12.5px; margin-top:6px; color:#b42318;}
.pk-note {font-size: 12px; color:#475467;}
"""


def cards_html(groups, lang):
    t = explain.T[lang]
    out = ['<div class="pk-group">']
    for key in ("critical", "out", "border", "ok"):
        items = groups[key]
        if not items:
            continue
        out.append(f'<h3 style="color:{COLORS[key]}">{t[key]} ({len(items)})</h3>')
        for c in items:
            band = f" · {html.escape(c['band'])}" if c["band"] else ""
            warn = f'<div class="pk-warn">⚠ {html.escape(c["warning"])}</div>' if c["warning"] else ""
            body = f'<div class="pk-text">{html.escape(c["text"])}</div>' if key != "ok" else ""
            out.append(f'<div class="pk-card" style="background:{BG[key]}"><div class="pk-top"><span>{html.escape(c["name"])}</span>'
                       f'<span style="color:{COLORS[key]}">{html.escape(c["value"])} · {html.escape(c["status"])}{band}</span></div>'
                       f'<div class="pk-meta">{t["range"]}: {html.escape(c["range"])} · {html.escape(c["panel"])}</div>{body}{warn}</div>')
    out.append("</div>")
    return "\n".join(out)


def table(analysis):
    rows = []
    for r in analysis["results"]:
        how = {"rule": "rules", "fuzzy": "rules (fuzzy name)", "llm": "model picked the name"}.get(r["method"], r["method"])
        if r.get("note") == "ocr":
            how += ", scanned"
        rows.append([r["name"], f"{r['value']:g} {r['unit']}".strip(), r["status"], r.get("band") or "",
                     explain.range_text(r), how])
    return pd.DataFrame(rows, columns=["Test", "Value", "Status", "Band", "Range used", "How it was read"])


def run(file, lang_label, sex_choice, save, state):
    lang = "hi" if lang_label.startswith("हिन्दी") else "en"
    if file is None:
        yield ("Upload a report first.", "", None, "", "", "", state, gr.update())
        return
    path = file if isinstance(file, str) else file.name
    t0 = time.time()
    llm.Stats.reset()
    log = []
    a = analyse(path, log=log.append, sex=sex_choice if sex_choice in ("male", "female") else None)
    t_read = time.time() - t0
    g = explain.group(a, lang)
    qs = explain.doctor_questions(a, lang)
    review = "\n".join(f"- `{html.escape(x['line'])}` ({x['reason']})" for x in a["needs_review"]) or "Nothing. Every result line was read."
    head = (f"**{len(a['results'])} results read** in {t_read:.1f}s"
            + (f" · scanned report, read with OCR" if a["used_ocr"] else "")
            + (f" · sex: {a['sex']}" if a["sex"] else " · sex not found on report, using general ranges where needed")
            + (f" · age {a['age']}" if a["age"] else "") + (f" · collected {a['date']}" if a["date"] else ""))
    changes_md = ""
    if save and a["results"]:
        store.save(a, path)
        ch = store.changes(a, path)
        if ch:
            tests, _ = load()
            changes_md = "**Since your last report:**\n" + "\n".join(
                f"- {c['name']}: {c['before']:g} → {c['now']:g} {c['unit']} ({c['before_date']})" for c in ch[:12])
    qs_md = "\n".join(f"{i}. {q}" for i, q in enumerate(qs, 1)) or ("No specific questions. Your results look in range."
                                                                   if lang == "en" else "कोई खास सवाल नहीं। आपके नतीजे सीमा में हैं।")
    state = {"analysis": a, "lang": lang, "path": path}
    hist_choices = gr.update(choices=[(load()[0][t]["name"], t) for t in store.tests_with_history(1)])
    base = (head, cards_html(g, lang), table(a), qs_md, review, changes_md, state, hist_choices)
    yield (head + "\n\n_Writing a short summary on your device…_",) + base[1:]

    text, src, st = explain.summary(a, lang, return_stats=True)
    note = ""
    if st["sentences"] and lang == "hi" and not explain.HINDI_MODEL_TEXT:
        note = "\n\n<span class='pk-note'>हिंदी में समझाने वाले वाक्य हाथ से लिखे और जाँचे गए नोट्स से आते हैं।</span>"
    elif st["sentences"]:
        note = (f"\n\n<span class='pk-note'>{st['model_ok']} of {st['sentences']} explanations written by the model and checked; "
                f"{st['replaced']} replaced with the curated note because the draft failed a check.</span>")
    took = time.time() - t0
    foot = (f"\n\n<span class='pk-note'>Total {took:.1f}s on this computer · {llm.Stats.calls} small-model calls · "
            f"nothing was sent over the internet.</span>")
    yield (head + "\n\n" + text + note + "\n\n_" + explain.T[lang]["disclaimer"] + "_" + foot,) + base[1:]


def plot(test_id):
    if not test_id:
        return None, ""
    h = store.history(test_id)
    if not h:
        return None, "No saved values yet."
    df = pd.DataFrame(h)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    md = "\n".join(f"- {r['date']}: {r['value']:g} {r['unit']} ({r['status']})" for r in h)
    return gr.update(value=df[["date", "value"]], y_title=h[0]["unit"]), md


def chat(msg, hist, state):
    hist = hist or []
    if not state or "analysis" not in state:
        hist = hist + [{"role": "user", "content": msg}, {"role": "assistant", "content": "Read a report first."}]
        return hist, ""
    pairs = []
    for i in range(0, len(hist) - 1, 2):
        if hist[i]["role"] == "user":
            pairs.append((hist[i]["content"], hist[i + 1]["content"]))
    ans, ok = explain.ask(state["analysis"], msg, pairs, state["lang"])
    hist = hist + [{"role": "user", "content": msg}, {"role": "assistant", "content": ans}]
    return hist, ""


def build():
    with gr.Blocks(title="Parakh") as demo:
        gr.Markdown("## Parakh · your lab report, explained on your own computer\n"
                    "Drop in a blood test PDF or a photo. Everything runs locally with a small model. Nothing is uploaded.")
        state = gr.State({})
        with gr.Row():
            with gr.Column(scale=1, min_width=260):
                f = gr.File(label="Lab report (PDF, PNG, JPG)", file_types=[".pdf", ".png", ".jpg", ".jpeg"])
                lang = gr.Radio(["English", "हिन्दी (Hindi)"], value="English", label="Language")
                sex = gr.Dropdown(["from report", "male", "female"], value="from report", label="Sex (for sex-specific ranges)")
                save = gr.Checkbox(True, label="Save to my history on this computer")
                go = gr.Button("Read my report", variant="primary")
                changes = gr.Markdown()
            with gr.Column(scale=3):
                summary = gr.Markdown()
                with gr.Tabs():
                    with gr.Tab("Explained"):
                        cards = gr.HTML()
                    with gr.Tab("All results"):
                        tbl = gr.Dataframe(wrap=True, interactive=False)
                    with gr.Tab("Questions for your doctor"):
                        qs = gr.Markdown()
                    with gr.Tab("Ask about your report"):
                        bot = gr.Chatbot(height=360)
                        q = gr.Textbox(placeholder="e.g. Is my cholesterol something to worry about?", label="Your question")
                    with gr.Tab("History"):
                        pick = gr.Dropdown(label="Test", choices=[])
                        lp = gr.LinePlot(x="date", y="value", height=260)
                        hist_md = gr.Markdown()
                    with gr.Tab("Couldn't read"):
                        rev = gr.Markdown()
        go.click(run, [f, lang, sex, save, state], [summary, cards, tbl, qs, rev, changes, state, pick])
        q.submit(chat, [q, bot, state], [bot, q])
        pick.change(plot, [pick], [lp, hist_md])
    return demo


def main():
    # system fonts only: the default theme fetches Google Fonts, which breaks the offline promise
    theme = gr.themes.Soft(font=["system-ui", "Segoe UI", "Noto Sans", "sans-serif"],
                           font_mono=["ui-monospace", "Consolas", "monospace"])
    build().queue().launch(server_name="127.0.0.1", server_port=int(os.environ.get("PORT", 7860)), css=CSS, theme=theme)


if __name__ == "__main__":
    main()
