"""Extraction: rules first, small model only for rows the rules can't read, then a grounding check."""
import re

from . import llm
from .catalogue import load, norm_unit, norm_name, to_canonical, fallback_range
from .ingest import read
from .parse import parse_line, looks_like_result, name_part, Row, NUM

FALLBACK_SYSTEM = (
    "You match a test name printed on a lab report to one test from a short list. "
    "Answer 'none' if the printed name is a different test, for example an absolute count, "
    "mean platelet volume (MPV), or anything not in the list. Do not guess."
)


def candidates(name, k=5):
    """Shortlist catalogue tests whose names look like the printed name."""
    from rapidfuzz import fuzz
    tests, alias = load()
    n = norm_name(name)
    bare = re.sub(r"[^a-z0-9]", "", n)
    best = {}
    for a, tid in alias.items():
        sc = max(fuzz.token_sort_ratio(n, a), fuzz.ratio(bare, re.sub(r"[^a-z0-9]", "", a)))
        if sc > best.get(tid, 0):
            best[tid] = sc
    return sorted(best.items(), key=lambda x: -x[1])[:k]


STOP = {"s", "serum", "plasma", "blood", "level", "test", "of", "the", "by", "method", "calculated", "direct", "total"}


def name_agreement(printed, test_id):
    """Share of the printed name's words that match a word in one of the test's known names."""
    from rapidfuzz import fuzz
    tests, _ = load()
    t = tests[test_id]
    words = {w for a in [t["name"], *t["aliases"]] for w in re.findall(r"[a-z0-9]+", norm_name(a))}
    words |= {re.sub(r"[^a-z0-9]", "", norm_name(a)) for a in t["aliases"]}
    toks = [w for w in re.findall(r"[a-z0-9]+", norm_name(re.sub(r"(?<=[A-Za-z0-9])-(?=[A-Za-z0-9])", "", printed)))
            if w not in STOP and not w.isdigit()]
    if not toks:
        return 1.0
    hit = sum(1 for w in toks if max((fuzz.ratio(w, x) for x in words), default=0) >= 75)
    return hit / len(toks)


def _compatible(row):
    """The printed name must agree with the chosen test, the unit must convert to the test's unit,
    and the value and printed range must be plausible for that test."""
    tests, _ = load()
    t = tests[row.test_id]
    if name_agreement(row.printed_name, row.test_id) < 0.6:
        return False, f"printed name doesn't match {t['name']}"
    if row.unit:
        cv, ok = to_canonical(row.test_id, row.value, row.unit)
        if not ok:
            return False, f"unit {row.unit} doesn't fit {t['name']}"
    else:
        cv = row.value
    lo, hi = fallback_range(row.test_id)
    ref = hi if hi is not None else lo
    if ref and (cv > ref * 10 or (lo and cv < lo / 4)):
        return False, f"value {row.value} implausible for {t['name']}"
    # the printed reference range should look like this test's usual range
    if row.ref_high is not None and hi:
        ph, _ = to_canonical(row.test_id, row.ref_high, row.unit) if row.unit else (row.ref_high, True)
        if ph is not None and not (hi / 3 <= ph <= hi * 3):
            return False, f"printed range doesn't look like {t['name']}"
    return True, ""


def model_row(line, next_lines, sex, model_file=None, use_llm=True):
    """For a line the rules couldn't name: shortlist, let the model pick, then let rules read the numbers."""
    tests, _ = load()
    ntoks = name_part(line)
    if not ntoks:
        return None, "no name"
    name = " ".join(ntoks)
    # table cells often wrap a long name onto the next line ("Mean Corpuscular Hb" / "Concentration")
    if next_lines and re.fullmatch(r"[A-Za-z()\-/ ]{3,40}", next_lines[0].strip()) and len(next_lines[0].split()) <= 3:
        joined = name + " " + next_lines[0].strip()
        c2 = candidates(joined)
        if c2 and c2[0][1] > (candidates(name)[0][1] if candidates(name) else 0):
            name = joined
    cands = candidates(name)
    if not cands or cands[0][1] < 55:
        return None, "no similar test"
    if cands[0][1] >= 95 and (len(cands) == 1 or cands[0][1] - cands[1][1] >= 8):
        tid, how = cands[0][0], "fuzzy"
    elif use_llm:
        opts = [c[0] for c in cands]
        menu = "\n".join(f"- {c}: {tests[c]['name']} (unit {tests[c]['unit']})" for c in opts)
        out = llm.chat([{"role": "system", "content": FALLBACK_SYSTEM},
                        {"role": "user", "content": f"Printed line: {line}\nPrinted name: {name}\n\nOptions:\n{menu}\n- none"}],
                       schema={"type": "object", "properties": {"test": {"type": "string", "enum": opts + ["none"]}},
                               "required": ["test"]}, max_tokens=20, model_file=model_file)
        if not out or out.get("test") in (None, "none"):
            return None, "model said none"
        tid, how = out["test"], "llm"
    else:
        return None, "ambiguous, no model"
    row = parse_line(line, sex, next_lines, force=(len(ntoks), tid))
    if row is None:
        return None, "couldn't read value"
    row.printed_name = name
    ok, why = _compatible(row)
    if not ok:
        return None, "rejected: " + why
    row.method = how
    return row, "ok"


CONT_LINE = re.compile(r"^\s*(male|female|men|women|desirable|optimal|near optimal|borderline( high)?|high|very high|low|"
                       r"normal|deficien\w*|insufficien\w*|sufficien\w*|toxic|prediabet\w*|diabet\w*|children|adults?)\s*[:\-]",
                       re.I)


def extract(path, use_llm=True, model_file=None, log=None, sex=None):
    doc = read(path)
    if sex in ("male", "female"):
        doc.sex = sex
    lines = [l.text for l in doc.lines]
    rows, review, seen, leftovers = [], [], set(), []
    # pass 1: rules
    for i, text in enumerate(lines):
        r = parse_line(text, doc.sex, lines[i + 1:i + 4])
        if r is not None:
            if doc.lines[i].source == "ocr":
                r.note = "ocr"
            if r.test_id not in seen:
                seen.add(r.test_id)
                rows.append(r)
        elif looks_like_result(text) and not CONT_LINE.match(text):
            leftovers.append(i)
    # pass 2: shortlist + model, only for tests the rules didn't already find
    for i in leftovers:
        text = lines[i]
        r2, why = model_row(text, lines[i + 1:i + 4], doc.sex, model_file, use_llm)
        if log:
            log(f"fallback: {text!r} -> {(r2.test_id, r2.method) if r2 else why}")
        if r2 and r2.test_id not in seen:
            if doc.lines[i].source == "ocr":
                r2.note = "ocr"
            seen.add(r2.test_id)
            rows.append(r2)
        elif r2 is None and why not in ("model said none", "no similar test"):
            review.append({"line": text, "reason": why})
    return doc, rows, review


# ---------- status ----------

def assess(row, sex=None):
    """Attach canonical value, the range used and a status to a row."""
    tests, _ = load()
    t = tests[row.test_id]
    cval, ok = to_canonical(row.test_id, row.value, row.unit)
    lo, hi, src = row.ref_low, row.ref_high, "report"
    if lo is None and hi is None:
        flo, fhi = fallback_range(row.test_id, sex)
        # fallback ranges are in canonical units; only usable if we could convert
        if ok:
            lo, hi, src = flo, fhi, "general adult range (report had none)"
            v = cval
        else:
            v, src = row.value, "none"
    else:
        v = row.value  # report range is in the printed unit
    status = "normal"
    if lo is not None and v < lo:
        status = "low"
    if hi is not None and v > hi:
        status = "high"
    crit = t.get("critical")
    if crit and ok:
        if crit[0] is not None and cval < crit[0]:
            status = "critical low"
        if crit[1] is not None and cval > crit[1]:
            status = "critical high"
    band = None
    if t.get("bands") and ok:
        for b in t["bands"]:
            if b["max"] is None or cval <= b["max"]:
                band = b["label"]
                break
    warn = ""
    if row.ref_low is not None and row.ref_high is not None and row.ref_high > 0:
        if row.value < row.ref_low / 4 or row.value > row.ref_high * 8:
            warn = "This value is far outside the printed range. It may have been misread, so check it against your report."
    if row.note == "ocr":
        warn = (warn + " " if warn else "") + "Read from a scanned image, so double-check the number."
    return {"warning": warn, "test_id": row.test_id, "name": t["name"], "panel": t["panel"], "printed_name": row.printed_name,
            "value": row.value, "unit": row.unit, "canonical_value": cval, "canonical_unit": t["unit"],
            "ref_low": lo, "ref_high": hi, "range_source": src, "status": status, "band": band,
            "lab_flag": row.flag, "method": row.method, "note": row.note}


def analyse(path, use_llm=True, model_file=None, log=None, sex=None):
    doc, rows, review = extract(path, use_llm, model_file, log, sex)
    results = [assess(r, doc.sex) for r in rows]
    return {"file": str(path), "sex": doc.sex, "age": doc.age, "date": doc.date, "used_ocr": doc.used_ocr,
            "results": results, "needs_review": review}
