# Changelog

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
