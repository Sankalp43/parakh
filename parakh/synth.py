"""Generate SYNTHETIC lab reports in several layouts, with ground truth, for testing.

Every page carries a 'SYNTHETIC TEST REPORT' banner. The lab names are invented.
"""
import json
import random
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.fonts import addMapping

from .catalogue import load

_F = "/usr/share/fonts/truetype/dejavu/"
pdfmetrics.registerFont(TTFont("DV", _F + "DejaVuSans.ttf"))
pdfmetrics.registerFont(TTFont("DV-B", _F + "DejaVuSans-Bold.ttf"))
addMapping("DV", 0, 0, "DV"); addMapping("DV", 1, 0, "DV-B"); addMapping("DV", 0, 1, "DV"); addMapping("DV", 1, 1, "DV-B")

PANELS = {
    "CBC": ["hemoglobin", "rbc_count", "hematocrit", "mcv", "mch", "mchc", "rdw", "wbc", "neutrophils",
            "lymphocytes", "monocytes", "eosinophils", "basophils", "platelets", "esr"],
    "SUGAR": ["glucose_fasting", "glucose_pp", "hba1c"],
    "LIPID": ["total_cholesterol", "triglycerides", "hdl", "ldl", "vldl", "non_hdl", "chol_hdl_ratio"],
    "LFT": ["bilirubin_total", "bilirubin_direct", "bilirubin_indirect", "ast", "alt", "alp", "ggt",
            "total_protein", "albumin", "globulin", "ag_ratio"],
    "KFT": ["urea", "bun", "creatinine", "uric_acid", "sodium", "potassium", "chloride", "calcium", "egfr"],
    "THYROID": ["t3_total", "t4_total", "tsh"],
    "VIT": ["vitamin_d", "vitamin_b12", "iron", "ferritin", "tibc", "transferrin_saturation", "crp"],
}
PANEL_TITLE = {"CBC": "COMPLETE BLOOD COUNT (CBC)", "SUGAR": "DIABETES PANEL", "LIPID": "LIPID PROFILE",
               "LFT": "LIVER FUNCTION TEST (LFT)", "KFT": "KIDNEY FUNCTION TEST (KFT)",
               "THYROID": "THYROID PROFILE (TOTAL)", "VIT": "VITAMINS, IRON & INFLAMMATION"}

# Printed names per style: (plain, fancy). Fancy names include methods/abbrevs.
NAMES = {
    "hemoglobin": ["Hemoglobin", "Haemoglobin (Hb)"], "rbc_count": ["RBC Count", "Total RBC Count"],
    "hematocrit": ["Hematocrit", "Packed Cell Volume (PCV)"], "mcv": ["MCV", "Mean Corpuscular Volume (MCV)"],
    "mch": ["MCH", "Mean Corpuscular Hemoglobin (MCH)"], "mchc": ["MCHC", "Mean Corpuscular Hb Concentration"],
    "rdw": ["RDW", "RDW-CV"], "wbc": ["WBC Count", "Total Leucocyte Count (TLC)"],
    "neutrophils": ["Neutrophils", "Neutrophils"], "lymphocytes": ["Lymphocytes", "Lymphocytes"],
    "monocytes": ["Monocytes", "Monocytes"], "eosinophils": ["Eosinophils", "Eosinophils"],
    "basophils": ["Basophils", "Basophils"], "platelets": ["Platelet Count", "Platelet Count (PLT)"],
    "esr": ["ESR", "ESR (Westergren)"], "glucose_fasting": ["Glucose Fasting", "Fasting Plasma Glucose"],
    "glucose_pp": ["Glucose PP", "Post Prandial Blood Sugar"], "hba1c": ["HbA1c", "Glycated Hemoglobin (HbA1c)"],
    "total_cholesterol": ["Total Cholesterol", "Cholesterol, Total"], "triglycerides": ["Triglycerides", "Serum Triglycerides"],
    "hdl": ["HDL Cholesterol", "HDL Cholesterol - Direct"], "ldl": ["LDL Cholesterol", "LDL Cholesterol (Calculated)"],
    "vldl": ["VLDL Cholesterol", "VLDL (Calculated)"], "non_hdl": ["Non-HDL Cholesterol", "Non HDL Cholesterol"],
    "chol_hdl_ratio": ["Chol/HDL Ratio", "Total Cholesterol / HDL Ratio"],
    "bilirubin_total": ["Bilirubin Total", "Serum Bilirubin Total"], "bilirubin_direct": ["Bilirubin Direct", "Bilirubin - Direct"],
    "bilirubin_indirect": ["Bilirubin Indirect", "Bilirubin - Indirect"], "ast": ["SGOT (AST)", "Aspartate Aminotransferase (AST)"],
    "alt": ["SGPT (ALT)", "Alanine Aminotransferase (ALT)"], "alp": ["Alkaline Phosphatase", "Alkaline Phosphatase (ALP)"],
    "ggt": ["GGT", "Gamma Glutamyl Transferase"], "total_protein": ["Total Protein", "Serum Total Protein"],
    "albumin": ["Albumin", "Serum Albumin"], "globulin": ["Globulin", "Globulin"], "ag_ratio": ["A/G Ratio", "Albumin/Globulin Ratio"],
    "urea": ["Urea", "Blood Urea"], "bun": ["BUN", "Blood Urea Nitrogen (BUN)"], "creatinine": ["Creatinine", "Serum Creatinine"],
    "uric_acid": ["Uric Acid", "Serum Uric Acid"], "sodium": ["Sodium", "Sodium (Na+)"], "potassium": ["Potassium", "Potassium (K+)"],
    "chloride": ["Chloride", "Chloride (Cl-)"], "calcium": ["Calcium", "Serum Calcium"], "egfr": ["eGFR", "eGFR (CKD-EPI)"],
    "t3_total": ["T3 Total", "Triiodothyronine (T3)"], "t4_total": ["T4 Total", "Thyroxine (T4)"],
    "tsh": ["TSH", "TSH - Ultrasensitive"], "vitamin_d": ["Vitamin D (25-OH)", "25-OH Vitamin D Total"],
    "vitamin_b12": ["Vitamin B12", "Vitamin B12 (Cyanocobalamin)"], "iron": ["Serum Iron", "Iron"],
    "ferritin": ["Ferritin", "Serum Ferritin"], "tibc": ["TIBC", "Total Iron Binding Capacity"],
    "transferrin_saturation": ["Transferrin Saturation", "% Transferrin Saturation"], "crp": ["CRP", "C-Reactive Protein (CRP)"],
}

DECIMALS = {"hemoglobin": 1, "rbc_count": 2, "hematocrit": 1, "mcv": 1, "mch": 1, "mchc": 1, "rdw": 1, "wbc": 2,
            "neutrophils": 0, "lymphocytes": 0, "monocytes": 0, "eosinophils": 0, "basophils": 0, "platelets": 0,
            "esr": 0, "glucose_fasting": 0, "glucose_pp": 0, "hba1c": 1, "total_cholesterol": 0, "triglycerides": 0,
            "hdl": 0, "ldl": 0, "vldl": 0, "non_hdl": 0, "chol_hdl_ratio": 1, "bilirubin_total": 2,
            "bilirubin_direct": 2, "bilirubin_indirect": 2, "ast": 0, "alt": 0, "alp": 0, "ggt": 0,
            "total_protein": 1, "albumin": 1, "globulin": 1, "ag_ratio": 2, "urea": 0, "bun": 1, "creatinine": 2,
            "uric_acid": 1, "sodium": 0, "potassium": 1, "chloride": 0, "calcium": 1, "egfr": 0, "t3_total": 0,
            "t4_total": 1, "tsh": 2, "vitamin_d": 1, "vitamin_b12": 0, "iron": 0, "ferritin": 0, "tibc": 0,
            "transferrin_saturation": 0, "crp": 1}

# Units printed per style. Value is (printed_unit, factor printed = canonical / factor's inverse)
# We store: printed_value = canonical_value * mult
STYLE_UNITS = {
    "conventional": {"g/dL": ("g/dL", 1), "10^6/uL": ("10^6/µL", 1), "10^3/uL": ("10^3/µL", 1), "%": ("%", 1),
                     "fL": ("fL", 1), "pg": ("pg", 1), "mm/hr": ("mm/hr", 1), "mg/dL": ("mg/dL", 1), "U/L": ("U/L", 1),
                     "mmol/L": ("mmol/L", 1), "uIU/mL": ("µIU/mL", 1), "ng/dL": ("ng/dL", 1), "ug/dL": ("µg/dL", 1),
                     "pg/mL": ("pg/mL", 1), "ng/mL": ("ng/mL", 1), "mg/L": ("mg/L", 1), "ratio": ("", 1),
                     "mL/min/1.73m2": ("mL/min/1.73m²", 1)},
    "indian": {"g/dL": ("gm/dl", 1), "10^6/uL": ("mill/cumm", 1), "10^3/uL": ("/cumm", 1000), "%": ("%", 1),
               "fL": ("fl", 1), "pg": ("pg", 1), "mm/hr": ("mm/1st hr", 1), "mg/dL": ("mg/dl", 1), "U/L": ("IU/L", 1),
               "mmol/L": ("mEq/L", 1), "uIU/mL": ("uIU/ml", 1), "ng/dL": ("ng/dl", 1), "ug/dL": ("ug/dl", 1),
               "pg/mL": ("pg/ml", 1), "ng/mL": ("ng/ml", 1), "mg/L": ("mg/L", 1), "ratio": ("Ratio", 1),
               "mL/min/1.73m2": ("ml/min/1.73m2", 1)},
}
# SI overrides per test: (unit, multiplier from canonical)
SI = {"hemoglobin": ("g/L", 10), "glucose_fasting": ("mmol/L", 1 / 18.016), "glucose_pp": ("mmol/L", 1 / 18.016),
      "total_cholesterol": ("mmol/L", 1 / 38.67), "ldl": ("mmol/L", 1 / 38.67), "hdl": ("mmol/L", 1 / 38.67),
      "vldl": ("mmol/L", 1 / 38.67), "non_hdl": ("mmol/L", 1 / 38.67), "triglycerides": ("mmol/L", 1 / 88.57),
      "creatinine": ("µmol/L", 88.42), "urea": ("mmol/L", 1 / 6.006), "uric_acid": ("µmol/L", 59.48),
      "bilirubin_total": ("µmol/L", 17.1), "bilirubin_direct": ("µmol/L", 17.1), "bilirubin_indirect": ("µmol/L", 17.1),
      "calcium": ("mmol/L", 1 / 4.008), "wbc": ("10^9/L", 1), "platelets": ("10^9/L", 1),
      "vitamin_d": ("nmol/L", 2.496), "vitamin_b12": ("pmol/L", 0.738), "t3_total": ("nmol/L", 1 / 65.1),
      "t4_total": ("nmol/L", 12.87), "total_protein": ("g/L", 10), "albumin": ("g/L", 10), "globulin": ("g/L", 10),
      "iron": ("µmol/L", 1 / 5.585), "tibc": ("µmol/L", 1 / 5.585)}
SI_DEC = {"g/L": 0, "mmol/L": 2, "µmol/L": 0, "nmol/L": 1, "pmol/L": 0, "10^9/L": 1}

BANNER = "SYNTHETIC TEST REPORT - generated for software testing. Not a real patient, not a real lab."


def _fmt(v, d):
    return f"{v:.{d}f}" if d > 0 else f"{round(v):d}"


def _sample(rng, test, sex, p_abn):
    lo, hi = _range(test, sex)
    lo_s = lo if lo is not None else (hi * 0.45)
    hi_s = hi if hi is not None else (lo * 1.8)
    r = rng.random()
    if r < p_abn / 2 and lo is not None:
        v = lo_s - (lo_s * rng.uniform(0.08, 0.35))
    elif r < p_abn:
        v = hi_s + (hi_s - lo_s) * rng.uniform(0.15, 0.9)
    else:
        v = rng.uniform(lo_s + 0.1 * (hi_s - lo_s), hi_s - 0.1 * (hi_s - lo_s))
    return max(v, 0.01)


def _range(test, sex):
    r = test["range"]
    return tuple(r.get(sex, r.get("any", next(iter(r.values())))))


def make_report(rng, idx, layout, out_dir):
    tests, _ = load()
    sex = rng.choice(["male", "female"])
    age = rng.randint(19, 78)
    panels = rng.sample(list(PANELS), rng.randint(2, 4))
    if layout == "lipid_bands" and "LIPID" not in panels:
        panels[0] = "LIPID"
    unit_style = {"L1": "conventional", "L2": "indian", "L3": "indian", "lipid_bands": "conventional", "SI": "SI"}[layout]
    fancy = layout in ("L2", "lipid_bands")
    lab_jitter = rng.uniform(-0.04, 0.04)  # labs print slightly different ranges

    rows, truth = [], []
    for p in panels:
        rows.append(("__section__", PANEL_TITLE[p]))
        for tid in PANELS[p]:
            t = tests[tid]
            val = _sample(rng, t, sex, p_abn=0.3)
            dec = DECIMALS[tid]
            lo, hi = _range(t, sex)
            lo_p = None if lo is None else lo * (1 + lab_jitter)
            hi_p = None if hi is None else hi * (1 + lab_jitter)
            if unit_style == "SI" and tid in SI:
                unit, mult = SI[tid]
                dec = SI_DEC.get(unit, 1)
            else:
                st = STYLE_UNITS["conventional" if unit_style == "SI" else unit_style]
                unit, mult = st[t["unit"]]
                if tid == "platelets" and unit_style == "indian":
                    unit, mult, dec = "lakhs/cumm", 0.01, 2
                if mult == 1000:
                    dec = 0
            pv = float(_fmt(val * mult, dec))
            plo = None if lo_p is None else float(_fmt(lo_p * mult, dec if dec else 0))
            phi = None if hi_p is None else float(_fmt(hi_p * mult, dec if dec else 0))
            if layout == "lipid_bands" and tid in ("total_cholesterol", "ldl", "triglycerides", "hdl"):
                plo, phi = {"total_cholesterol": (None, 200.0), "ldl": (None, 100.0), "triglycerides": (None, 150.0),
                            "hdl": (40.0 if sex == "male" else 50.0, None)}[tid]
            flag = ""
            if plo is not None and pv < plo:
                flag = "L"
            if phi is not None and pv > phi:
                flag = "H"
            name = NAMES[tid][1 if fancy else 0]
            rows.append((name, _fmt(val * mult, dec), unit, plo, phi, flag, tid, dec))
            truth.append({"test_id": tid, "printed_name": name, "value": pv, "unit": unit,
                          "ref_low": plo, "ref_high": phi, "flag": flag})
        if p == "CBC":  # distractors not in the catalogue
            rows.append(("Absolute Neutrophil Count", _fmt(rng.uniform(2000, 7000), 0),
                         "/cumm" if unit_style == "indian" else "/µL", 2000.0, 7000.0, "", None, 0))
            rows.append(("Mean Platelet Volume (MPV)", _fmt(rng.uniform(7.5, 11.5), 1), "fL", 7.5, 11.5, "", None, 1))
    meta = {"id": f"synth_{idx:03d}", "layout": layout, "sex": sex, "age": age,
            "date": f"2026-{rng.randint(1, 11):02d}-{rng.randint(1, 28):02d}"}
    path = Path(out_dir) / f"{meta['id']}.pdf"
    _render(path, layout, rows, meta, rng)
    return path, {"meta": meta, "results": truth}


def _rng_text(lo, hi, dec):
    f = lambda x: _fmt(x, dec)
    if lo is None:
        return f"< {f(hi)}"
    if hi is None:
        return f"> {f(lo)}"
    return f"{f(lo)} - {f(hi)}"


def _render(path, layout, rows, meta, rng):
    ss = getSampleStyleSheet()
    for k in ("Normal", "Title"):
        ss[k].fontName = "DV-B" if k == "Title" else "DV"
    small = ParagraphStyle("s", parent=ss["Normal"], fontName="DV", fontSize=8, leading=10)
    cell = ParagraphStyle("c", parent=ss["Normal"], fontName="DV", fontSize=8.5, leading=10.5)
    lab = {"L1": "Riverbend Pathology Lab", "L2": "NovaCare Diagnostics", "L3": "Shanti Clinical Laboratory",
           "lipid_bands": "Meridian Health Labs", "SI": "Northgate Medical Laboratory"}[layout]
    story = [Paragraph(f"<b>{lab}</b> <font size=7>(fictional)</font>", ss["Title"]),
             Paragraph(f"<font color='red'><b>{BANNER}</b></font>", small), Spacer(1, 4)]
    pid = f"{rng.randint(100000, 999999)}"
    info = [["Patient Name:", f"Test Subject {meta['id'][-3:]}", "Sample ID:", pid],
            ["Age / Sex:", f"{meta['age']} Y / {meta['sex'].title()}", "Collected:", meta["date"] + " 08:12"],
            ["Ref. By:", "Self", "Reported:", meta["date"] + " 17:40"]]
    it = Table(info, colWidths=[28 * mm, 60 * mm, 25 * mm, 50 * mm])
    it.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "DV"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]))
    story += [it, Spacer(1, 6)]

    if layout == "L3":  # dotted-leader text lines, no table
        for r in rows:
            if r[0] == "__section__":
                story += [Spacer(1, 4), Paragraph(f"<b><u>{r[1]}</u></b>", cell)]
                continue
            name, v, unit, lo, hi, flag, tid, dec = r
            fl = f" <b>[{flag}]</b>" if flag else ""
            story.append(Paragraph(f"{name} {'.' * max(4, 34 - len(name))} <b>{v}</b> {unit}{fl} "
                                   f"&nbsp;&nbsp;(Ref: {_rng_text(lo, hi, dec)})", cell))
    else:
        if layout == "L2":
            header = ["Investigation", "Observed Value", "Unit", "Biological Ref. Interval"]
        elif layout == "SI":
            header = ["Test", "Result", "Flag", "Units", "Reference"]
        else:
            header = ["Test Name", "Result", "Unit", "Reference Range", "Method"]
        data, styles = [header], []
        for r in rows:
            if r[0] == "__section__":
                data.append([r[1]] + [""] * (len(header) - 1))
                styles += [("SPAN", (0, len(data) - 1), (-1, len(data) - 1)),
                           ("BACKGROUND", (0, len(data) - 1), (-1, len(data) - 1), colors.HexColor("#e8eef5")),
                           ("FONTNAME", (0, len(data) - 1), (-1, len(data) - 1), "DV-B")]
                continue
            name, v, unit, lo, hi, flag, tid, dec = r
            rtext = _rng_text(lo, hi, dec)
            if layout == "lipid_bands" and tid in ("total_cholesterol", "ldl", "triglycerides", "hdl"):
                rtext = {"total_cholesterol": "Desirable: < 200<br/>Borderline: 200 - 239<br/>High: >= 240",
                         "ldl": "Optimal: < 100<br/>Near optimal: 100 - 129<br/>Borderline: 130 - 159<br/>High: 160 - 189<br/>Very high: >= 190",
                         "triglycerides": "Normal: < 150<br/>Borderline: 150 - 199<br/>High: 200 - 499<br/>Very high: >= 500",
                         "hdl": "Male: > 40<br/>Female: > 50"}[tid]
            if layout == "L2":
                data.append([name, Paragraph(f"<b>{v}</b> {flag}", cell), unit, Paragraph(rtext, cell)])
            elif layout == "SI":
                data.append([name, v, flag, unit, Paragraph(rtext, cell)])
            else:
                method = rng.choice(["Photometry", "Calculated", "Impedance", "CLIA", "Enzymatic", "-"])
                vv = Paragraph(f"<b>{v}</b>" if flag else v, cell)
                data.append([Paragraph(name, cell), vv, unit, Paragraph(rtext, cell), method])
        widths = {"L2": [62, 32, 26, 52], "SI": [60, 24, 12, 26, 50]}.get(layout, [55, 22, 24, 48, 24])
        tb = Table(data, colWidths=[w * mm for w in widths], repeatRows=1)
        tb.setStyle(TableStyle([("FONTNAME", (0, 0), (-1, -1), "DV"), ("FONTSIZE", (0, 0), (-1, -1), 8.5), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LINEBELOW", (0, 0), (-1, 0), 0.8, colors.black),
                                ("FONTNAME", (0, 0), (-1, 0), "DV-B"),
                                ("BOTTOMPADDING", (0, 0), (-1, -1), 2), ("TOPPADDING", (0, 0), (-1, -1), 2)] + styles))
        story.append(tb)
    story += [Spacer(1, 8), Paragraph("Interpretation must be done by a registered medical practitioner. "
                                      "Results relate only to the sample tested.", small),
              Paragraph("*** End of Report ***", small)]

    def banner(canvas, doc):
        canvas.saveState()
        canvas.setFont("DV", 7)
        canvas.setFillColor(colors.red)
        canvas.drawString(15 * mm, 8 * mm, BANNER + f"   Page {doc.page}")
        canvas.restoreState()

    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                      topMargin=12 * mm, bottomMargin=15 * mm).build(story, onFirstPage=banner, onLaterPages=banner)


def make_scanned(src_pdf, dst_pdf, rng):
    """Turn a digital PDF into a noisy image-only PDF, like a phone scan."""
    from pdf2image import convert_from_path
    from PIL import ImageFilter, Image
    import numpy as np
    pages = convert_from_path(str(src_pdf), dpi=170)
    out = []
    for im in pages:
        im = im.convert("L").rotate(rng.uniform(-1.2, 1.2), expand=True, fillcolor=255)
        arr = np.array(im).astype(np.float32)
        arr = arr * rng.uniform(0.85, 0.95) + rng.uniform(5, 20) + np.random.default_rng(rng.randint(0, 9999)).normal(0, 9, arr.shape)
        im = Image.fromarray(arr.clip(0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(0.6))
        out.append(im.convert("RGB"))
    out[0].save(str(dst_pdf), save_all=True, append_images=out[1:], resolution=170)


def build_set(out_dir="eval/reports", n_per_layout=6, seed=7):
    rng = random.Random(seed)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    truth, idx = {}, 0
    for layout in ["L1", "L2", "L3", "lipid_bands", "SI"]:
        for _ in range(n_per_layout):
            p, gt = make_report(rng, idx, layout, out)
            truth[p.name] = gt
            idx += 1
    # scanned copies of a few digital ones
    for name in list(truth)[::5][:6]:
        sid = name.replace(".pdf", "_scan.pdf")
        make_scanned(out / name, out / sid, rng)
        gt = json.loads(json.dumps(truth[name]))
        gt["meta"]["layout"] += "+scan"
        gt["meta"]["id"] += "_scan"
        truth[sid] = gt
    (out / "ground_truth.json").write_text(json.dumps(truth, indent=1))
    return truth


if __name__ == "__main__":
    t = build_set()
    print(len(t), "reports,", sum(len(v["results"]) for v in t.values()), "values")
