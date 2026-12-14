# Academic PowerPoint Template Adaptation — Submission Notes

## Task

Adapt research papers or starting decks into a supplied editable PowerPoint template while preserving the exact audience, language, slide count, master/layout/theme bytes, and `case.json` output contract.

## What this skill adds over existing tools

Existing PPTX libraries (python-pptx) can copy slides but do not reliably preserve a target template's master/layout/theme relationship or keep untouched parts byte-identical. This skill adds:

1. **Real template inheritance** — instantiate slides from the template's own native layouts (`layout_index` / `layout`) or clone existing template slides (`source_slide`), so shared master/layout/theme bytes stay intact.
2. **Deterministic OOXML engine** (`deck.py`, pure lxml, no python-pptx runtime dependency) — `**bold**` runs, autofit textboxes, native tables/charts, proportional figure placement, and automatic `notesMaster` injection.
3. **Source-to-placeholder transfer** — `from_slide`/`from_placeholder`/`from_shape_id` move unchanged text and notes into the target without redrawing.
4. **Render + fidelity audit** — LibreOffice PDF/PNG previews, contact sheet, OpenCV pixel QA, and lxml-based geometry checks (overlap, clipping, masters used, title-top spread) plus `template-fidelity.json`.
5. **Reproducible self-check** — `self_test.py` covers byte preservation, notes injection, blank-placeholder graceful skip, and PDF/PNG export.

## Boundary

Complex native charts/tables/styles may require an installed Office application; the skill records an explicit fallback rather than flattening content. Renderer/font unavailability is reported in `result.json` without discarding usable output.
