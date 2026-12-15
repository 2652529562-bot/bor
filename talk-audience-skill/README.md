# Paper to Academic Presentation — behavior-contract edition

The Agent-facing `SKILL.md` is intentionally a short behavior contract: five artifact-visible behaviors, a minimum reliable tool path, and a delivery contract. Detailed engineering instructions have been moved to `references/operating_manual.md` and are consulted only when needed.

The key evaluation target is not whether scripts ran, but whether the final PPTX, evidence map, and speaker notes visibly differ from a base Agent run in source truth, claim–evidence design, evidence classification, audience/time fit, and rendered quality. See `tests/BEHAVIORAL_ACCEPTANCE.md` for a paired 64-request / 16k-token evaluation protocol.

---

# `paper-to-ppt-forge` — Audience- & Duration-Adapted Academic Presentation Skill

`paper-to-ppt-forge` converts scientific papers, tables and figures—or adapts an existing PPTX/POTX—into an audience- and time-budgeted, editable academic presentation. Its deliverable is a complete talk package: native PPTX, source/evidence map, timed speaker notes with evidence-grounded Q&A, rendered PDF/PNGs, and an honest verification report.

## Architecture

```text
Paper / tables / figures / existing deck / template
  │
  ├─ paper_intake.py inspect ──► SHA-256 inventory, page text, caption anchors,
  │                              extracted images, table profiles, template inventory
  ├─ paper_intake.py crop ─────► high-DPI PDF region crop + provenance receipt
  ├─ paper_intake.py scaffold ─► starter plan + unclassified page/figure/table sources
  ├─ figure_grounding.py ──────► BM25 + body-mention shortlist of real source figures
  │
  ├─ Agent scientific review ──► evidence ledger + audience/time narrative + Q&A
  │
  ├─ build_deck.py build ──────► editable PPTX + slide_evidence_map.json + speaker_notes.md
  ├─ render_and_audit.py ──────► PDF + slide PNGs + contact sheet + pixel/text/contrast QA
  └─ run_pipeline.py ──────────► result.json + contract/status assembly
```

The PowerPoint engine is a self-contained OOXML implementation (`scripts/ooxml_compat.py`) built on `lxml`, `zipfile` and Pillow. It does **not** import `python-pptx`. PDF extraction/rendering uses PyMuPDF when available; Poppler (`pdftotext`, `pdftoppm`, `pdfinfo`) provides a fallback path. `.xlsx/.xlsm` profiling uses `openpyxl` without requiring Pandas.

## Core capabilities

1. **Audience × duration adaptation** — four audience profiles and 5/10/15/25-minute talk profiles, bilingual speaking-rate estimates, density warnings and a time-budgeted narrative scaffold.
2. **Evidence-first intake** — page-indexed PDF text, Tesseract OCR when available, figure/table caption anchors, embedded image extraction, exact PDF crops, CSV/TSV/XLSX profiles, SHA-256 hashes and PPTX/POTX layout/master inventory.
3. **Figure grounding** — deterministic BM25 ranking over captions and body-text mentions, with explicit figure-number boosts; the Agent must visually judge candidates and may reject all.
4. **Native editable PPTX** — clean 16:9 fallback, template/master/theme preservation, native charts (`column`, `stacked_column`, `bar`, `stacked_bar`, `line`, `scatter`), tables, images, callouts and KPIs.
5. **Resilient edit mode** — `keep_slides`/`delete_slides`, reordering, cross-run find/replace, append slides, original notes preserved when omitted, and untouched-slide XML verification.
6. **Speaker notes + Q&A** — timed delivery guide, figure-reading sequence, transitions, caveats, and `notes.qa_pairs` with evidence-linked answers.
7. **No-blind-PASS audit** — final PPTX SHA-256 bound to the evidence map, PDF page/canvas parity, per-slide PNG pixel metrics, rendered text survival checks, low-contrast/white-on-white checks when PyMuPDF is available, geometry overlap/clipping checks, font inventory and contact sheet.
8. **Honest pipeline status** — `completed`, `completed_with_warnings`, `partial` or `failed`; unavailable checks are surfaced rather than silently passed.

## Install and run

Python 3.10+ is recommended. Install the declared Python dependencies:

```bash
python -m pip install -r requirements.txt
```

For full local rendering, install LibreOffice Impress and Poppler utilities (`pdftotext`, `pdftoppm`, `pdfinfo`). Tesseract is optional for OCR of scanned pages. On Windows, Microsoft PowerPoint COM may be available when `pywin32` and PowerPoint are installed; it is not available in this Linux validation environment.

```bash
python scripts/paper_intake.py inspect --input-dir /input --work-dir /app/work
# Optional draft only; replace its generic narrative with source-grounded claims.
python scripts/paper_intake.py scaffold --work-dir /app/work --out /app/work/slide_plan.json
# Agent reads the sources, classifies evidence, completes narrative and Q&A in slide_plan.json.
python scripts/figure_grounding.py rank --intake /app/work/intake_report.json --plan /app/work/slide_plan.json --out /app/work/figure_candidates.json --top-k 5
python scripts/run_pipeline.py \
  --plan /app/work/slide_plan.json \
  --out-dir /app/output \
  --work-dir /app/work \
  --case /input/case.json \
  --dpi 150
# Actually open the PDF/contact sheet and every slide PNG, complete preview/visual_review.md,
# then record the hash-bound inspection attestation:
python scripts/record_visual_review.py --out-dir /app/output
```

`case.json` is optional. If missing, defaults are used and the intake warning is retained. The scaffold deliberately labels extracted source records `unclassified`; the Agent must inspect and classify them before using them to support scientific claims.

## Dependencies and fallback boundaries

| Component | Status | Role |
|---|---|---|
| `lxml`, `Pillow` | Required | OOXML editing, image handling and pixel checks |
| `PyMuPDF` | Required by default; fallback exists | PDF text, figure extraction, crop and text-color contrast audit |
| `openpyxl` | Required | `.xlsx/.xlsm` profiling |
| `pdftotext`, `pdftoppm`, `pdfinfo` | External recommended tools | Independent PDF text extraction, raster rendering and page metadata |
| LibreOffice Impress | External recommended renderer | PPTX → PDF export on Linux |
| Tesseract | Optional | OCR for scanned/image-only PDFs |
| `pandas` + `xlrd` | Optional | Legacy `.xls` parsing only |
| `python-pptx`, NumPy, OpenCV | Not required | No runtime import in the main pipeline |

If PyMuPDF is blocked but Poppler is present, pixel and text-survival checks still run; PDF text-color contrast cannot be checked and the result is downgraded to `completed_with_warnings`. If no renderer is available, the PPTX may still be produced, but the run is `partial` and is not a complete visual verification.

## Verification

See [`tests/REDTEAM_REPORT.md`](tests/REDTEAM_REPORT.md) for the current validation record. It explicitly separates completed synthetic engineering checks from incomplete red-team execution and unverified Agent-level quality effects. The package is a release candidate, not a claim of release-complete verification.


```bash
# Existing synthetic regression suite (useful regression signal, not final proof)
python scripts/self_test.py

# Independent destructive release suite (does not use self_test as its proof)
python tests/release_redteam.py /path/to/extracted/skill /tmp/release-artifacts

# Additional upstream adversarial suite (optional auxiliary signal)
python tests/zero_trust_redteam.py
```

The red-team suite is designed to exercise:

- Anti-mock dependency stripping (`pptx`, `fitz`, `pandas`, `cv2`, `numpy` stubs that raise `ImportError`).
- Long Chinese titles, dense bullets, common aliases, mixed JPG/PNG, chart variants and negative percentages.
- Edit-mode deletion/reordering, cross-run replacement, omitted element IDs, append slides and preservation of original notes.
- Blank/scanned PDFs, missing `case.json`, invalid boxes/arguments, overlaps and low-contrast text.
- Final PDF text extraction with `pdftotext`, per-slide pixel metrics, PNG existence and evidence-map hash integrity.

Run the suite from an extracted copy of the final ZIP. A test result from a working directory is not a substitute for testing the final archive.

## Evaluation alignment

The Skill is designed around the supplied 100-point rubric:

| Dimension | Weight | Main evidence |
|---|---:|---|
| Actual effect | 40 | Claim/evidence correctness, full talk loop, page mapping, notes, Q&A and export verification |
| Usage gain | 25 | Paired same-input/same-audience/same-duration baseline comparison, editing time and repair counts |
| Innovation gain | 15 | Audience adaptation, source-bound figure selection, Q&A rehearsal and template-safe edit workflow |
| Reliability | 10 | One-command run, repeatability, fallbacks and explicit errors/warnings |
| Ecosystem contribution | 10 | Reusable plan schema, examples, templates, documentation and independent test suite |

Do not claim a measured quality/efficiency gain until a fair baseline Agent run has been performed with the same source, audience, duration and evaluation rubric. The synthetic regression suite proves engineering behavior, not scientific accuracy on an unseen paper.

## Repository map

| Path | Role |
|---|---|
| `SKILL.md` | Agent workflow, evidence rules and model/tool routing |
| `scripts/paper_intake.py` | Input scanner, PDF/table extraction, cropper and template inventory |
| `scripts/figure_grounding.py` | BM25 + body-mention figure candidate ranking (candidate retrieval only) |
| `scripts/build_deck.py` | Native PPTX builder/editor, notes, pacing and evidence map |
| `scripts/ooxml_compat.py` | Pure OOXML subset implementation |
| `scripts/render_and_audit.py` | Office export, PDF/PNG rendering and independent audit |
| `scripts/run_pipeline.py` | One-command orchestration and result contract/status |
| `scripts/record_visual_review.py` | Hash-bound rendered-slide inspection attestation; not automated correctness proof |
| `references/audience_profiles.json` | Audience, duration and evidence-kind profiles |
| `references/slide_plan_guide.md` | Plan schema, aliases, charts and Q&A format |
| `references/engineering_references.md` | GitHub projects reviewed, adopted patterns and licensing boundaries |
| `examples/` | Synthetic paper, template generator and sample plan |
| `tests/` | Independent red-team tests and boundary matrix |
| `tests/REDTEAM_REPORT.md` | Latest observed environment, tested cases and objective limitations |
| `SUBMISSION.md` | Contest-oriented work description and honest verification boundary |
