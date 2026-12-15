# Changelog

## 8.0.0

- Out-of-canvas rejection: every added figure/textbox/table/chart is validated against the actual template canvas (`validate_box_on_canvas`) and rejected instead of silently clipped.
- OCR fallback: `intake.py` renders scanned pages via `pdftoppm`, runs Tesseract with detected `eng`/`chi_sim` packs, and records per-page `text_origin`, `ocr_attempted_pages`, `ocr_applied_pages`, and `needs_ocr_pages`.
- Honest partial status: a `WARN` render verdict, missing PDF/contact sheet, or unreadable OCR pages now yield `partial` (exit code 3) instead of `completed`.
- Graceful audit failure: an unparseable PPTX produces a `FAIL` `render-audit.json` instead of a Python traceback.
- Re-applied the v7 robustness fixes (missing figure skip, orphaned slide-part removal, relaxed self-test verdict assertion) that had regressed on the pre-fix base.
- SKILL.md now instructs inspecting every slide PNG, not just the contact sheet, and never inferring a visual pass from a zero exit code.

## 7.0.0

- Restructured into a one-command build-first pipeline (`run_pipeline.py`): inspect → adapt → render → audit → unified `result.json`.
- Zero `python-pptx` / `PyMuPDF` dependency: pure `lxml` + `zipfile` OOXML engine (`deck.py`) with byte-preserving master/layout/theme fidelity (SHA-256 verified).
- Page-level evidence mapping (`sources` + `evidence_map`) and `change_records` / `uncertainty` in `result.json`, preserving `case.json` contract keys.
- `adapter.py` plan normalization: field aliases (`source_deck`, `box`/`rect`, `col`, `speaker_notes`, `items`, `find`/`replace`, etc.).
- Rich text `**bold**` → native OOXML bold runs with CJK East-Asian font fallback and CJK-aware auto-fit.
- Native theme-inheriting textboxes, tables, and 6 chart types.
- Render + audit: LibreOffice/pdftoppm → PDF/PNG + contact sheet; OOXML geometry, OpenCV pixel QA (graceful skip), pdftotext/pdffonts checks.
- Robustness: missing figure assets are skipped with warnings (not fatal); orphaned template slide parts are removed.

## 1.0.0 (v4)

- Earlier python-pptx-based adaptation workflow (superseded).
