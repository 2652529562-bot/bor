# Changelog

## 1.0.0 — 2026-12-14

- Added **pure-lxml editable PPTX export** (`export_editable_pptx.py`, zero python-pptx dependency): editable text-box slides and high-DPI PNG fallback, so the graphical abstract can be delivered as a native editable `.pptx`.
- Build-first, non-blocking pipeline: deterministic abstract composition → 300 DPI PNG/PDF → OpenCV pixel audit (graceful skip) → advisory post-build validation, with no hard gates.
- Journal palette library (11 palettes, `references/palettes.json`) with Okabe-Ito colorblind-safe default; data-source provenance retained through source-preserving SVG edits.
- Four-element extraction (question/method/result/conclusion) with evidence ledger and scientific-relation grammar.
- Source-preserving edit (`edit_svg.py`) and recolor (`recolor_svg.py`) without redrawing; `#000000`/`#FFFFFF` protected.
- End-to-end regression test (`tests/test_graphical_abstract.py`): four-panel pipeline, pixel QA (skip when OpenCV absent), source-preserving edit, and build-first on missing source_ref.
