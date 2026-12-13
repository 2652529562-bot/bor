---
name: scientific-data-chart
description: >
  Publication-grade scientific data chart generation and source-preserving SVG editing workflow.
  Supports smart CSV/TSV/XLSX/JSON extraction (wide tables with paired SD/SEM/CI error columns
  and tidy/long-format auto-pivoting), value-to-source traceability validation, matplotlib
  vector SVG + direct 300 DPI PNG/PDF rendering (bar, barh, stacked_bar, line with confidence
  bands, scatter with OLS trendline/R^2/p, box, violin with KDE+IQR+jitter, heatmap, multi_panel
  with A/B/C labels), Okabe-Ito/Nature/Science palettes, lxml source-preserving SVG editing, and
  OpenCV pixel-level QA.
---

# Scientific Data Chart & Editing Skill (v5.0.0)

## §1 Core Rules (Non-Negotiable)
1. **Data Traceability**: Every plotted value, error bar (`SD`/`SEM`/`CI`), unit, category, and statistical annotation MUST trace directly to the extracted source table (`*_table.json`) or `task.md`. Never fabricate data points or silently fill missing values with `0`.
2. **Real Editable Outputs**: Always produce real vector `.svg` (with `data-source` attributes), 300 DPI `.png`, and vector `.pdf`, and visually inspect the rendered `.png` before finishing.
3. **Source-Preserving Edits**: When modifying an existing chart `.svg`, NEVER redraw from scratch. Use `scripts/edit_chart.py` (or `run_pipeline.py --mode edit`) to mutate the original DOM in place while preserving unchanged layers, `data-source` attributes, and coordinates.
4. **Honest Uncertainty**: Record unverified parameters or data gaps in `result.json` under `uncertainty`; never invent `source_ref` or `row_refs`. Series IDs and row ordinals are not source evidence.
5. **Build-First, Non-Blocking QA**: Always build SVG and export PNG/PDF before running post-build traceability/pixel QA. Validation warnings must surface to the user/agent and must NEVER delete or suppress already generated deliverables.

---

## §2 Fast 2-Step Workflow

### Step 1: Extract & Inspect Source Data
- Run `python scripts/extract_data.py --input <data_file> -o work/extracted` on CSV, TSV, XLSX, or JSON inputs.
  - Wide tables with paired `*_SD` / `*_SEM` / `*_CI` columns automatically bind errors to their parent series.
  - Tidy/long-format tables (`Group, Condition, Value`) automatically pivot into grouped `series` with mean, SD, and `raw_groups`.
- Review `work/extracted/<stem>_table.json` (and `sheet_summaries` if multi-sheet XLSX) to select columns, units, error type, and the most informative chart type (`bar`, `barh`, `stacked_bar`, `line`, `scatter`, `box`, `violin`, `heatmap`, `multi_panel`).

### Step 2: Build/Edit + Export + Post-build QA (1 Command)
- **New Chart from `result.json`** (see §5 for full field semantics and `templates/chart-spec.md` for skeleton):
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --data work/extracted/<stem>_table.json --out-dir out/ --name chart
  ```
- **Execution order is fixed**:
  1. `build_chart.py` generates editable `.svg` (and with `matplotlib` directly exports crisp 300 DPI `.png` + vector `.pdf` to avoid LibreOffice SVG-import distortion).
  2. `export_diagram.py` runs SVG editability/stroke audit, OpenCV (`cv2`) pixel QA (blank-canvas & edge-clipping detection), and PDF `pdffonts`/`pdfinfo` check (`--audit-only` when direct exports exist, or full multi-engine export for `stdlib`/`edit` mode).
  3. `validate_result.py` checks numeric, unit, and `source_ref`/`row_refs` traceability against `*_table.json` as an advisory post-build report.
- **Source-Preserving Edit of Existing Chart SVG**:
  ```bash
  python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out/ --name chart_edited -- \
    --title "Updated Title" --recolor-hex "#0072B2=#009E73" --replace-text "Ctrl=Vehicle"
  ```
  Supported `edit_chart.py` flags: `--title`, `--replace-text "OLD=NEW"`, `--recolor-hex "#OLD=#NEW"`, `--font-size <pt>`, `--stroke-width <px>`, `--report <json>`.

---

## §3 Multi-Model Module Adaptation (多模型模块适配)
Different stages of this skill benefit from specialized model strengths:
1. **Data Extraction & Schema Mapping (`extract_data.py` → `result.json` skeleton)**:
   - *Best fit*: Fast structured-JSON models (e.g., Gemini Flash / DeepSeek-V3 / GPT-4o-mini).
   - *Focus*: Strict `source_ref` / `row_refs` copying, exact header/unit preservation, paired SD/SEM/CI column binding, zero fabrication.
2. **Statistical Chart Selection & Publication Design (`chart` spec authoring)**:
   - *Best fit*: Reasoning & analytical models (e.g., Gemini Pro / Claude Sonnet / DeepSeek-R1).
   - *Focus*: Choosing `violin` (when `raw_groups` has n >= 5) vs `box` vs `bar`, enabling `error_style: "band"` for dense time-series `line` charts, enabling `trendline: true` on `scatter` correlations, selecting colorblind-safe `palette` (`okabe_ito` default, `nature`, `science`), and composing `multi_panel` layouts (`A`, `B`, `C`).
3. **Visual & Aesthetic Red-Team QA (`view_file` on 300 DPI PNG + `export_diagram.py`)**:
   - *Best fit*: Multimodal vision models (e.g., Gemini Pro Vision / Claude Vision) paired with deterministic OpenCV (`cv2`) pixel audit.
   - *Focus*: Inspecting rendered PNG for text overlap, clipped rotated tick labels, legend collision with data/brackets, and verifying `ink_ratio` / `edge_clipped: false`.

---

## §4 Key Scripts
- `scripts/extract_data.py`: Smart tabular extractor (wide + paired error columns + tidy/long pivoting).
- `scripts/build_chart.py`: Publication-grade `matplotlib` (+ `stdlib` fallback) SVG/PNG/PDF generator with `data-source` metadata, Okabe-Ito/Nature/Science palettes, `violin` KDE+IQR+jitter, `line` confidence bands, `scatter` OLS trendlines ($R^2$, $p$), and `multi_panel` A/B/C labels.
- `scripts/edit_chart.py`: `lxml` source-preserving chart SVG editor.
- `scripts/export_diagram.py`: SVG editability audit + OpenCV pixel QA + multi-engine PNG/PDF/EPS/TIFF exporter.
- `scripts/validate_result.py`: Post-build advisory numeric, unit, and `source_ref`/`row_refs` traceability validator.
- `scripts/run_pipeline.py`: 1-command orchestrator for build/edit + export/audit + post-build advisory QA.

---

## §5 Complete Field Semantics (`result.json` & `chart`)

### 5.1 Top-Level `result.json` Envelope
- `case_id` *(string, required)*: Case or experiment identifier.
- `status` *(string, required)*: `"success"` | `"partial"` | `"error"`.
- `result` *(object, required)*:
  - `title` *(string)*: Main figure title (control characters stripped automatically; omit or leave concise when `multi_panel` panels carry full titles).
  - `chart` *(object, required)*: Chart specification (see §5.2).
  - `legend_mapping` *(array of objects, optional)*: Explicit legend entries `[{"label": str, "color": "#RRGGBB", "shape": "square|circle|triangle|diamond|line", "data_key": "S1"}]`.
  - `uncertainty` *(array of strings, optional)*: Explicit list of unverified parameters, missing error bars, or unreported sample sizes (`n`).
  - `source_files` / `export_files` *(arrays, auto-populated by `run_pipeline.py`)*: Recorded paths of generated `.svg`, `.png`, `.pdf`.

### 5.2 `chart` Object Fields
- `chart_type` *(string, required)*: One of:
  - `"bar"`: Grouped vertical bar chart with optional `errors` and `show_values`.
  - `"barh"`: Horizontal bar chart (ideal for long category names).
  - `"stacked_bar"`: Stacked vertical bars (`show_values` renders centered inside segments; significance brackets auto-clear segment labels).
  - `"line"`: Multi-series line chart; supports error bars OR shaded confidence bands (`error_style: "band"` or `series[].band` / `ci_low`+`ci_high`).
  - `"scatter"`: XY scatter plot using `series[].points`; supports `trendline: true` for OLS linear regression line + `$R^2$` & `$p$` badge.
  - `"box"`: Box-and-whisker plot using `series[].raw_groups` or validated 5-number `summary` (`min <= q1 <= median <= q3 <= max`).
  - `"violin"`: KDE violin distribution + inner IQR/median box + deterministic (`rng=42`) jittered raw points using `series[].raw_groups`.
  - `"heatmap"`: Annotated 2D matrix heatmap using `matrix`, `row_labels`, `col_labels`, and `y_axis.unit` on colorbar.
  - `"multi_panel"`: Multi-subplot figure using `panels` (array of child `chart` objects); automatically renders bold uppercase panel labels (`A`, `B`, `C`, ... or custom `panel.panel_label`).
- `palette` *(string, optional)*: `"okabe_ito"` (default, colorblind-safe), `"nature"`, or `"science"`. Applied automatically when `series[].color` is omitted.
- `error_style` *(string, optional)*: `"bar"` (default) or `"band"` (for `line` charts).
- `show_values` *(boolean, optional)*: Render numeric value labels on `bar`, `barh`, `stacked_bar`, or `heatmap` cells.
- `x_axis` *(object)*: `{"label": str, "unit": str, "categories": [str, ...], "scale": "linear|log"}`.
- `y_axis` *(object)*: `{"label": str, "unit": str, "scale": "linear|log"}`.

### 5.3 `series[]` Item Fields
- `series_id` *(string, required)*: Unique ID (e.g. `"S1"`).
- `label` *(string, required)*: Legend/series display name.
- `values` *(array of numbers)*: Required for `bar`, `barh`, `stacked_bar`, `line`; must match `len(x_axis.categories)`.
- `errors` / `errors_sd` / `errors_sem` *(array of numbers, optional)*: Symmetric error bar magnitudes matching `values`.
- `band` *(array of numbers, optional)* or `ci_low` + `ci_high` *(arrays of numbers, optional)*: Confidence band bounds for `line` charts (`fill_between` at `alpha=0.16`).
- `points` *(array of `[x, y]` pairs)*: Required for `scatter`.
- `trendline` *(boolean, optional)*: When `true` on `scatter`, computes `scipy.stats.linregress` OLS line and displays `$R^2$` and `$p$`-value.
- `raw_groups` *(array of number arrays)*: Required for `violin`, supported by `box` (one inner list per category).
- `summary` *(object or list of objects)*: 5-number summary `{min, q1, median, q3, max}` for `box` when raw data is unavailable.
- `color` *(string, optional)*: Hex color `#RRGGBB` (overrides `palette`).
- `shape` *(string, optional)*: `"circle"` | `"square"` | `"triangle"` | `"diamond"` | `"line"`.
- `source_ref` *(string)* & `row_refs` *(array of strings)*: Exact provenance anchors from `*_table.json` (never fabricated).

### 5.4 `annotations[]` Item Fields
- `from_idx` *(int)*, `to_idx` *(int)*: 0-based category indices to span with a significance bracket.
- `label` *(string)*: Exact reported significance marker (e.g. `"*"`, `"**"`, `"***"`, `"ns"`, `"p = 0.012"`). Never invent p-values.
