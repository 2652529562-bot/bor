# Graphical Abstract Skill — Submission Notes

## Task

Generate and edit publication-style graphical abstracts (四要素：研究问题/方法/结果/结论) as editable SVG with faithful data-source provenance, delivered as editable SVG/PNG/PDF and native editable `.pptx`.

## What this skill adds over existing tools

Generic drawing libraries (matplotlib / PIL / python-pptx) can compose panels but do not guarantee source-bound scientific relations, colorblind-safe visual channels, or an editable deliverable that keeps text as text. This skill adds:

1. **Deterministic four-panel composition** (`build_abstract.py`): Sugiyama-style layered layout + barycenter crossing minimization; Okabe-Ito colorblind-safe default with 11 journal palettes.
2. **Evidence ledger + scientific-relation grammar**: every panel's claim, relation direction, evidence level, and data-source locator is recorded; `data-source` attributes survive source-preserving SVG edits.
3. **Pure-lxml editable PPTX export** (`export_editable_pptx.py`, zero python-pptx dependency): the abstract is also delivered as a native editable `.pptx` (editable text boxes + high-DPI PNG fallback).
4. **Build-first, non-blocking QA**: 300 DPI PNG/PDF + OpenCV pixel audit (blank/edge-clip, graceful skip) + advisory post-build validation — no hard gates.
5. **Source-preserving edit and recolor** (`edit_svg.py` / `recolor_svg.py`): modify without redrawing, protecting `#000000`/`#FFFFFF` and preserving geometry, fonts, and text.

## Boundary

The skill composes from the extracted four elements and does not invent research content; missing values are recorded as uncertainty rather than fabricated. Pixel QA degrades gracefully when OpenCV is absent, and renderer/font limits are reported in `result.json`.
