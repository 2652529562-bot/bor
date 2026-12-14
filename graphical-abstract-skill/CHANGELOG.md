# Changelog

## 1.0.0

- Deterministic four-panel graphical-abstract composer (`build_abstract.py`): Sugiyama-style layered layout + barycenter crossing minimization, Okabe-Ito colorblind-safe default with 11 journal palettes.
- Four-element extraction (question/method/result/conclusion) with evidence ledger and `data-source` provenance.
- Pure-lxml editable PPTX export (`export_editable_pptx.py`, zero python-pptx dependency).
- Source-preserving SVG edit (`edit_svg.py`) and recolor (`recolor_svg.py`) without redrawing; `#000000`/`#FFFFFF` protected.
- Build-first, non-blocking pipeline (`run_pipeline.py`): 300 DPI PNG/PDF export + OpenCV pixel audit (graceful skip) + advisory post-build validation.
- End-to-end regression test (`tests/test_graphical_abstract.py`).
