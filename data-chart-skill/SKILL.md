---
name: scientific-data-chart
description: >
  Publication-grade scientific data chart generation and source-preserving SVG editing workflow.
  Supports smart CSV/TSV/XLSX/JSON extraction (wide tables with paired SD/SEM/CI error columns
  and tidy/long-format auto-pivoting), value-to-source traceability validation, matplotlib
  vector SVG rendering (bar, line, scatter, box, heatmap, multi_panel), lxml source-preserving
  SVG editing, and 300 DPI PNG/PDF export.
---

# Scientific Data Chart & Editing Skill (v3)

## Core Rules (Non-Negotiable)
1. **Data Traceability**: Every plotted value, error bar (`SD`/`SEM`/`CI`), unit, category, and statistical annotation MUST trace directly to the extracted source table (`*_table.json`) or `task.md`. Never fabricate data points or silently fill missing values with `0`.
2. **Real Editable Outputs**: Always produce real vector `.svg` (with `data-source` attributes), 300 DPI `.png`, and vector `.pdf`, and visually inspect the rendered `.png` before finishing.
3. **Source-Preserving Edits**: When modifying an existing chart `.svg`, NEVER redraw from scratch. Use `scripts/edit_chart.py` (or `run_pipeline.py --mode edit`) to mutate the original DOM in place while preserving unchanged layers, `data-source` attributes, and coordinates.
4. **Honest Uncertainty**: Record unverified parameters or data gaps in `result.json` under `uncertainty`; never invent `source_ref` anchors.

## Fast 2-Step Workflow

### Step 1: Extract & Inspect Source Data
- Run `python scripts/extract_data.py --input <data_file> -o work/extracted` on CSV, TSV, XLSX, or JSON inputs.
  - Wide tables with paired `*_SD` / `*_SEM` / `*_CI` columns automatically bind errors to their parent series.
  - Tidy/long-format tables (`Group, Condition, Value`) automatically pivot into grouped `series` with mean, SD, and `raw_groups`.
- Review `work/extracted/<stem>_table.json` (and `sheet_summaries` if multi-sheet XLSX) to pick the right columns, chart type (`bar`, `line`, `scatter`, `box`, `heatmap`, `multi_panel`), and units.

### Step 2: Validate + Build/Edit + Export (1 Command)
- **New Chart from `result.json`** (see `templates/chart_schema.json` for schema):
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --data work/extracted/<stem>_table.json --out-dir out/ --name chart
  ```
- **Source-Preserving Edit of Existing Chart SVG**:
  ```bash
  python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out/ --name chart_edited -- \
    --title "Updated Title" --recolor-hex "#3a6ea5=#0f766e" --replace-text "Ctrl=Vehicle"
  ```

## Key Scripts
- `scripts/extract_data.py`: Smart tabular extractor (wide + paired error columns + tidy/long pivoting).
- `scripts/validate_result.py`: Numeric & unit traceability validator (`--data *_table.json`).
- `scripts/build_chart.py`: Publication-grade `matplotlib` SVG generator with `data-source` metadata.
- `scripts/edit_chart.py`: `lxml` source-preserving chart SVG editor.
- `scripts/export_diagram.py`: High-DPI PNG + PDF exporter.
- `scripts/run_pipeline.py`: 1-command orchestrator for validate + build/edit + export.
