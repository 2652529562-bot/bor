# Graphical Abstract Skill — Submission Notes

## Task

Generate and edit publication-style graphical abstracts from scientific material (research question → method → result → conclusion), delivered as editable SVG with source provenance, plus editable PNG/PDF and native editable `.pptx`.

## What it does

- **Deterministic composition** (`build_abstract.py`): four-panel layout with typed entities/relationships, Okabe-Ito colorblind-safe encoding, and 11 journal palettes.
- **Evidence ledger**: every panel claim, relation direction, evidence level, and data-source locator is recorded; `data-source` attributes survive source-preserving edits.
- **Editable PPTX export** (`export_editable_pptx.py`): pure lxml + zipfile OOXML, zero python-pptx dependency.
- **Build-first QA** (`run_pipeline.py`): 300 DPI PNG/PDF + OpenCV pixel audit (graceful skip) + advisory post-build validation.
- **Source-preserving edit/recolor** (`edit_svg.py` / `recolor_svg.py`): modify without redrawing.

## Boundary

The skill composes from the extracted four elements and does not invent research content; missing values are recorded as uncertainty. Pixel QA degrades gracefully when OpenCV is absent.
