"""Test catalogue: canonical names, aliases, units and fallback ranges."""
import json
import re
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).parent / "data" / "catalogue.json"

# Printed unit -> canonical unit token. Keys are lowercased with spaces removed.
_UNIT_MAP = {
    "g/dl": "g/dL", "gm/dl": "g/dL", "gm%": "g/dL", "g%": "g/dL", "gms/dl": "g/dL", "gm/dl.": "g/dL",
    "g/l": "g/L", "gm/l": "g/L",
    "mg/dl": "mg/dL", "mg%": "mg/dL",
    "mg/l": "mg/L",
    "mmol/l": "mmol/L", "mmol/litre": "mmol/L",
    "meq/l": "mEq/L",
    "umol/l": "umol/L", "µmol/l": "umol/L", "μmol/l": "umol/L", "micromol/l": "umol/L",
    "nmol/l": "nmol/L", "pmol/l": "pmol/L",
    "%": "%", "percent": "%",
    "fl": "fL", "femtolitre": "fL", "cu.micron": "fL", "cumicron": "fL",
    "pg": "pg", "picogram": "pg",
    "mm/hr": "mm/hr", "mm/1sthr": "mm/hr", "mm/1sthour": "mm/hr", "mm/h": "mm/hr",
    "u/l": "U/L", "iu/l": "IU/L", "u/l.": "U/L",
    "uiu/ml": "uIU/mL", "µiu/ml": "uIU/mL", "μiu/ml": "uIU/mL", "miu/l": "mIU/L", "microiu/ml": "uIU/mL",
    "ng/dl": "ng/dL", "ng/ml": "ng/mL", "ug/dl": "ug/dL", "µg/dl": "ug/dL", "μg/dl": "ug/dL", "mcg/dl": "ug/dL",
    "pg/ml": "pg/mL", "ug/l": "ug/L", "µg/l": "ug/L", "mcg/l": "ug/L",
    "ml/min/1.73m2": "mL/min/1.73m2", "ml/min/1.73m²": "mL/min/1.73m2", "ml/min/1.73sq.m": "mL/min/1.73m2",
    "ml/min/1.73m^2": "mL/min/1.73m2", "ml/min": "mL/min/1.73m2",
    "ratio": "ratio", "": "ratio",
    # counts
    "10^3/ul": "10^3/uL", "10^3/µl": "10^3/uL", "10³/µl": "10^3/uL", "x10^3/ul": "10^3/uL", "x10³/µl": "10^3/uL",
    "thou/cumm": "10^3/uL", "thou/mm3": "10^3/uL", "thou/µl": "10^3/uL", "thou/ul": "10^3/uL", "k/ul": "10^3/uL",
    "10^9/l": "10^9/L", "x10^9/l": "10^9/L", "10⁹/l": "10^9/L",
    "/cumm": "/uL", "cells/cumm": "/uL", "/ul": "/uL", "/µl": "/uL", "cells/µl": "/uL", "cells/ul": "/uL", "/mm3": "/uL", "/cu.mm": "/uL",
    "lakhs/cumm": "lakh/uL", "lakh/cumm": "lakh/uL", "lakhs/µl": "lakh/uL", "lakh/µl": "lakh/uL", "lakhs/ul": "lakh/uL",
    "10^6/ul": "10^6/uL", "10^6/µl": "10^6/uL", "10⁶/µl": "10^6/uL", "x10^6/ul": "10^6/uL",
    "mill/cumm": "10^6/uL", "million/cumm": "10^6/uL", "millions/cumm": "10^6/uL", "mil/cumm": "10^6/uL", "mill/mm3": "10^6/uL",
    "10^12/l": "10^12/L", "x10^12/l": "10^12/L",
}


def norm_unit(u):
    if u is None:
        return None
    key = re.sub(r"\s+", "", str(u)).lower().replace("³", "3").rstrip(".")
    key = key.replace("cu.mm", "cumm").replace("cu mm", "cumm")
    if key in _UNIT_MAP:
        return _UNIT_MAP[key]
    # common OCR misreads: µ read as p/h/y/u, ^ read as *
    fixed = key.replace("*", "^")
    fixed = re.sub(r"^(10\^?[369])/[phy]l$", r"\1/ul", fixed)
    fixed = re.sub(r"^[hpy]g/dl$", "ug/dl", fixed)
    fixed = re.sub(r"^[hpy]mol/l$", "umol/l", fixed)
    fixed = re.sub(r"^[hpy]iu/ml$", "uiu/ml", fixed)
    fixed = re.sub(r"^/[phy]l$", "/ul", fixed)
    return _UNIT_MAP.get(fixed)


def norm_name(s):
    s = s.lower().replace("haem", "hem")
    s = re.sub(r"[\*:]+", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" .-,")
    return s


@lru_cache()
def load():
    cat = json.loads(DATA.read_text(encoding="utf-8"))
    tests = {t["id"]: t for t in cat["tests"]}
    alias = {}
    for t in cat["tests"]:
        for a in [t["name"], t["id"].replace("_", " "), *t["aliases"]]:
            alias[norm_name(a)] = t["id"]
    return tests, alias


def match_test(name):
    """Map a printed test name to a catalogue id, or None."""
    tests, alias = load()
    n = norm_name(name)
    if n in alias:
        return alias[n]
    # strip trailing bracketed method/abbrev, e.g. "Hemoglobin (Photometry)"
    n2 = re.sub(r"\s*[\(\[].*?[\)\]]\s*", " ", n).strip()
    if n2 in alias:
        return alias[n2]
    # strip leading "serum"/"s."/"plasma"/"blood"
    n3 = re.sub(r"^(serum|s\.|plasma|blood)\s+", "", n2)
    if n3 in alias:
        return alias[n3]
    # bracket content itself may be the abbreviation: "Thyroid Stimulating Hormone (TSH)"
    for inner in re.findall(r"\(([^)]+)\)", n):
        if inner.strip() in alias and len(inner.strip()) > 1:
            return alias[inner.strip()]
    return None


def to_canonical(test_id, value, unit):
    """Convert value in printed unit to the catalogue's canonical unit. Returns (value, ok)."""
    tests, _ = load()
    t = tests[test_id]
    u = norm_unit(unit)
    if u is None and unit:
        return None, False
    if u in (None, "ratio") and t["unit"] == "ratio":
        return value, True
    if u == t["unit"]:
        return value, True
    if u in t["alt_units"]:
        return value * t["alt_units"][u], True
    # equivalent pairs
    eq = {("U/L", "IU/L"), ("IU/L", "U/L"), ("mmol/L", "mEq/L"), ("mEq/L", "mmol/L"), ("uIU/mL", "mIU/L"), ("mIU/L", "uIU/mL")}
    if (u, t["unit"]) in eq:
        return value, True
    if u is None and t["unit"] == "%":
        return value, True
    return None, False


def fallback_range(test_id, sex=None):
    tests, _ = load()
    r = tests[test_id]["range"]
    if sex and sex in r:
        return tuple(r[sex])
    if "any" in r:
        return tuple(r["any"])
    # sex-specific but sex unknown: take the widest
    lows = [v[0] for v in r.values() if v[0] is not None]
    highs = [v[1] for v in r.values() if v[1] is not None]
    return (min(lows) if lows else None, max(highs) if highs else None)
