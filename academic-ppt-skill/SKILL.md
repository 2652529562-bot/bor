---
name: academic-ppt-generation
description: Generate, adapt, or edit native editable academic PowerPoint (.pptx) presentations from research papers and templates with deterministic OOXML rendering, cropped source figures, speaker notes, and LibreOffice/PNG visual checks.
---

# Academic PPT Generation & Editing

Build an editable, visually verified academic `.pptx` deck that preserves the case's audience, language, slide count, edit scope, template masters/layouts, and `case.json` output contract.

Use the directory containing this file as `SKILL_DIR`. Work under `/app/work` and save final deliverables to `/app/output`.

## 1. Inspect Inputs & Template (Fast Discovery)

1. Read `/input/case.json` (and any `task.md`, `material.json`, or workorder) to extract exact `case_id`, `total_slides`, `duration_seconds`, audience, language, edit scope, and `output_contract`.
2. Run inventory & text/template inspection:
```bash
python "$SKILL_DIR/scripts/workflow.py" inventory --input /input --out /app/work/inventory.json
python "$SKILL_DIR/scripts/workflow.py" extract /input/paper.pdf --out /app/work/paper-pages.json
python "$SKILL_DIR/scripts/deck.py" inspect /input/template.pptx --out /app/work/template.json
```
3. Crop original paper figures directly from PDF pages when raw chart values are absent:
```bash
python "$SKILL_DIR/scripts/workflow.py" crop-pdf /input/paper.pdf --page 3 --bbox 0.08,0.12,0.92,0.52 --out /app/work/fig3.png --dpi 200
```

## 2. Choose Mode (`build` vs. `edit`) & Author `/app/output/slide-plan.json`

| Mode | When to use | Slide selector |
|---|---|---|
| `build` | New deck from paper, or adapting content into a target template | `layout` (1-based layout index) or `clone_slide` (1-based template slide index) |
| `edit` | Scoped local edits to an existing deck (untouched slides/masters/media stay byte-identical) | `slide` (1-based existing slide index) |

Consult [references/interface.md](references/interface.md) for exact JSON fields and `ops` (`text`, `replace`, `remove`, `textbox`, `shape`, `image`, `table`, `chart`, `connector`).

### Academic Slide Craft Rules
- **Action Titles**: Every content slide title states the takeaway as a complete sentence (e.g., *"Variant B raises F1 by +5.0% across both cohorts"*), never a bare label (*"Results"* / *"Methods"*).
- **One Primary Exhibit per Slide**: Pair one chart, table, diagram, or cropped figure on the left (~55–62% width) with 2–3 concise bullets on the right. Keep body text **<= 40–60 words** per slide; put nuance, caveats, and spoken transitions into native `notes`.
- **Rich Text & Auto-Fit**: Use `**bold**` inside `text`, `bullets`, or `table` cells for lead-in cues and focal numbers (`deck.py` converts `**...**` into native OOXML bold runs and enables `<a:normAutofit/>` on textboxes).
- **Faithful Numbers & Attribution**: Never invent data or extrapolate missing values. Use native `chart`/`table` when exact numbers exist; reuse cropped PNGs (`image`) when only bitmaps exist. Include a brief `source_note` or citation in slide notes/footer.
- **Template Fidelity**: Respect slide dimensions (`size_inches` from `deck.py inspect`), masters, layouts, and placeholders (`placeholder_idx`) before adding freeform boxes.

## 3. Build, Render & Visual Review (1-Command Pipeline)

```bash
python "$SKILL_DIR/scripts/run_pipeline.py" --plan /app/output/slide-plan.json --out-dir /app/output --name presentation --case /input/case.json --dpi 120
```

This single command:
1. Deterministically builds `/app/output/presentation.pptx` via `deck.py build`.
2. Exports `/app/output/preview/presentation.pdf` and per-slide PNGs (`slide-*.png`) via LibreOffice + Poppler, plus OpenCV `pixel_qa` (`render-report.json`).
3. Runs advisory OOXML/layout audit (`structure-checks.json`) for bounds, text overflow, shape overlap, and chart-to-XLSX sync.
4. Writes `/app/output/result.json` preserving all `case.json` `output_contract` fields.

### Visual Repair Loop (Max 2 Focused Passes)
Inspect `preview/slide-*.png` and `render-report.json` (`text_probes_missing`, `possible blank slide`, `possible edge clipping`, `possible shape overlap`). If any text clips, overlaps, or overflows, tighten wording or adjust `box` coordinates in `slide-plan.json` and re-run `run_pipeline.py`.

## Multi-Model Module Adaptation
1. **Paper Parsing & Claim Extraction (`workflow.py extract` / `crop-pdf`)**: Long-context reasoning models (e.g., Gemini 2.5 Pro, DeepSeek-R1, Claude Sonnet) extract exact metrics, units, cohorts, and figure bounding boxes.
2. **Slide Planning & Structured OOXML (`slide-plan.json` -> `run_pipeline.py`)**: Fast structured-output models (e.g., DeepSeek-V3, Qwen2.5-Coder, GPT-4o-mini) populate layout placeholders, `**bold**` bullets, native charts/tables, and speaker notes.
3. **Multimodal Visual QA (`preview/slide-*.png` + `render-report.json`)**: Vision-capable models (Gemini Pro Vision, Claude Sonnet Vision, GPT-4o) verify rendered PNGs for clipping, overlap, and readability.
