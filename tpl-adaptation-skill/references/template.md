# Template Adaptation Workbench & `plan.json` Schema

Requires Python 3.10+, `lxml`, `Pillow`, `python-pptx`, and LibreOffice + Poppler for rendering. Works on macro-free `.pptx` or `.potx` templates and auto-injects `notesMaster` if absent.

## `plan.json` Top-Level Fields

- `template` (string, required): Path to target `.pptx`/`.potx` template.
- `starting_deck` (string, optional): Path to existing `.pptx` being adapted into `template`.
- `slides` (array, required): Ordered list of target slides.

## Slide Object Fields

- `id` (string, optional): Slide identifier.
- **Target container** (choose one; defaults to layout 1):
  - `layout_index` (int, 1-based) or `layout` (string, e.g. `"ppt/slideLayouts/slideLayout2.xml"`): instantiates from template layout, preserving all placeholders.
  - `source_slide` (int, 1-based): reuses/clones a slide from `template` (supports multiple reuses with relationship cloning).
- `clear_placeholders` (bool or list of `idx`, optional): clears leftover sample text on cloned `source_slide` placeholders.
- `from_slide` (int, optional, 1-based): Source slide in `starting_deck` for automatic `notes` and `from_placeholder`/`from_shape_id` text transfer.
- `notes` (string, optional): Speaker notes (overrides transferred notes if provided).
- `text` (array, optional): Placeholder/shape updates:
  - Target selector: `placeholder` (int `idx`) or `shape_id` (int).
  - Content: `paragraphs` (string or list of strings, supports `**bold**`) OR `from_placeholder` / `from_shape_id` (int, copies from `from_slide`).
- `figures` (array, optional): `[{id, source, box_in: [x,y,w,h], alt}]` (supports PNG/JPEG/GIF/TIFF, aspect-preserved).
- `textboxes` (array, optional): `[{box_in: [x,y,w,h], text or bullets: [...], font_size, fill, line, color, align, auto_fit}]` (supports `**bold**` and `<a:normAutofit/>`).
- `tables` (array, optional): `[{box_in: [x,y,w,h], rows: [[...]], font_size, header_fill, stripe_fill}]`.
- `charts` (array, optional): `[{box_in: [x,y,w,h], chart_type: "column"|"bar"|"line", categories: [...], series: [{name, values}], show_values, number_format}]`.
