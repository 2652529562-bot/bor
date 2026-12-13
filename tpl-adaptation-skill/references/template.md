# Template workbench

The helper needs Python 3.9 or later and lxml 4.9 or later. Exact PDF evidence anchors additionally use pypdf 3 or later. Use already available compatible dependencies and record versions. The tool takes editable macro-free PPTX or POTX as the target. Check actual source and target separately.

```sh
python3 /skills/weekly-skill/scripts/adapter.py inspect /input/template.pptx --audit /app/work/template.json
python3 /skills/weekly-skill/scripts/adapter.py inspect /input/starting.pptx --audit /app/work/starting.json
python3 /skills/weekly-skill/scripts/adapter.py adapt /app/work/plan.json --pptx /app/output/adapted.pptx --audit /app/output/slide-evidence.json
python3 /skills/weekly-skill/scripts/adapter.py verify /app/work/plan.json --pptx /app/output/adapted.pptx --audit /app/output/template-fidelity.json
```

The helper validates the live slide→layout→master→theme relationships, including the master registered by the presentation and the layout registered by the master. It checks the exact canvas, slide count, theme/layout/master bytes, native presenter text and actual editable slot contents. The source and target are kept separate. A plan can either fill placeholders on usable target slides or instantiate a slide from an actual target layout.

Prepare the working target with its real native notes master. If the template has no notes master, open a copy in a compatible editor, add a presenter note to a genuine target slide, and save that copy before adapting. Check the supplied template and the working copy together for required theme, master, layout and geometry. The helper stops on a missing notes master. This caught a local package which passed ZIP inspection yet failed to reopen in PowerPoint.

## Planning fields

- `template` identifies the supplied target. `starting_deck` is optional and identifies a different existing presentation to adapt. Paths may be absolute or relative to the plan. `slide_count`, `audience`, and `duration_seconds` follow the case.
- Each slide specifies an output `id`, `claim`, speaking `seconds`, `evidence` keys and an optional `from_slide` to read an existing one-based position in the starting deck. `source_slide` means a position in the **target template**. Alternatively, use `layout` with the exact target layout part found in inventory. When supplying `from_slide`, the helper can read the actual old body of the notes if `notes` is omitted. For new content supply meaningful `notes`.
- In `text`, identify the target by numeric `placeholder` or `shape_id`. Read a starting slot using `from_placeholder` or `from_shape_id`, or supply supported `paragraphs` directly. The helper moves the actual source text into native target paragraphs. The target's initial style and target text box geometry remain the basis for the result. Check all necessary inputs have a counterpart. Some callers need an application to transfer native charts, native tables, groups, charts with embedded workbooks or mixed inline styles.
- A figure uses `id`, verified PNG `source`, `box_in` as left/top/width/height in inches, descriptive `alt`, and `evidence`. Crop a source only when allowed and only after checking meaningful tick labels, axes, legends, scales and figure reference. The module imports the actual PNG and fits its aspect ratio in the box. For native charts and tables, preserve editable internals through the chosen authoring tool.
- Define the actual files in `sources` with source path, `locator` and supported `statement`. For a PDF use `pdf_page` as a physical one-based page and, when the PDF has extractable text, use a specific `pdf_excerpt` from the cited panel. Add `slide_qualifier` if a key constraint must be present as editable text on every citing slide. Put printed page/figure labels in the human-readable locator.

## Minimal synthetic example

Assume the supplied `starting.pptx` and `template.pptx` both have a one-page cover with title slot 0 and body slot 1. A local synthetic `measurement.txt` says that both readings used one scale. The following plan transfers the two editable fields and the actual speaker notes.

```json
{
  "template": "template.pptx",
  "starting_deck": "starting.pptx",
  "audience": "Research group",
  "slide_count": 1,
  "duration_seconds": 45,
  "sources": {
    "scale": {"source": "measurement.txt", "locator": "line 1", "statement": "Both readings used the same scale."}
  },
  "slides": [{
    "id": "comparison", "source_slide": 1, "from_slide": 1,
    "claim": "Both readings used the same scale.", "seconds": 40,
    "evidence": ["scale"],
    "text": [{"from_placeholder": 0, "placeholder": 0}, {"from_placeholder": 1, "placeholder": 1}]
  }]
}
```

Illustrative output has one native editable slide linked to the actual target layout, a notes part with the speaker text and evidence location, and a slide evidence entry with hashes and shape selectors. Render and check the final file. When LibreOffice and Poppler are installed, the following commands can produce genuine previews. Keep renderer versions and results in the run record.

```sh
soffice -env:UserInstallation=file:///app/work/office-profile --headless --convert-to pdf --outdir /app/output /app/output/adapted.pptx
pdftoppm -r 120 -png /app/output/adapted.pdf /app/output/slide
```

Inspect the images page by page at the expected viewing size. Check the intended master styling, fonts, overlap, footer lines, figure dimensions and evidence text. When the source image is visually dense, zoom the real slide and check its labels. Document the aspect or cropping compromise, which objects are editable, and any material or capability still missing.
