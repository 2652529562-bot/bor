# Academic Presentation Template and Format Adaptation

Adapts editable research slides to a supplied PowerPoint template and checks the master, layout, and placeholder relationships of the delivered deck. This is the Agentic Science Playground challenge `ppt-710fbc72`.

## What it does

- **Template inventory** (`adapter.py inspect`): canvas size, layouts, master/theme, editable slot IDs, footer/logo positions, title/body capacity.
- **Per-page binding** (`plan.json`): each page maps a claim, audience purpose, layout, evidence IDs, speaking time, presenter text, and explicit source locator.
- **Native adaptation** (`deck.py`, pure lxml OOXML): keeps the target master/layout/theme bytes intact, fits source PNGs proportionally, transfers unchanged statements from the starting deck's XML slots, and auto-creates a notes master when the target lacks one.
- **Render & audit** (`render_and_audit.py`): LibreOffice PDF + pdftoppm page PNGs + contact sheet + OpenCV pixel QA + OOXML geometry checks for overlap, clipping, and typeface substitution.
- **Fidelity verification** (`adapter.py verify`): re-opens the delivered PPTX and checks slide count, layout connections, master registration, theme, notes, editable slots, and evidence links against the plan.

## Files

- [SKILL.md](SKILL.md) — runtime instructions (setup, evidence rules, execution workflow)
- [references/template.md](references/template.md) — template workbench usage and minimal example
- [SUBMISSION.md](SUBMISSION.md) — submission and verification notes
- `scripts/` — `adapter.py`, `deck.py`, `intake.py`, `render_and_audit.py`, `run_pipeline.py`, `self_test.py`

## Dependencies

- Python: `lxml` (`pip install -r requirements.txt`)
- External renderer: `libreoffice`/`soffice` + `pdftoppm` (required for PDF/PNG export)
- Optional: OpenCV (`cv2`) for pixel QA — skipped gracefully when absent; `pdffonts` for font checks

## Quick start

```bash
# 1) Inspect target template and starting deck
python3 scripts/adapter.py inspect /input/template.pptx --audit /app/work/template.json
python3 scripts/adapter.py inspect /input/starting.pptx --audit /app/work/starting.json

# 2) Build-first adaptation + render + verify (1 command, non-blocking audits)
python3 scripts/run_pipeline.py --plan /app/work/plan.json --out-dir /app/output --case /input/case.json --dpi 120

# 3) Inspect preview and audit
#    /app/output/preview/contact_sheet.png
#    /app/output/render-audit.json  (shape_overlaps, clipped, pixel_qa, pdf_fonts, masters_used)

# 4) Reproducible red-team self-test
python3 scripts/self_test.py
```

## Limitations

- Complex native charts, tables, and inline styles may require an installed Office application or PPTX authoring library; the skill records an explicit fallback rather than flattening them.
- Renderer/font unavailability is reported in `result.json` and does not silently discard usable output.
- Correct package checks are one part of delivery; scientific correctness still depends on the source files and the plan's claim grounding.
