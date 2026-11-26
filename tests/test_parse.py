from parakh.catalogue import match_test, norm_unit, to_canonical
from parakh.parse import parse_line, parse_range
from parakh.explain import numbers_ok
from parakh.extract import assess


def test_names():
    assert match_test("Haemoglobin (Hb)") == "hemoglobin"
    assert match_test("SGPT (ALT)") == "alt"
    assert match_test("Total Cholesterol / HDL Ratio") == "chol_hdl_ratio"
    assert match_test("Thyroid Stimulating Hormone (TSH)") == "tsh"
    assert match_test("Absolute Neutrophil Count") is None


def test_units():
    assert norm_unit("gm/dl") == "g/dL"
    assert norm_unit("10^3/µL") == "10^3/uL"
    assert norm_unit("lakhs/cumm") == "lakh/uL"
    assert norm_unit("mm/1st hr") == "mm/hr"
    assert norm_unit("10*6/pL") == "10^6/uL"  # OCR misread of µ
    v, ok = to_canonical("glucose_fasting", 5.5, "mmol/L")
    assert ok and abs(v - 99.1) < 0.1
    v, ok = to_canonical("platelets", 2.5, "lakhs/cumm")
    assert ok and v == 250


def test_ranges():
    assert parse_range("13.0 - 17.0") == (13.0, 17.0, "")
    assert parse_range("< 200")[:2] == (None, 200.0)
    assert parse_range("Up to 40")[:2] == (None, 40.0)
    assert parse_range("Male: > 40 Female: > 50", "female")[:2] == (50.0, None)
    assert parse_range("Male: > 40 Female: > 50", "male")[:2] == (40.0, None)
    assert parse_range("Desirable: < 200 Borderline: 200 - 239 High: >= 240")[:2] == (None, 200.0)


def test_lines():
    r = parse_line("Haemoglobin (Hb) 11.2 L gm/dl 12.0 - 15.0")
    assert (r.test_id, r.value, r.unit, r.ref_low, r.ref_high, r.flag) == ("hemoglobin", 11.2, "gm/dl", 12.0, 15.0, "L")
    r = parse_line("Neutrophils ....................57% (Ref: 40 - 80)")
    assert (r.test_id, r.value, r.unit) == ("neutrophils", 57.0, "%")
    r = parse_line("Hematocrit .............0... 54.4 % [H] (Ref: 39.9 - 49.8)")
    assert r.value == 54.4  # not the stray 0 from the dot leader
    r = parse_line("HDL Cholesterol - Direct 45 mg/dL Male: > 40", "female", ["Female: > 50"])
    assert (r.ref_low, r.ref_high) == (50.0, None)
    assert parse_line("Sample ID: 901710") is None


def test_status():
    r = parse_line("Potassium 6.8 mmol/L 3.5 - 5.1")
    a = assess(r)
    assert a["status"] == "critical high"
    r = parse_line("HbA1c 6.1 % 4.0 - 5.6")
    assert assess(r)["band"] == "prediabetes range"


def test_number_check():
    assert numbers_ok("Your LDL is 160, above 100.", "LDL 160 mg/dL range < 100")[0]
    assert not numbers_ok("Your LDL is 190.", "LDL 160 mg/dL")[0]
