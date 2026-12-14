# Changelog

## 1.0.0 — 2026-12-14

- Simplified rewrite (v4): 2-mode workflow (`build` / `edit`) replacing the previous 3-mode + evidence-ledger structure.
- `build` covers new-deck generation and template adaptation (`layout` or `clone_slide` selectors); `edit` performs surgical local edits leaving untouched slides, masters, and media byte-identical.
- Deterministic OOXML engine (`deck.py`): native editable charts with embedded `.xlsx` workbooks, styled tables, `**bold**` → OOXML runs, `<a:normAutofit/>` textboxes, cropped source figures, connectors, and native speaker notes.
- Template fidelity: original master/layout/theme bytes preserved; placeholders resolved by OOXML `placeholder_idx`.
- 1-command build-first pipeline (`run_pipeline.py`): build → LibreOffice/Poppler PDF+PNG preview → OpenCV pixel QA → advisory OOXML/layout audit → contract-preserving `result.json`.
- End-to-end self-check (`selfcheck.py`): 16/16 covering exact slide count, notes, chart/workbook sync, editable table, byte preservation, PDF/PNG export, deterministic repeat, local-edit isolation, and cross-run style retention.
