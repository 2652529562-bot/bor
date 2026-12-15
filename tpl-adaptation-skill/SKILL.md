---
name: academic-presentation-template-adaptation
description: Adapt academic presentations and research material into a supplied editable PowerPoint (.pptx/.potx) template while preserving real slide masters, layouts, theme bytes, native placeholders, figures, charts, tables, and speaker notes.
---

# Academic PowerPoint Template Adaptation

Adapt research papers or starting decks into the supplied editable template (`.pptx` or `.potx`). Preserve the case-defined audience, language, and slide count; preserve shared master/layout/theme bytes and native placeholders; retain figures, charts, tables, and speaker notes where applicable. The engine uses `lxml` + `zipfile` and does not require `python-pptx`.

Use the directory containing this file as `SKILL_DIR`. Work under `/app/work` and place final deliverables in `/app/output`.

## 1. Inspect Template, Starting Deck & Paper

```bash
python3 "$SKILL_DIR/scripts/adapter.py" inspect /input/template.pptx --audit /app/work/template.json
python3 "$SKILL_DIR/scripts/adapter.py" inspect /input/starting.pptx --audit /app/work/starting.json
python3 "$SKILL_DIR/scripts/intake.py" extract /input/paper.pdf --work-dir /app/work
python3 "$SKILL_DIR/scripts/intake.py" crop /input/paper.pdf --page 3 --bbox 0.08,0.12,0.92,0.52 --out /app/work/fig3.png
```

Check the intake manifest for `ocr_applied_pages` and `needs_ocr_pages`. Tesseract OCR is a fallback, not a guarantee of accurate transcription: inspect OCR-derived figure labels, values, units, and captions against the rendered source page before using them. Any page still listed in `needs_ocr_pages` is incomplete and must not be treated as fully read.

Use the template's `size_in`, `layouts` (1-based `index`, `part`, `safe_content_box_in`, placeholder `idx`), and `slides` (`position`, `shape_id`, `placeholder`) as the source of truth for layout selection and placement. If adapting an existing deck, inspect it too; retain every page that must remain unchanged by reusing its `source_slide` rather than rebuilding it from scratch.

## 2. Author Compact `plan.json` & Run 1-Command Pipeline

Consult [references/template.md](references/template.md) for the exact `plan.json` schema and supported aliases. Map each slide using either:
- **`layout_index`** (1-based) or **`layout`** (`"ppt/slideLayouts/slideLayoutN.xml"`): instantiates a clean slide from that template layout, preserving all native placeholders (including footer/date/slide number).
- **`source_slide`** (1-based): clones an existing slide in the target template (supports multiple reuses and `replacements` for cross-run `find`/`replace`).
- Optional **`from_slide`** (1-based in `starting_deck`): transfers text via `from_placeholder`/`from_shape_id` and speaker `notes` automatically.

### Academic Craft & Template Discipline
- **Action Titles**: Title every content slide with a takeaway sentence (*"Variant B raises efficiency to 92.6%"*), not a bare topic label.
- **Rich Text & CJK Auto-Fit**: Use `**bold**` inside placeholder `paragraphs`, `textboxes` (`bullets`), or `tables` for focal cues (`deck.py` converts `**...**` into native OOXML bold runs while keeping template fonts/colors, injects CJK East Asian font fallbacks, and computes CJK-aware `<a:normAutofit fontScale="..."/>`).
- **Theme Inheritance & Clean Layout**: New `textboxes`, `tables`, and `charts` (`column`, `bar`, `line`, `stacked_column`, `stacked_bar`, `scatter`) inherit template theme colors/fonts by default. Fill native placeholders (`title`/`subtitle`/`body` shorthands or `text`) before adding `textboxes`; fit source `figures` proportionally inside `box_in`; move detailed nuance into speaker `notes`.

```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" --plan /app/work/plan.json --out-dir /app/output --case /input/case.json --dpi 120
```

This command builds `/app/output/adapted.pptx` (auto-injecting `notesMaster` if missing and converting `.potx` to `.pptx` content type), attempts PDF/PNG rendering and audits, and writes `result.json` with source, evidence-map, change-record, and uncertainty fields. A `WARN`, missing PDF/PNG/contact sheet, or skipped visual audit is **partial**, not a full pass. Check `result.json`, `render-audit.json`, and `template-fidelity.json`; never infer successful visual verification from a zero exit code alone.

## 3. Visual QA & Focused Repair

Inspect `/app/output/preview/contact_sheet.png` and every `preview/slide-*.png`, not just the contact sheet. Review `/app/output/render-audit.json` (`geometry_checks`, `pixel_qa`, `pdf_page_text_chars`, `pdf_fonts`, `masters_used`). Fix clipping, overlap, unreadable density, or layout mismatch in `plan.json` and rerun `run_pipeline.py` (max 2 repair passes). Every added figure/textbox/table/chart must fit within the actual slide canvas; out-of-canvas coordinates are rejected. If rendering is unavailable, report the deck as partial and do not claim visual QA.
