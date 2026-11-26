"""Turn a PDF (digital or scanned) or an image into text lines, keeping reading order."""
import re
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber


@dataclass
class Line:
    text: str
    page: int
    y: float
    source: str = "pdf"  # "pdf" or "ocr"


@dataclass
class Document:
    lines: list = field(default_factory=list)
    used_ocr: bool = False
    sex: str = None
    age: int = None
    date: str = None

    @property
    def text(self):
        return "\n".join(l.text for l in self.lines)


def _group(words, page_no, source, tol=3.0):
    words = sorted(words, key=lambda w: (round(w["top"]), w["x0"]))
    rows, cur, cur_y = [], [], None
    for w in words:
        if cur_y is None or abs(w["top"] - cur_y) <= tol:
            cur.append(w)
            cur_y = w["top"] if cur_y is None else cur_y
        else:
            rows.append(cur)
            cur, cur_y = [w], w["top"]
    if cur:
        rows.append(cur)
    out = []
    for r in rows:
        r = sorted(r, key=lambda w: w["x0"])
        out.append(Line(" ".join(w["text"] for w in r), page_no, r[0]["top"], source))
    return out


def _deskew(img):
    """Find the small rotation that makes text rows horizontal (projection profile)."""
    import numpy as np
    small = img.copy()
    small.thumbnail((900, 900))
    a = (np.array(small) < 160).astype(np.float32)
    best, best_score = 0.0, -1
    for ang in np.arange(-3, 3.01, 0.1):
        rows = np.array(small.rotate(ang, fillcolor=255).point(lambda p: 255 if p < 160 else 0)).sum(axis=1)
        sc = float(np.var(rows))
        if sc > best_score:
            best, best_score = float(ang), sc
    return img.rotate(best, fillcolor=255, expand=True) if abs(best) >= 0.1 else img


def _ocr_page(img, page_no):
    import pytesseract
    img = _deskew(img.convert("L"))
    d = pytesseract.image_to_data(img, config="--psm 6", output_type=pytesseract.Output.DICT)
    lines = {}
    for i, t in enumerate(d["text"]):
        if not t.strip() or float(d["conf"][i]) < 0:
            continue
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        lines.setdefault(key, []).append((d["left"][i], d["top"][i], t))
    out = []
    for key in sorted(lines, key=lambda k: min(w[1] for w in lines[k])):
        ws = sorted(lines[key])
        out.append(Line(" ".join(w[2] for w in ws), page_no, ws[0][1], "ocr"))
    return out


def read(path):
    path = Path(path)
    doc = Document()
    if path.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
        from PIL import Image
        doc.lines = _ocr_page(Image.open(path).convert("L"), 1)
        doc.used_ocr = True
    else:
        with pdfplumber.open(path) as pdf:
            for i, page in enumerate(pdf.pages, 1):
                words = page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False)
                if len(words) >= 15:
                    doc.lines += _group(words, i, "pdf")
                else:  # scanned page: no usable text layer
                    img = page.to_image(resolution=300).original.convert("L")
                    doc.lines += _ocr_page(img, i)
                    doc.used_ocr = True
    _read_header(doc)
    return doc


def _read_header(doc):
    head = "\n".join(l.text for l in doc.lines[:25])
    m = re.search(r"(\d{1,3})\s*(?:Y|Yrs?|Years?)\b\.?\s*[/,|]?\s*(Male|Female|M|F)\b", head, re.I)
    if m:
        doc.age = int(m.group(1))
        doc.sex = "male" if m.group(2)[0].lower() == "m" else "female"
    else:
        m = re.search(r"(?:Sex|Gender)\s*[:\-]?\s*(Male|Female|M|F)\b", head, re.I)
        if m:
            doc.sex = "male" if m.group(1)[0].lower() == "m" else "female"
        m = re.search(r"Age\s*[:\-]?\s*(\d{1,3})", head, re.I)
        if m:
            doc.age = int(m.group(1))
    m = re.search(r"(?:Collected|Collection|Sample Date|Date)\s*(?:on|Date)?\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{2,4}|\d{1,2}[\s\-][A-Za-z]{3}[\s\-]\d{4})", head, re.I)
    if m:
        doc.date = m.group(1)
