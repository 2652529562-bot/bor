# `slide_plan.json` Quick Reference

Inspect `template_inventory.json` first to use real layout indices/names, placeholder `idx` numbers, and `shape_id` values.

## Top-Level Fields
- `mode`: `"new"` (with optional `template` `.pptx`/`.potx`, or clean 16:9 fallback) or `"edit"` (requires `starting_deck` `.pptx`, optional `keep_slides: [1, 3, ...]`).
- `audience` & `duration_seconds` / `max_seconds` & `max_slides` (or `slide_count`): hard-checked against budget.
- `sources`: `[{"id": "S1", "file": "paper.pdf", "locator": "p.2, Fig. 1", "evidence_kind": "experimental_data"}]`.
- `slides[]`: each slide has `id`, `role`, `layout` (or `slide` in `edit` mode), `title`, `duration_seconds` (or `seconds`), `evidence: ["S1"]`, `notes`.

## Slide Body & Visual Elements
- **Title slide**: `subtitle: "..."` (or `placeholders: [{"idx": 1, ...}]`).
- **Content bullets**: `body_placeholder: 1` + `bullets: [{"lead": "Key point:", "text": "...", "source_ref": "S1"}]` (auto-scaled for CJK & density; `**bold lead:**` supported).
- **Targeted `edit` mode**: `edits: [{"find": "old text", "replace": "new text"}]` (optional `shape_id`, `before`/`after` also accepted; cross-run safe).
- **`elements[]`** (`box_inches: [left, top, width, height]` within `13.333 x 7.5 in`; inherits slide `evidence` if omitted):
  - `chart`: `chart_type` (`column` | `stacked_column` | `bar` | `line` | `scatter`), `categories`, `series: [{"label": "...", "values": [...]}]`, optional `units`, `data_labels`, `number_format`. For `scatter`, use `x_values`/`values` (or `x`/`y`).
  - `table`: `headers: [...]`, `rows: [[...], ...]`, optional `col_widths_inches`.
  - `kpi`: `value`, `title` (or `label`), optional `note` (or `subtitle`).
  - `callout`: `title`, `body` (or `text`).
  - `image`: `file`, optional `caption`.

## Minimal Example
```json
{
  "schema_version": "1.0.0",
  "mode": "new",
  "audience": "interdisciplinary",
  "max_seconds": 300,
  "max_slides": 4,
  "sources": [{"id": "S1", "file": "paper.pdf", "locator": "p.1-2, Table 1", "evidence_kind": "experimental_data"}],
  "slides": [
    {"id": "s1", "role": "title", "layout": "Title Slide", "title": "Main Claim", "subtitle": "5-Min Talk", "seconds": 30, "evidence": ["S1"], "notes": {"guide": "Hook."}},
    {"id": "s2", "role": "main_result", "layout": "Title Only", "title": "Cas12a Boosts SNR 7.8x at 10 fM", "seconds": 120, "evidence": ["S1"],
     "elements": [
       {"id": "c1", "kind": "chart", "chart_type": "column", "box_inches": [0.6, 1.45, 7.0, 4.7], "categories": ["qPCR", "Cas12a"], "series": [{"label": "SNR", "values": [2.4, 18.7]}], "units": "a.u."},
       {"id": "k1", "kind": "kpi", "box_inches": [7.9, 1.5, 4.8, 1.4], "value": "10 fM", "title": "LOD", "note": "4x faster"}
     ],
     "notes": {"guide": "Walk axis first, then KPI.", "questions": ["Stability at 25 C?"]}}
  ]
}
```
