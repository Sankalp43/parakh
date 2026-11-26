"""Turn assessed results into plain-language explanations, doctor questions and a short summary.

Facts come from the curated notes (data/catalogue.json). The model only rephrases and connects them,
and any number in its output that isn't in the report or the notes gets the output thrown away.
"""
import re

from . import llm
from .catalogue import load

ORDER = {"critical low": 0, "critical high": 0, "high": 1, "low": 1, "normal": 2}
T = {
    "en": {"critical": "Needs attention soon", "out": "Outside the range", "border": "Within range but worth a look",
           "ok": "In the normal range", "high": "high", "low": "low", "normal": "normal",
           "critical high": "very high", "critical low": "very low", "range": "range",
           "src_general": "general adult range, the report didn't print one",
           "crit_note": "This is far outside the usual range. Please contact a doctor soon rather than waiting for a routine visit.",
           "disclaimer": "Parakh explains what your report says. It is not a diagnosis. Talk to your doctor before changing medicines or treatment."},
    "hi": {"critical": "जल्दी ध्यान देने की ज़रूरत", "out": "सामान्य सीमा से बाहर", "border": "सीमा में, पर देखने लायक",
           "ok": "सामान्य सीमा में", "high": "ज़्यादा", "low": "कम", "normal": "सामान्य",
           "critical high": "बहुत ज़्यादा", "critical low": "बहुत कम", "range": "सीमा",
           "src_general": "सामान्य वयस्क सीमा, रिपोर्ट में सीमा नहीं छपी थी",
           "crit_note": "यह सामान्य सीमा से बहुत दूर है। रूटीन विज़िट का इंतज़ार न करें, जल्दी डॉक्टर से संपर्क करें।",
           "disclaimer": "परख आपकी रिपोर्ट को समझाता है। यह निदान नहीं है। दवा या इलाज बदलने से पहले अपने डॉक्टर से बात करें।"},
}
BAND_HI = {"normal": "सामान्य", "prediabetes range": "प्रीडायबिटीज़ की रेंज", "diabetes range": "डायबिटीज़ की रेंज",
           "desirable": "ठीक", "borderline high": "सीमा पर ज़्यादा", "high": "ज़्यादा", "very high": "बहुत ज़्यादा",
           "optimal": "बेहतरीन", "near optimal": "लगभग ठीक", "deficient": "कमी", "insufficient": "अपर्याप्त",
           "sufficient": "पर्याप्त", "too high": "बहुत ज़्यादा", "mildly reduced": "हल्की कमी",
           "moderately reduced": "मध्यम कमी", "severely reduced": "गंभीर कमी", "kidney failure range": "किडनी फेलियर की रेंज"}
GOOD_BANDS = {"normal", "desirable", "optimal", "sufficient"}


def _fmt(x):
    if x is None:
        return None
    return f"{x:g}"


def range_text(r, lang="en"):
    lo, hi = _fmt(r["ref_low"]), _fmt(r["ref_high"])
    if lo is None and hi is None:
        return "-"
    s = f"{lo} - {hi}" if lo and hi else (f"< {hi}" if hi else f"> {lo}")
    if r["range_source"].startswith("general"):
        s += f" ({T[lang]['src_general']})"
    return s


def card(r, lang="en"):
    tests, _ = load()
    t = tests[r["test_id"]]
    st = r["status"]
    lines = [t["about"][lang]]
    if "high" in st:
        lines.append(t["high"][lang])
    elif "low" in st:
        lines.append(t["low"][lang])
    if st.startswith("critical"):
        lines.append(T[lang]["crit_note"])
    band = r.get("band")
    # only show a band when it adds something: hide "normal", repeats of the status, and "good" bands on flagged values
    if band and (band == "normal" or band == st or (st != "normal" and band in GOOD_BANDS)):
        band = None
    if band and lang == "hi":
        band = BAND_HI.get(band, band)
    return {"test_id": r["test_id"], "name": t["name"], "value": f"{_fmt(r['value'])} {r['unit']}".strip(),
            "status": T[lang].get(st, st), "status_key": st, "band": band, "range": range_text(r, lang),
            "text": " ".join(lines), "warning": r.get("warning", ""), "panel": t["panel"]}


def group(analysis, lang="en"):
    g = {"critical": [], "out": [], "border": [], "ok": []}
    for r in sorted(analysis["results"], key=lambda r: ORDER.get(r["status"], 3)):
        c = card(r, lang)
        if r["status"].startswith("critical"):
            g["critical"].append(c)
        elif r["status"] in ("high", "low"):
            g["out"].append(c)
        elif r.get("band") and r["band"] not in GOOD_BANDS and r["band"] != "normal":
            g["border"].append(c)
        else:
            g["ok"].append(c)
    return g


# ---------- questions for the doctor (rules, not model) ----------

def _st(res, tid):
    for r in res:
        if r["test_id"] == tid:
            return r["status"], r.get("band")
    return None, None


Q = [  # (condition, en, hi)
    (lambda s: "low" in (s("hemoglobin")[0] or "") and "low" in (s("mcv")[0] or ""),
     "My hemoglobin and MCV are low. Could this be iron deficiency, and should I get ferritin checked?",
     "मेरा हीमोग्लोबिन और MCV कम है। क्या यह आयरन की कमी हो सकती है, और क्या फेरिटिन की जाँच करानी चाहिए?"),
    (lambda s: "low" in (s("hemoglobin")[0] or "") and "high" in (s("mcv")[0] or ""),
     "My hemoglobin is low and my red cells are large. Should I get vitamin B12 and folate checked?",
     "मेरा हीमोग्लोबिन कम है और लाल कोशिकाएँ बड़ी हैं। क्या विटामिन B12 और फोलेट की जाँच करानी चाहिए?"),
    (lambda s: "low" in (s("hemoglobin")[0] or ""),
     "What is causing my low hemoglobin, and do I need treatment or more tests?",
     "मेरे कम हीमोग्लोबिन की वजह क्या है, और क्या इलाज या और जाँच की ज़रूरत है?"),
    (lambda s: s("hba1c")[1] in ("prediabetes range", "diabetes range") or s("glucose_fasting")[1] in ("prediabetes range", "diabetes range"),
     "My sugar results are above normal. Do I need a repeat test, and what changes in diet or exercise would help most?",
     "मेरी शुगर सामान्य से ज़्यादा है। क्या दोबारा जाँच करानी चाहिए, और खानपान या व्यायाम में क्या बदलाव सबसे ज़्यादा मदद करेंगे?"),
    (lambda s: s("ldl")[1] in ("borderline high", "high", "very high") or s("total_cholesterol")[1] in ("borderline high", "high"),
     "Given my cholesterol numbers and my other risk factors, what LDL target should I aim for? Do I need medicine?",
     "मेरे कोलेस्ट्रॉल और बाकी जोखिमों को देखते हुए, मेरा LDL लक्ष्य क्या होना चाहिए? क्या दवा की ज़रूरत है?"),
    (lambda s: s("triglycerides")[1] in ("borderline high", "high", "very high"),
     "My triglycerides are high. Was I fasting long enough, and what should I cut down on?",
     "मेरे ट्राइग्लिसराइड्स ज़्यादा हैं। क्या मैंने जाँच से पहले पर्याप्त उपवास किया था, और मुझे क्या कम करना चाहिए?"),
    (lambda s: "high" in (s("tsh")[0] or ""),
     "My TSH is high. Do I have an underactive thyroid, and should free T4 be checked?",
     "मेरा TSH ज़्यादा है। क्या मेरा थायरॉइड कम काम कर रहा है, और क्या फ्री T4 की जाँच करानी चाहिए?"),
    (lambda s: "low" in (s("tsh")[0] or ""),
     "My TSH is low. Could my thyroid be overactive, or is my thyroid medicine dose too high?",
     "मेरा TSH कम है। क्या मेरा थायरॉइड ज़्यादा काम कर रहा है, या थायरॉइड की दवा की खुराक ज़्यादा है?"),
    (lambda s: "high" in (s("alt")[0] or "") or "high" in (s("ast")[0] or "") or "high" in (s("ggt")[0] or ""),
     "My liver enzymes are raised. Could this be fatty liver or a medicine I take? Do I need an ultrasound?",
     "मेरे लिवर एंज़ाइम बढ़े हुए हैं। क्या यह फैटी लिवर या मेरी किसी दवा की वजह से हो सकता है? क्या अल्ट्रासाउंड की ज़रूरत है?"),
    (lambda s: "high" in (s("creatinine")[0] or "") or "low" in (s("egfr")[0] or ""),
     "My kidney numbers are outside the range. Should this be repeated, and are any of my medicines a concern for the kidneys?",
     "मेरी किडनी की जाँच के नंबर सीमा से बाहर हैं। क्या इसे दोबारा कराना चाहिए, और क्या मेरी कोई दवा किडनी के लिए चिंता की बात है?"),
    (lambda s: "low" in (s("vitamin_d")[0] or "") or s("vitamin_d")[1] in ("deficient", "insufficient"),
     "My vitamin D is low. What dose should I take, for how long, and when should I recheck it?",
     "मेरा विटामिन D कम है। मुझे कितनी खुराक, कितने समय तक लेनी चाहिए, और दोबारा कब जाँच करानी चाहिए?"),
    (lambda s: "low" in (s("vitamin_b12")[0] or ""),
     "My vitamin B12 is low. Should I take tablets or injections?",
     "मेरा विटामिन B12 कम है। क्या मुझे गोलियाँ लेनी चाहिए या इंजेक्शन?"),
    (lambda s: "high" in (s("uric_acid")[0] or ""),
     "My uric acid is high. Am I at risk of gout or kidney stones, and does it need treatment?",
     "मेरा यूरिक एसिड ज़्यादा है। क्या मुझे गाउट या पथरी का खतरा है, और क्या इलाज की ज़रूरत है?"),
    (lambda s: "low" in (s("platelets")[0] or ""),
     "My platelets are low. What could be causing it, and should it be rechecked soon?",
     "मेरे प्लेटलेट्स कम हैं। इसकी वजह क्या हो सकती है, और क्या जल्दी दोबारा जाँच करानी चाहिए?"),
    (lambda s: "high" in (s("wbc")[0] or "") or "high" in (s("crp")[0] or ""),
     "My infection or inflammation markers are up. Is there an infection that needs treatment?",
     "मेरे संक्रमण या सूजन के संकेत बढ़े हुए हैं। क्या कोई संक्रमण है जिसका इलाज ज़रूरी है?"),
]


def doctor_questions(analysis, lang="en"):
    res = analysis["results"]
    s = lambda tid: _st(res, tid)
    out, anemia_done = [], False
    for i, (cond, en, hi) in enumerate(Q):
        try:
            ok = cond(s)
        except Exception:
            ok = False
        if not ok:
            continue
        if i <= 2:  # anaemia questions: only the most specific one
            if anemia_done:
                continue
            anemia_done = True
        out.append(en if lang == "en" else hi)
    if any(r["status"].startswith("critical") for r in res):
        out.insert(0, "Some values are far outside the range. How soon should I see you?" if lang == "en"
                   else "कुछ मान सीमा से बहुत बाहर हैं। मुझे आपसे कितनी जल्दी मिलना चाहिए?")
    return out


# ---------- model-written summary, checked sentence by sentence ----------

HINDI_MODEL_TEXT = False

SENT_SYS = {
    "en": ("You help a person understand their own blood test. For each finding, write ONE short, warm, plain-English "
           "sentence that says what the test is and what being high or low can mean, using only the note given. "
           "Say clearly whether it is high or low. Don't diagnose, don't suggest medicines or doses, don't say it is fine "
           "or nothing to worry about, and don't use any numbers."),
    "hi": ("आप किसी व्यक्ति को उसकी खून की जाँच समझाते हैं। हर नतीजे के लिए सरल हिंदी में एक छोटा वाक्य लिखें: जाँच क्या है "
           "और उसका ज़्यादा या कम होना क्या बता सकता है, सिर्फ़ दिए गए नोट से। साफ़ बताएँ कि मान ज़्यादा है या कम। "
           "निदान न करें, दवा या खुराक न बताएँ, यह न कहें कि सब ठीक है या चिंता की बात नहीं, और कोई नंबर न लिखें।"),
}
UP = {"en": r"\b(high|higher|raised|elevated|above|increased|up)\b", "hi": r"(ज़्यादा|ज्यादा|अधिक|बढ़)"}
DOWN = {"en": r"\b(low|lower|reduced|below|decreased|deficien\w*|down)\b", "hi": r"(कम|घट|कमी)"}
REASSURE = {"en": r"\b(good(?! cholesterol)|fine|great|nothing to worry|no need to worry|is normal|within (the )?normal|not a concern|not a cause for concern|don't worry|harmless|usually not a concern)\b",
            "hi": r"(अच्छा|ठीक है|चिंता की बात नहीं|चिंता न करें|सामान्य है)"}
DOSE = r"\b(\d+\s*(mg|mcg|iu|units?)|tablet|dose|take\s+\w+\s+(daily|once|twice))\b"


def _findings(analysis, lang):
    g = group(analysis, lang)
    tests, _ = load()
    out = []
    for c in g["critical"] + g["out"]:
        t = tests[c["test_id"]]
        d = "high" if "high" in c["status_key"] else "low"
        out.append({"id": c["test_id"], "name": t["name"], "dir": d, "note": t[d][lang], "card": c})
    return g, out


def check_sentence(text, f, lang):
    """Return '' if the sentence is acceptable for finding f, else the reason."""
    tl = text.lower()
    note = f["note"].lower()
    if not text.strip():
        return "empty"
    stripped = re.sub(r"\b(t3|t4|ft3|ft4|b12|hba1c|a1c|25-oh|25 oh|vitamin d3|ldl-c|hdl-c|non-hdl|1st)\b", "", tl)
    if re.search(r"\d", stripped):
        return "has a number"
    if lang == "en":
        t = load()[0][f["id"]]
        names = {t["name"].lower().split(" (")[0], f["id"].replace("_", " "),
                 *[a.lower() for a in t["aliases"] if len(a) > 2]}
        if not any(re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", tl) for n in names):
            return "doesn't name the test"
    up, down = re.search(UP[lang], tl), re.search(DOWN[lang], tl)
    if f["dir"] == "high":
        if not up:
            return "doesn't say high"
        if down and not re.search(DOWN[lang], note):
            return "says low for a high value"
    else:
        if not down:
            return "doesn't say low"
        if up and not re.search(UP[lang], note):
            return "says high for a low value"
    if re.search(REASSURE[lang], tl) and not re.search(REASSURE[lang], note):
        return "reassures about an out-of-range value"
    if re.search(DOSE, tl):
        return "mentions medicine or dose"
    return ""


def template_sentence(f, lang):
    if lang == "en":
        return f"Your {f['name']} is {f['dir']}. {f['note']}"
    return f"आपका {f['name']} {'ज़्यादा' if f['dir'] == 'high' else 'कम'} है। {f['note']}"


def opening(g, lang):
    n_out, n_ok = len(g["critical"]) + len(g["out"]), len(g["ok"]) + len(g["border"])
    if lang == "en":
        if n_out == 0:
            s = f"All {n_ok} results we could read are within the range printed on your report."
        else:
            s = f"{n_ok} of your {n_ok + n_out} results are within range, and {n_out} are outside it."
        if g["critical"]:
            s += " Some values are far outside the range, so please speak to a doctor soon."
        return s
    if n_out == 0:
        s = f"जो {n_ok} नतीजे पढ़े जा सके, वे सब रिपोर्ट में छपी सीमा के अंदर हैं।"
    else:
        s = f"आपके {n_ok + n_out} नतीजों में से {n_ok} सीमा के अंदर हैं और {n_out} बाहर हैं।"
    if g["critical"]:
        s += " कुछ मान सीमा से बहुत बाहर हैं, इसलिए जल्दी डॉक्टर से बात करें।"
    return s


def closing(g, lang):
    border = [c for c in g["border"]]
    if not border:
        return ""
    names = ", ".join(f"{c['name']} ({c['band']})" for c in border)
    return (f"Within range but worth keeping an eye on: {names}." if lang == "en"
            else f"सीमा में हैं, पर ध्यान रखने लायक: {names}।")


def _label(f, lang):
    d = T[lang][f["dir"]]
    return f"{f['name']} ({d})"


def summary(analysis, lang="en", model_file=None, use_llm=True, stream_cb=None, return_stats=False):
    """Model writes one sentence per out-of-range finding; code checks each one and swaps in the template
    sentence when a check fails. Returns (text, source[, stats])."""
    g, finds = _findings(analysis, lang)
    stats = {"sentences": len(finds), "model_ok": 0, "replaced": 0, "reasons": []}
    drafts = []
    if lang == "hi" and not HINDI_MODEL_TEXT:
        use_llm = False  # 3B Hindi got ~1 in 10 sentences wrong in meaning, so Hindi uses the curated notes
    if use_llm and finds:
        facts = "\n".join(f"{i + 1}. {f['name']} is {f['dir']}. Note: {f['note']}" for i, f in enumerate(finds))
        ex = ("Example finding: 1. Ferritin is low. Note: Low ferritin means your iron stores are running low.\n"
              "Example answer: 1. Your ferritin is low, which means your body's iron stores are running low.") if lang == "en" else (
              "उदाहरण: 1. Ferritin is low. Note: कम फेरिटिन का मतलब है आयरन का भंडार कम हो रहा है।\n"
              "उदाहरण जवाब: 1. आपका फेरिटिन कम है, यानी शरीर में आयरन का भंडार कम हो रहा है।")
        out = llm.chat([{"role": "system", "content": SENT_SYS[lang] + "\n\n" + ex},
                        {"role": "user", "content": f"Findings:\n{facts}\n\nWrite exactly {len(finds)} numbered sentences, one per finding, same order."}],
                       max_tokens=70 * len(finds) + 40, temperature=0.0, model_file=model_file) or ""
        got = {}
        for m in re.finditer(r"(?m)^\s*(\d+)[.)]\s*(.+?)\s*$", out):
            got.setdefault(int(m.group(1)), m.group(2).strip())
        drafts = [got.get(i + 1, "") for i in range(len(finds))]
    sents = []
    for i, f in enumerate(finds):
        d = drafts[i] if i < len(drafts) else ""
        why = check_sentence(d, f, lang) if use_llm else "no model"
        if why:
            stats["replaced"] += 1
            stats["reasons"].append((f["id"], why, d))
            body = f["note"]
        else:
            stats["model_ok"] += 1
            body = d
        sents.append(f"**{_label(f, lang)}:** {body}")
    text = opening(g, lang)
    if sents:
        text += "\n\n" + "\n".join(f"- {x}" for x in sents)
    if closing(g, lang):
        text += "\n\n" + closing(g, lang)
    src = "model" if finds and stats["model_ok"] == len(finds) else ("mixed" if stats["model_ok"] else "template")
    return (text, src, stats) if return_stats else (text, src)


def numbers_ok(text, source):
    allowed = {float(x) for x in re.findall(r"\d+(?:\.\d+)?", source)}
    for x in re.findall(r"\d+(?:\.\d+)?", text):
        if float(x) not in allowed:
            return False, x
    return True, None


# ---------- questions about the report ----------

ASK_SYS = {
    "en": ("You answer questions about the person's own blood test report, using only the report facts and notes given. "
           "Keep answers short, calm and plain. Mention the facts on both sides that matter for the question (what is "
           "out of range and what is fine), and suggest talking it through with their doctor. If the answer isn't in the facts, say you can't tell from the report and suggest "
           "asking their doctor. Never give a diagnosis or medicine doses. Never invent numbers."),
    "hi": ("आप व्यक्ति की अपनी खून की जाँच रिपोर्ट के बारे में सवालों के जवाब देते हैं, सिर्फ़ दी गई जानकारी से। "
           "जवाब छोटे और सरल रखें। अगर जवाब जानकारी में नहीं है, तो कहें कि रिपोर्ट से पता नहीं चलता और डॉक्टर से पूछने की सलाह दें। "
           "कभी निदान या दवा की खुराक न बताएँ। कभी नंबर न गढ़ें।"),
}
NO_ANSWER = {"en": "I can't answer that reliably from your report. Please ask your doctor.",
             "hi": "आपकी रिपोर्ट से मैं इसका भरोसेमंद जवाब नहीं दे सकता। कृपया अपने डॉक्टर से पूछें।"}


def full_facts(analysis, lang="en"):
    """Out-of-range results with their notes, then a compact list of the normal ones (keeps the prompt short)."""
    lines, normal = [], []
    for r in analysis["results"]:
        c = card(r, lang)
        b = f", {c['band']}" if c["band"] else ""
        if r["status"] == "normal" and not (r.get("band") and r["band"] not in GOOD_BANDS):
            normal.append(f"{c['name']} {c['value']}")
        else:
            lines.append(f"- {c['name']}: {c['value']} ({c['status']}{b}; {T[lang]['range']} {c['range']}). {c['text']}")
    if normal:
        lines.append(("Normal: " if lang == "en" else "सामान्य: ") + "; ".join(normal))
    return "\n".join(lines)


def ask(analysis, question, history=(), lang="en", model_file=None, stream_cb=None):
    facts = full_facts(analysis, lang)
    msgs = [{"role": "system", "content": ASK_SYS[lang] + "\n\nReport facts:\n" + facts}]
    for q, a in list(history)[-3:]:
        msgs += [{"role": "user", "content": q}, {"role": "assistant", "content": a}]
    msgs.append({"role": "user", "content": question})
    text = (llm.chat(msgs, max_tokens=200, temperature=0.0, model_file=model_file, stream_cb=stream_cb) or "").strip()
    ok, bad = numbers_ok(text, facts + " " + question)
    if not ok:
        return NO_ANSWER[lang] + (f" (The draft answer mentioned {bad}, which isn't in your report, so I dropped it.)"
                                  if lang == "en" else ""), False
    return text, True
