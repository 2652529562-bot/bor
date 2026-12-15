# Template Adaptation Workbench & `plan.json` Schema (`v8`)

Requires Python 3.10+, `lxml`, and `Pillow`. LibreOffice + Poppler (`pdftoppm`, `pdftotext`) are required for full visual rendering/audit; Tesseract with `eng` and/or `chi_sim` is optional for OCR fallback. **Zero `python-pptx` dependency.** If OCR or rendering is unavailable, the pipeline must expose the remaining uncertainty rather than treating the input as fully inspected. Works on macro-free `.pptx` or `.potx` templates and auto-injects `notesMaster` if absent.

## `plan.json` Top-Level Fields

- `template` (string, required): Path to target `.pptx`/`.potx` template.
- `starting_deck` (string, optional; aliases: `source_deck`, `input_deck`): Path to existing `.pptx` being adapted into `template`.
- `slides` (array, required): Ordered list of target slides.

## Slide Object Fields

- `id` (string, optional): Slide identifier.
- **Target container** (choose one; defaults to layout 1):
  - `layout_index` (int, 1-based) or `layout` (string, e.g. `"ppt/slideLayouts/slideLayout2.xml"`): instantiates from template layout, preserving all native placeholders.
  - `source_slide` (int, 1-based): reuses/clones a slide from `template` (supports multiple reuses with relationship cloning, reordering, and omission).
- `clear_placeholders` (bool or list of `idx`, optional): clears leftover sample text on cloned `source_slide` placeholders.
- `from_slide` (int, optional, 1-based): Source slide in `starting_deck` for automatic `notes` and `from_placeholder`/`from_shape_id` text transfer.
- `title`, `subtitle`, `body` (string or list of strings, optional): Semantic shorthands automatically bound to the layout's `title`/`ctrTitle`, `subTitle`, and `body`/`obj` placeholders.
- `replacements` (array of `{find, replace}`, optional; or slide-level `find` + `replace`): Cross-run find-and-replace preserving the first matched run's formatting.
- `notes` (string, optional; alias: `speaker_notes`): Speaker notes (overrides transferred notes if provided).
- `text` (array, optional): Placeholder/shape updates:
  - Target selector: `placeholder` (int `idx`) or `shape_id` (int).
  - Content: `paragraphs` (aliases: `text`, `content`, `body`; string or list of strings, supports `**bold**`) OR `from_placeholder` / `from_shape_id` (int, copies from `from_slide`).
- `figures` (array, optional): `[{id, source (aliases: path, image), box_in (aliases: box, rect): [x,y,w,h], alt}]` (supports PNG/JPEG/GIF/TIFF, aspect-preserved).
- `textboxes` (array, optional): `[{box_in: [x,y,w,h], text or bullets (aliases: items, points, lines): [...], font_size, fill, line, color, align, auto_fit}]` (supports `#RRGGBB` or `RRGGBB`, `**bold**`, theme color/font inheritance, and CJK-aware `<a:normAutofit/>`).
- `tables` (array, optional): `[{box_in: [x,y,w,h], headers (optional): [...], rows: [[...]], font_size, header_fill, stripe_fill}]`.
- `charts` (array, optional): `[{box_in: [x,y,w,h], chart_type (alias: type): "column"|"bar"|"line"|"stacked_column"|"stacked_bar"|"scatter", categories: [...], series: [{name, values}], show_values, number_format}]`.
- `source_ref` / `source_refs` / `evidence` (string or list of strings, optional): Paper/data provenance locators (e.g. `"paper.pdf#p3 (Figure 3)"`) wired into `result.json` `evidence_map`.

## Unified `result.json` Output Fields (`v8`)

`run_pipeline.py` always emits `result.json` (preserving all `case.json` `output_contract` keys when `--case` is supplied):
- `case_id`, `status`, `editable_source`, `export_artifact`, `template_fidelity`, `render_audit`, `contact_sheet`, `exceptions`
- `sources`: Intake PDFs (SHA-256, page count, OCR status, anchor counts), template/starting deck SHA-256, and figure assets.
- `evidence_map`: Page-level `position -> source_locators` mapping (from `source_ref`, `figures`, `from_slide`, and auto-matched `intake-manifest.json` Figure/Table/Section anchors).
- `change_records`: `template_sha256`, `starting_pptx_sha256`, `output_sha256`, `shared_masters_sha256` (before/after), `deleted_template_slides`, `appended_slides`, `fonts_rendered`, `masters_used`, and `per_slide_changes`.
- `uncertainty`: Aggregated missing-material, OCR-needed PDF, cleared blank slot, unmapped slide, or render/geometry warning notes.
