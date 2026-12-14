# Academic PPT Generation & Editing (`v4`)

Deterministic, Build-First skill for generating, adapting, and editing native editable academic PowerPoint (`.pptx`) presentations from research papers and templates.

## Key Capabilities
- **2-Mode Deterministic Workflow**: `build` (generate/adapt from template layouts or cloned slides) and `edit` (surgical local edits leaving untouched slides, masters, and media byte-identical).
- **Rich Native OOXML Objects**: `**bold**` inline run parsing, `<a:normAutofit/>` textboxes, styled tables, data-bound `column`/`bar`/`line` charts with embedded `.xlsx` workbooks, cropped PDF figures, connectors, and native speaker notes.
- **1-Command Build & Visual QA (`run_pipeline.py`)**: Builds `.pptx`, exports PDF/PNG previews via LibreOffice + Poppler, runs OpenCV pixel QA (`blank_slide`, `edge_clipped`) and OOXML structural audit (`bounds`, `overflow`, `overlap`, `chart/xlsx sync`), and writes contract-preserving `result.json`.

## Quick Verification
```bash
python scripts/selfcheck.py --out /tmp/academic-ppt-v4-check
```
