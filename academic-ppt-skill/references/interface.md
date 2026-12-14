# Tool Interface & `slide-plan.json` Schema

All indices (`slide`, `layout`, `clone_slide`) are **1-based** inventory indices from `deck.py inspect`. `placeholder_idx` is the OOXML integer key (e.g. `0` for title, `1` for body). `box` is `[left, top, width, height]` in inches. File paths in `slide-plan.json` resolve relative to the plan file.

## Commands

```bash
python "$SKILL_DIR/scripts/workflow.py" inventory --input /input --out /app/work/inventory.json
python "$SKILL_DIR/scripts/workflow.py" extract /input/paper.pdf --out /app/work/paper-pages.json
python "$SKILL_DIR/scripts/workflow.py" crop-pdf /input/paper.pdf --page 3 --bbox 0.08,0.12,0.92,0.52 --out /app/work/fig3.png --dpi 200
python "$SKILL_DIR/scripts/deck.py" inspect /input/template.pptx --out /app/work/template.json
python "$SKILL_DIR/scripts/run_pipeline.py" --plan /app/output/slide-plan.json --out-dir /app/output --name presentation --case /input/case.json --dpi 120
```

## Top-Level `slide-plan.json`

- `case_id` (string): From `case.json`.
- `mode` (`"build"` or `"edit"`): `"build"` generates/adapts slides from `base`; `"edit"` modifies targeted `slide` indices in `base` while keeping untouched slides/masters/media byte-identical. (`"create"` and `"adapt"` are also accepted as aliases for `"build"`.)
- `base` (string): Path to template or starting `.pptx`.
- `total_slides` (int, optional): Target slide count.
- `slides` (array):
  - For `build`: `id`, `layout` (1-based) or `clone_slide` (1-based), optional `role`, `claim`, `notes`, `ops`.
  - For `edit`: `id`, `slide` (1-based), optional `notes`, `ops`.

## Slide `ops`

| `op` | Required / Key Fields | Behavior |
|---|---|---|
| `text` | `placeholder_idx` (or `shape_id`/`name`), `text` (or `bullets`) | Replaces placeholder text; supports `**bold**` inline runs |
| `replace` | `placeholder_idx` (or `shape_id`/`name`), `before`, `after`, optional `expected`, `strict` | Cross-run phrase replacement preserving surrounding run styles |
| `remove` | `placeholder_idx` (or `shape_id`/`name`) | Removes the matched object |
| `textbox` / `shape` | `box`, `text` or `bullets`, optional `font`, `font_size`, `color`, `fill`, `line`, `geometry`, `align`, `valign`, `auto_fit` | Native text box/card with `<a:normAutofit/>` and `**bold**` parsing |
| `image` | `box`, `path`, optional `source_note`, `alt`, `name` | Embeds PNG/JPEG/GIF/TIFF aspect-preserved |
| `table` | `box`, `rows` (2D list), optional `font_size`, `header_fill`, `stripe_fill`, `font` | Native styled table with `**bold**` support |
| `chart` | `box`, `categories`, `series: [{name, values}]`, optional `chart_type` (`column`\|`bar`\|`line`), `show_values`, `colors`, `number_format`, `source_note` | Native OOXML chart with embedded `.xlsx` workbook |
| `connector` | `points: [x1, y1, x2, y2]`, optional `arrow`, `color`, `width` | Native line/arrow connector |
