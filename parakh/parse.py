"""Rule-based row parser. Handles the common cases without any model."""
import re
from dataclasses import dataclass, asdict

from .catalogue import match_test, norm_unit

NUM = r"\d+(?:\.\d+)?"
NUM_RE = re.compile(rf"^[<>]?=?{NUM}$")
FLAG_TOKENS = {"h", "l", "[h]", "[l]", "(h)", "(l)", "high", "low", "*", "**", "↑", "↓", "hh", "ll", "[hh]", "[ll]"}
SKIP_WORDS = re.compile(r"\b(patient|sample id|collected|reported|registered|ref\. by|referred|page \d|barcode|lab no|age\s*/\s*sex|uhid)\b", re.I)
SEX_RANGE = re.compile(rf"\b(male|men|m)\s*[:\-]?\s*([<>]=?\s*{NUM}|{NUM}\s*(?:-|–|to)\s*{NUM})", re.I)
FEM_RANGE = re.compile(rf"\b(female|women|f)\s*[:\-]?\s*([<>]=?\s*{NUM}|{NUM}\s*(?:-|–|to)\s*{NUM})", re.I)
BAND_WORDS = re.compile(r"\b(desirable|optimal|normal|borderline|high|very high|near optimal|deficien|insufficien|sufficien|prediabet|diabet)", re.I)


@dataclass
class Row:
    test_id: str
    printed_name: str
    value: float
    value_text: str
    unit: str
    ref_low: float = None
    ref_high: float = None
    flag: str = ""
    line: str = ""
    method: str = "rule"   # "rule" or "llm"
    note: str = ""

    def dict(self):
        return asdict(self)


def parse_range(text, sex=None):
    """Return (low, high, note) from free reference text."""
    t = text.replace("–", "-").replace("—", "-")
    t = re.sub(r"(?i)\bup\s*to\b", "<", t)
    t = re.sub(r"(?i)\bless than\b", "<", t)
    t = re.sub(r"(?i)\bmore than\b|\bgreater than\b", ">", t)
    # sex-specific ranges
    if re.search(r"(?i)\b(male|female)\b", t):
        m = (FEM_RANGE if sex == "female" else SEX_RANGE).search(t) if sex else None
        if sex == "male":
            # make sure 'male' didn't match inside 'female'
            for mm in SEX_RANGE.finditer(t):
                if not re.search(r"(?i)fe$", t[:mm.start()]):
                    m = mm
                    break
            else:
                m = None
        if m:
            lo, hi, _ = parse_range(m.group(2))
            return lo, hi, f"{sex} range"
        return None, None, "sex-specific range, sex unknown"
    # banded ranges: take the first (healthy) band
    if BAND_WORDS.search(t):
        first = re.split(r"(?i)\b(?:borderline|near optimal|high|very high|insufficien|deficien|prediabet)", t)[0]
        lo, hi, _ = parse_range(re.sub(BAND_WORDS, "", first))
        if lo is not None or hi is not None:
            return lo, hi, "healthy band"
    m = re.search(rf"({NUM})\s*(?:-|to)\s*({NUM})", t)
    if m:
        return float(m.group(1)), float(m.group(2)), ""
    m = re.search(rf"<\s*=?\s*({NUM})", t)
    if m:
        return None, float(m.group(1)), ""
    m = re.search(rf">\s*=?\s*({NUM})", t)
    if m:
        return float(m.group(1)), None, ""
    return None, None, ""


def _split_name(tokens):
    """Find the longest token prefix that is a known test name."""
    best = None
    for k in range(1, min(len(tokens), 9) + 1):
        if re.fullmatch(r"\.+", tokens[k - 1]) or NUM_RE.match(tokens[k - 1].strip("[]()")):
            break
        name = " ".join(tokens[:k])
        tid = match_test(name)
        if tid:
            best = (k, tid, name)
    return best


def _clean_tokens(text):
    text = re.sub(r"\.{2,}", " ", text)
    # split values glued to units, e.g. "57%" or "5760/cumm" (but not "10^3/uL" or "B12")
    text = re.sub(r"(?<![\w^.])(\d+(?:\.\d+)?)(%|mg|gm|g/|ng|pg|iu|IU|U/|u/|mm|fl|fL|/cumm|/µL|/uL|lakh|mill|mEq|µ)",
                  r"\1 \2", text)
    text = text.replace("(Ref:", " (Ref: ").replace("Ref:", " Ref: ")
    return [t for t in text.split() if t]


def name_part(text):
    """Tokens before the first number: the printed test name."""
    toks = _clean_tokens(text)
    out = []
    for t in toks:
        if NUM_RE.match(t.strip("[]()")):
            break
        out.append(t)
    return out


def parse_line(text, sex=None, next_lines=(), force=None):
    """Try to parse one text line as a result row. Returns Row, or None if it isn't one.
    force=(n_name_tokens, test_id) skips name matching (used after the model picks the test)."""
    if SKIP_WORDS.search(text):
        return None
    toks = _clean_tokens(text)
    hit = _split_name(toks) if force is None else (force[0], force[1], " ".join(toks[:force[0]]))
    if not hit:
        return None
    k, tid, name = hit
    rest = toks[k:]
    # value: first numeric token within the next 3 tokens
    cands = [i for i, t in enumerate(rest[:4]) if NUM_RE.match(t.strip("[]()"))]
    if not cands:
        return None
    vi = cands[0]
    # prefer a number that is directly followed by a unit or a flag (guards against OCR'd dot leaders)
    for i in cands:
        nxt = rest[i + 1].lower() if i + 1 < len(rest) else ""
        if nxt and (norm_unit(nxt) not in (None, "ratio") or nxt in FLAG_TOKENS):
            vi = i
            break
    vtext = rest[vi].strip("[]()")
    if vtext[0] in "<>":
        return None  # "<0.5" style values: leave for review
    value = float(vtext)
    after = rest[vi + 1:]
    flag, unit, j = "", None, 0
    while j < len(after) and j < 4:
        tok = after[j]
        low = tok.lower()
        if low in FLAG_TOKENS:
            flag = "H" if "h" in low or "↑" in low else ("L" if "l" in low or "↓" in low else flag)
            j += 1
            continue
        if unit is None:
            two = " ".join(after[j:j + 2])
            if j + 1 < len(after) and norm_unit(two):
                unit, j = two, j + 2
                continue
            if norm_unit(tok) and not NUM_RE.match(tok):
                unit, j = tok, j + 1
                continue
        break
    range_text = " ".join(after[j:])
    # multi-line reference cells continue on following lines that carry no new result
    cont = []
    for nl in next_lines:
        nt = _clean_tokens(nl)
        if _split_name(nt) or not nt:
            break
        if re.search(r"(?i)(male|female|borderline|high|optimal|desirable|deficien|insufficien|normal)\s*[:\-]?", nl):
            cont.append(nl)
        else:
            break
    full_range = " ".join([range_text] + cont)
    lo, hi, note = parse_range(full_range, sex)
    return Row(tid, name, value, vtext, unit or "", lo, hi, flag, text, "rule", note)


def looks_like_result(text):
    """A line we couldn't parse but which probably holds a result (number + unit or range)."""
    if SKIP_WORDS.search(text):
        return False
    toks = _clean_tokens(text)
    if not toks or not re.match(r"[A-Za-z%]", toks[0]):
        return False
    has_num = any(NUM_RE.match(t.strip("[]()")) for t in toks[1:])
    has_unit = any(norm_unit(t) and norm_unit(t) != "ratio" for t in toks[1:])
    has_range = bool(re.search(rf"{NUM}\s*(?:-|–|to)\s*{NUM}|[<>]\s*=?\s*{NUM}", text))
    return has_num and (has_unit or has_range)
