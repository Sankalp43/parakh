# Parakh

**Your blood test report, explained on your own computer.**

Parakh (परख, "to examine") reads a lab report PDF or a photo of one. It pulls out every value, flags what is out of range, explains it in plain English or Hindi, lists questions to ask your doctor, answers questions about the report, and tracks results over time. Everything runs offline, with a 3B-parameter model on an ordinary laptop CPU. Your health data never leaves the machine.

![Parakh reading a report](docs/screenshot.png)

> Parakh explains what a report says. It is not a diagnosis and not a medical device. All test reports in this repo are synthetic.

## Why

Lab reports are written for doctors. Most people get a PDF on WhatsApp, see a few numbers in bold, and either panic or ignore them until the next appointment. Pasting the report into a cloud chatbot works, but a blood report is about the most private document a person has. Plenty of people won't upload it anywhere, and they shouldn't have to.

So the real question is whether a small model running locally can do this job *reliably*. A wrong number or a wrong "this means…" in a health explanation is worse than no explanation.

## What I found about small models

I tried three small models (Gemma-3-1B, Qwen2.5-1.5B, Llama-3.2-3B, all 4-bit) on a 2-core CPU.

1. **Reading the whole report is unreliable.** Asked to return every result as JSON, the 1B model's first answer was `{"results": []}`. Even after a better prompt with an example, the 1–1.5B models found only 44–63% of the tests and took about 2 minutes per report.
2. **They never say "I don't know".** When I gave a model a line that wasn't any test on the list (an absolute neutrophil count, mean platelet volume, OCR garbage) and offered "none" as an option, it picked a real test anyway: 40–41 times out of 41, for every model. "Absolute Neutrophil Count 3808 /µL" became *neutrophils* (a % test) or *WBC*.
3. **Fluent isn't the same as right.** Gemma-1B's explanations passed every surface check but were wrong in meaning about a third of the time. One said high potassium meant "your cholesterol is high". In Hindi it said low TSH means an *under*active thyroid, which is the opposite. Llama-3B got 1 of 44 English explanations slightly wrong, but about 5 of 44 Hindi ones.

## How Parakh works

So the design rule is: **the model never produces a number, and every piece of model output is checked by code before anyone sees it.**

```
PDF / photo
   │
   ├─ text layer (pdfplumber)   or   OCR with deskew (Tesseract)
   ▼
Rule parser ── name, value, unit, H/L flag, reference range
   │            (sex-specific ranges, banded ranges like "Desirable < 200 / Borderline 200-239")
   │   unknown name?
   ▼
Fuzzy shortlist of 5 tests  ──►  model picks one or "none"  (grammar-constrained)
   │
   ▼
Checks on the pick: printed name agrees with the test · unit converts to the test's unit ·
                    printed range looks like the test's range · value is plausible
   │                 fail → "Couldn't read" list, never a guess
   ▼
Status from the report's own range (general adult range only as fallback) · bands · critical values
   │
   ▼
Explanations: model writes one sentence per finding; code checks each one
   (names the right test · says high/low correctly · no new numbers · no false reassurance · no doses)
   → failed sentence is swapped for the hand-written note
Doctor questions: rules.   Q&A: model, answers containing numbers not in the report are dropped.
Hindi: hand-written notes (the 3B model wasn't accurate enough in Hindi).
```

## Results

36 synthetic reports (860 values) in five layouts: plain tables, Indian-style units (`/cumm`, `lakhs/cumm`, `gm/dl`), dotted-leader text, banded and sex-specific lipid ranges, and SI units. Six of them are degraded into noisy, tilted phone-style scans. Measured on a 2-core CPU with 7 GB RAM.

**Same 13 reports (356 values), all methods**

| Method | Tests found | Values right | Flag right | Wrong test | Invented numbers | Time / report |
|---|---|---|---|---|---|---|
| Ask the model to read the whole report: Gemma-3-1B | 44% | 42% | 40% | 0 | 1 | 117 s |
| Ask the model to read the whole report: Qwen2.5-1.5B | 63% | 61% | 56% | 0 | 1 | 116 s |
| Parakh, rules only (no model) | 94% | 93% | 93% | 0 | 0 | 0.6 s |
| Parakh with Gemma-3-1B | 95% | 94% | 94% | 0 | 0 | 6.5 s |
| Parakh with Llama-3.2-3B (default) | 94% | 94% | 94% | 0 | 0 | 9.6 s |

**All 36 reports (860 values)**

| Method | Tests found | Values right | Flag right | Wrong test | Invented numbers | Time / report | Peak RAM |
|---|---|---|---|---|---|---|---|
| Parakh, rules only (no model) | 97% | 96% | 97% | 0 | 0 | 0.4 s | 0.2 GB |
| Parakh with Gemma-3-1B | 98% | 97% | 97% | 0 | 0 | 4.4 s | 1.5 GB |
| Parakh with Qwen2.5-1.5B | 98% | 97% | 97% | 0 | 0 | 4.0 s | 1.5 GB |
| Parakh with Llama-3.2-3B (default) | 98% | 97% | 97% | 0 | 0 | 6.5 s | 3.0 GB |

**Leftover lines the rules couldn't name (49 lines; 41 of them are not a listed test)**

| Model | Said "none" when it should | Wrong picks | Wrong picks stopped by the checks |
|---|---|---|---|
| Gemma-3-1B | 0 of 41 | 41 | 41 of 41 |
| Qwen2.5-1.5B | 0 of 41 | 41 | 41 of 41 |
| Llama-3.2-3B | 1 of 41 | 40 | 40 of 40 |

Notes:
- Every wrong value in the Parakh rows (7 of 860) came from OCR on a scan, and **all 7 were shown with a "check this against your report" warning**.
- Extraction times above don't include the explanations. With Llama-3B on 2 cores, the checked explanations take another 13–70 s depending on how many results are out of range. The result cards show up before that.
- Explanation quality was judged by reading every sentence. On 6 reports (44 out-of-range findings), Llama-3B English had 1 minor slip (it merged two triglyceride facts), and its checks replaced 2 sentences. Gemma-1B had about 1 in 3 wrong in meaning, which is why it isn't the default.
- Loading llama.cpp models with `use_mmap=False` cut the 3B model's memory from 4.4 GB to 2.8 GB at the same speed. With mmap on, the mapped file and llama.cpp's repacked copy of the weights both stay resident.

## Quick start

Needs Python 3.10+, plus Tesseract and Poppler for scanned reports.

```bash
# Ubuntu / Debian
sudo apt install tesseract-ocr poppler-utils
# macOS
brew install tesseract poppler

git clone https://github.com/Sankalp43/parakh.git
cd parakh
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m parakh.cli download          # one time, ~2 GB (Llama-3.2-3B, 4-bit)
python -m parakh.cli app               # opens http://127.0.0.1:7860
```

After the one-time download, nothing needs the internet. The UI uses system fonts and has Gradio analytics turned off.

On a machine with less memory, use `python -m parakh.cli download gemma-3-1b` and set `PARAKH_MODEL=google_gemma-3-1b-it-Q4_K_M.gguf`. Extraction is just as accurate with it. Its explanations get replaced by the hand-written notes more often.

Command line:

```bash
python -m parakh.cli read eval/reports/synth_018.pdf            # explain a report
python -m parakh.cli read my_report.pdf --hindi --save          # Hindi, save to local history
python -m parakh.cli read my_report.pdf --no-model              # rules and notes only, no model
python -m parakh.cli read my_report.pdf --json                  # raw extraction
```

| Hindi | History | Ask about your report |
|---|---|---|
| ![](docs/hindi.png) | ![](docs/history.png) | ![](docs/ask.png) |

## Reproduce the evaluation

```bash
python -m parakh.synth                       # regenerate the 36 synthetic reports + ground truth
python -m eval.run_eval --mode rules
python -m eval.run_eval --mode pipeline --model Llama-3.2-3B-Instruct-Q4_K_M.gguf
python -m eval.run_eval --mode llm_only --model google_gemma-3-1b-it-Q4_K_M.gguf --subset "$(cat eval/subset.txt)"
python -m eval.check_picks --model Llama-3.2-3B-Instruct-Q4_K_M.gguf
python eval/make_table.py
python -m pytest -q tests
```

The model-only baseline runs on a 13-report subset (2 per layout plus 3 scans), because it takes up to 4 minutes per report.

**Real reports.** The test set is synthetic on purpose, so no patient data goes into a public repo. To check Parakh on your own reports, run `python -m parakh.cli read your_report.pdf` and compare with the printed report. Keep real reports in `my_reports/`, which is git-ignored.

## Layout

```
parakh/
  ingest.py      PDF text layer or OCR (with deskew) into lines
  parse.py       rule parser: names, values, units, flags, ranges
  extract.py     two-pass extraction, shortlist + model pick, checks, status
  explain.py     cards, doctor questions, checked explanations, Q&A
  store.py       local SQLite history and trends
  llm.py         llama.cpp wrapper (CPU, offline)
  app.py         Gradio UI
  cli.py         command line
  synth.py       synthetic report generator (every page marked SYNTHETIC)
  data/catalogue.json   57 tests: aliases, units, conversions, ranges, notes (English + Hindi)
eval/            scoring, runners, synthetic reports, results
tests/           unit tests
```

## Reference ranges and notes

Parakh always uses the range printed on your report, because labs differ. The fallback ranges in `catalogue.json` are general adult ranges, used only when a report prints none. Bands follow common guidelines: ADA for fasting glucose and HbA1c, NCEP ATP III for lipids, KDIGO for eGFR, and Endocrine Society cut-offs for vitamin D. The notes are written to explain, not diagnose, and a clinician should review them before anyone relies on them.

## Limits

- Tested only on synthetic reports. Real layouts are messier than five templates.
- OCR struggles with dotted-leader layouts on poor scans. One such scan lost about half its rows. They go to the "Couldn't read" list rather than being guessed.
- Covers 57 common tests (CBC, sugar, lipids, liver, kidney, thyroid, vitamins, iron, CRP). Anything else is listed as unread.
- Values printed as "< 0.5" aren't interpreted yet.
- The Q&A answers are number-checked, but not sentence-checked like the explanations.

## License

MIT
