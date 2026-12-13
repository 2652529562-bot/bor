# Changelog

## 3.0.0 — 2026-12-13

- Added one-command `run_pipeline.py` (build-first: SVG build → PNG/PDF export → post-build advisory QA).
- Added editable PPTX export (`export_editable_pptx.py` / `--pptx`) with automatic high-DPI PNG slide fallback when python-pptx or SVG vector features are unavailable.
- Added 11 journal palettes (`references/palettes.json` + `palette-guide.md`) injectable via `--palette <1-11|id>` or the result.json `palette` field.
- Added SVG recoloring (`recolor_svg.py`).
- Added evidence ledger & visual-system guidance (`references/evidence-and-content.md`, `references/visual-system.md`): values anchored to denominator/unit/time-window/contrast-direction/uncertainty.
- Added regression test suite (`tests/test_graphical_abstract.py`).

## 1.0.0

- Deterministic single-page graphical-abstract composer (`build_abstract.py`): Sugiyama layered layout + panel grid, Okabe-Ito colorblind-safe encoding, full `data-source` traceability, CJK fallback, canvas auto-fit.
- `validate_abstract.py` (advisory), `extract_sources.py`, `export_diagram.py` (SVG→PNG/PDF), `edit_svg.py`, `svg_inventory.py`, `inspect_env.py`.
