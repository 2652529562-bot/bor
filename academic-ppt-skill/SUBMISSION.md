# Academic PPT Generation & Editing — Submission Notes

## Task

Generate, adapt, or edit native editable academic PowerPoint decks from research papers and supplied templates, preserving audience, language, slide count, edit scope, and template masters/layouts.

## What this skill adds over existing tools

Existing PPTX libraries (python-pptx) can generate slides but do not reliably preserve a target template's master/layout/theme bytes, keep untouched slides byte-identical during scoped edits, or bind native charts to embedded editable workbooks. This skill adds:

1. **Deterministic OOXML engine** (`deck.py`, pure lxml) that builds native `.pptx` parts directly, so masters, layouts, and themes stay intact and text remains editable (never flattened to paths).
2. **2-mode workflow** — `build` (new deck / template adaptation via `clone_slide`) and `edit` (surgical local edits leaving all other slide/media parts byte-identical).
3. **Native editable objects** — data-bound column/bar/line charts with embedded `.xlsx`, styled tables, `**bold**` runs, autofit textboxes, cropped source figures, connectors, and speaker notes.
4. **Render + visual audit** — LibreOffice PDF + per-slide PNGs + OpenCV pixel QA + OOXML structural audit (bounds/overflow/overlap/chart-xlsx sync).
5. **Reproducible self-check** — `selfcheck.py` (16/16) covering exact slide count, byte preservation, deterministic repeat, and local-edit isolation.

## Boundary

Complex native charts/tables/styles may require an installed Office application; the skill records an explicit fallback rather than flattening content. Renderer/font unavailability is reported in `result.json` without discarding usable output. Scientific correctness still depends on the source paper and the authored `slide-plan.json`.
