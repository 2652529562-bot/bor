---
name: academic-presentation-template-adaptation
description: Adapt academic presentations and research material into a supplied editable PowerPoint (.pptx/.potx) template while preserving real slide masters, layouts, theme bytes, native placeholders, figures, charts, tables, and speaker notes.
---

# Academic PowerPoint Template Adaptation

Adapt research papers or starting decks into the supplied editable template, preserving the exact audience, language, slide count, master/layout/theme bytes, and `case.json` output contract.

Use the directory containing this file as `SKILL_DIR`. Work under `/app/work` and place final deliverables in `/app/output`.

## 1. Inspect Template, Starting Deck & Paper

```bash
python3 "$SKILL_DIR/scripts/adapter.py" inspect /input/template.pptx --audit /app/work/template.json
python3 "$SKILL_DIR/scripts/adapter.py" inspect /input/starting.pptx --audit /app/work/starting.json
python3 "$SKILL_DIR/scripts/intake.py" extract /input/paper.pdf --work-dir /app/work
python3 "$SKILL_DIR/scripts/intake.py" crop /input/paper.pdf --page 3 --bbox 0.08,0.12,0.92,0.52 --out /app/work/fig3.png
```

Note the template's `size_in`, `layouts` (1-based `index`, `part`, placeholder `idx`), and `slides` (`position`, `shape_id`, `placeholder`).

## 2. Author Compact `plan.json` & Run 1-Command Pipeline

Consult [references/template.md](references/template.md) for the exact `plan.json` schema. Map each slide using either:
- **`layout_index`** (1-based) or **`layout`** (`"ppt/slideLayouts/slideLayoutN.xml"`): instantiates a clean slide from that template layout, preserving all native placeholders (including footer/date/slide number).
- **`source_slide`** (1-based): clones an existing slide in the target template (useful when reusing a styled template page).
- Optional **`from_slide`** (1-based in `starting_deck`): transfers text via `from_placeholder`/`from_shape_id` and speaker `notes` automatically.

### Academic Craft & Template Discipline
- **Action Titles**: Title every content slide with a takeaway sentence (*"Variant B raises efficiency to 92.6%"*), not a bare topic label.
- **Rich Text & Auto-Fit**: Use `**bold**` inside placeholder `paragraphs`, `textboxes` (`bullets`), or `tables` for focal cues (`deck.py` converts `**...**` into native OOXML bold runs while keeping template fonts/colors, and enables `<a:normAutofit/>` on textboxes).
- **Clean Layout**: Fill native placeholders before adding `textboxes`; fit source `figures` (`PNG`/`JPEG`) proportionally inside `box_in`; use native `tables` and `charts` (`column`/`bar`/`line`) when exact values exist; move detailed nuance into speaker `notes`.

```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" --plan /app/work/plan.json --out-dir /app/output --case /input/case.json --dpi 120
```

This single command builds `/app/output/adapted.pptx` (auto-injecting `notesMaster` if missing), renders PDF/PNGs + `preview/contact_sheet.png`, runs OpenCV/OOXML audits (`render-audit.json`, `template-fidelity.json`), and writes `result.json` preserving all `case.json` contract keys.

## 3. Visual QA & Focused Repair

Inspect `/app/output/preview/contact_sheet.png`, `preview/slide-*.png`, and `/app/output/render-audit.json` (`overlaps`, `clipped`, `pixel_qa`, `pdf_fonts`, `masters_used`, `title_top_spread_in`). Fix any clipping, overlap, or layout mismatch in `plan.json` and re-run `run_pipeline.py` (max 2 repair passes).

## Multi-Model Module Adaptation
1. **Paper & Figure Extraction (`intake.py`)**: Long-context reasoning models (Gemini 2.5 Pro, DeepSeek-R1, Claude Sonnet) extract key claims, numbers, and figure crop boxes.
2. **Template Slot Binding (`plan.json` -> `run_pipeline.py`)**: Fast structured-output models (DeepSeek-V3, Qwen2.5-Coder, GPT-4o-mini) map `layout_index`/`source_slide`, placeholders, `**bold**` bullets, tables/charts, and notes.
3. **Batch Visual Consistency Audit (`contact_sheet.png` + `render-audit.json`)**: Vision models (Gemini Pro Vision, Claude Sonnet Vision, GPT-4o) verify alignment, font consistency, and zero overlap.
