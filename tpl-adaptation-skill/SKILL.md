---
name: academic-presentation-template-adaptation
description: Adapt academic presentations and research material into a supplied editable PowerPoint template. Use for moving a starting deck to a different real theme, master or page layout, filling native placeholders, fitting source figures without distortion, and validating page-specific evidence, notes and exports.
---

# Academic PowerPoint Template Adaptation

Read the case brief and its actual editable template before deciding how to restructure the presentation. Keep audience, slide count, speaking duration, required content and original output contract in view. In Harbor read `/input/case.json` and task.md, use `/app/work` for intermediate material, and place the requested editable deck, actual previews, evidence and `result.json` in `/app/output`. Inspect the listed environment resources before selecting a builder or renderer.

## Bind content to the template

1. Inventory the target template and starting PPTX separately using `adapter.py inspect`. Note actual canvas dimensions, layouts, master and theme, editable slot IDs, reused footer/logo positions, title and body capacity. Work on a copy. A similar-looking deck satisfies the template only when the target master and layout relationship is real. Choose each page type from the existing native layouts.
2. Build a per-page mapping. For each page record its claim, audience purpose, layout, evidence IDs, speaking time and actual presenter text. Compare with the starting deck and cover required editable text, figures, labels, notes and any editable tables or charts. Transfer unchanged statements from the starting XML slots when adapting format. Make any intentional change explicit in the plan and change record. Read source files for claim, numerical values, units, comparison group, uncertainty, panel label and citation location. A page-level reference should include the relevant figure, table or passage, and keep a necessary caveat visible.
3. Use [the template workbench](references/template.md) to apply the plan and reopen it for verification. With the helper, shared target master, layout and theme bytes stay intact. Fit a source PNG proportionally inside its assigned box. For native charts, tables, placeholders with complex editable content, or inline styles required by the case, use the available application or PPTX authoring library to preserve that content. Record explicit fallbacks for missing layouts, deleted objects or broken assets. Reflow inside the template, split only when slide count permits, and shorten only where scientific meaning and scope remain intact.

## Render and verify the deliverable

- Verify the actual emitted slide count, layout connections, master registration, theme, presenter notes, editable slots and evidence links. Compare the same input source version and checked contents with the starting deck. Track real changes, unresolved ambiguities and the actual outputs. A correct package check is one part of delivery.
- Export the final file through an available office renderer. Rasterize all PDF pages at the review size and inspect them. Check typeface substitutions and clipped text, figures and axes, footers, figure references, page order and slide-level claims against the editable deck. Compare PDF page count and canvas proportion to the actual saved PPTX. Preserve the export command, version, output hashes and any fault. Use native workbook or slide charts only where the required editability can be confirmed.
- Populate `result.json` from the case's original `case_id` and `output_contract`, preserving keys and types. Reference existing editable files, the actual exports, source locators and known limits. If a renderer or font is unavailable, retain usable output and report what the missing dependency prevented. Save a valid partial promptly when source, template or evaluation constraints prevent a complete delivery.

## 1-Command Build-First Pipeline & Tooling

```bash
# 1. Extract paper PDF & crop original bitmap figures when needed:
python3 "$SKILL_DIR/scripts/intake.py" extract /input/paper.pdf --work-dir /app/work
python3 "$SKILL_DIR/scripts/intake.py" crop /input/paper.pdf --page 3 --bbox 0.08,0.12,0.92,0.52 --out /app/work/fig3.png

# 2. Inspect target template and starting deck slots:
python3 "$SKILL_DIR/scripts/adapter.py" inspect /input/template.pptx --audit /app/work/template.json
python3 "$SKILL_DIR/scripts/adapter.py" inspect /input/starting.pptx --audit /app/work/starting.json

# 3. Run 1-command Build-First non-blocking pipeline (adapt -> LibreOffice/Poppler/OpenCV render_and_audit -> verify -> result.json):
python3 "$SKILL_DIR/scripts/run_pipeline.py" --plan /app/work/plan.json --out-dir /app/output --case /input/case.json --dpi 120
```

- Missing `notesMaster` in the target template is handled automatically by `deck.note_master()` without blocking adaptation.
- Inspect `/app/output/preview/contact_sheet.png` and `/app/output/render-audit.json` (`shape_overlaps`, `clipped`, `pixel_qa`, `pdf_fonts`, `masters_used`, `title_top_spread_in`) before finalizing.

## Multi-Model Module Adaptation

1. **Paper Extraction & Evidence Anchoring (`intake.py`)**: Use long-context reasoning models (e.g., Gemini 2.5 Pro, Claude Sonnet, DeepSeek-R1) to extract exact quotes, units, figure locators, and crop bounding boxes.
2. **Template Slot Binding & Plan Authoring (`adapter.py` / `run_pipeline.py`)**: Use low-hallucination structured instruction models (e.g., DeepSeek-V3, Qwen2.5-Coder, GPT-4o-mini) to map `from_placeholder`/`from_shape_id` and `layout` slots from `template.json` without altering master/layout/theme bytes.
3. **Batch Consistency & Visual Audit (`render_and_audit.py` + `contact_sheet.png`)**: Use multimodal vision models (Gemini Pro Vision, Claude Sonnet Vision, GPT-4o) alongside OpenCV `pixel_qa` and OOXML geometry checks to eliminate overlap, clipping, and font substitution.
