---
name: scientific-diagram
description: >
  Publication-grade scientific schematic, pathway, architecture, and source-preserving SVG editing
  workflow. Supports primary PDF/table source extraction with vector figure topology, biological
  compartment primitives (phospholipid bilayer, double nuclear envelope, TSS promoter arrows),
  automated Sugiyama+Shapely routing, source-preserving SVG editing (by ID or spatial text-to-shape
  matching), and high-DPI PNG/PDF export.
---

# Scientific Diagram & Schematic Skill (v12)

## Core Rules (Non-Negotiable)
1. **Primary-Source Fidelity**: Every entity, label, relationship (`activation`, `inhibition`, `binding`, `containment`, `causal`, `parallel`), and numerical claim MUST come directly from the provided primary sources (`task.md`, PDFs, tables, or input SVG). Never invent mechanisms, steps, or data.
2. **Real Editable Outputs**: Always produce real vector `.svg`, raster `.png` (300 DPI), and vector `.pdf` in the requested output path, and visually inspect the rendered `.png` before finishing.
3. **Source-Preserving Edits**: When modifying an existing `.svg`, NEVER redraw from scratch. Use `scripts/edit_svg.py` (or `run_pipeline.py --mode edit`) to mutate the original DOM in place while preserving unchanged layers, IDs, coordinates, and styles.
4. **Honest Uncertainty**: Record unverified or ambiguous details in `result.json` under `uncertainty`; never fabricate citations or `source_ref` anchors.

## Fast 2-Step Workflow

### Step 1: Extract Primary Sources & Inspect Input
- Run `python scripts/extract_sources.py --input <source_file> -o work/extracted` on every PDF, CSV, TSV, XLSX, or JSON input.
  - For PDFs, this extracts anchored paragraphs (`P1.pX.¶Y`), cropped figure PNGs (`figures/fig_N_pM.png`), AND vector topology (`figures/fig_N_pM_topology.json` with exact label coordinates and shapes).
- If editing an existing `.svg`, run `python scripts/svg_inventory.py <input.svg>` to inspect IDs and text elements.

### Step 2: Build or Edit + Export + Validate (1 Command)
- **New Schematic / Pathway (`editable_relationship_schematic`)**:
  Write `result.json` following `templates/result_schema.json` (use `group` names like `Membrane` for phospholipid bilayer, `Nucleus` for double nuclear envelope, and `type: "gene"` / `"promoter"` for TSS bent arrows, `"receptor"`, `"molecule"`, `"step"`, `"measurement"`, plus `containment` edges for nested complexes). Then run:
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --out-dir out/ --name figure
  ```
- **Chart from Tabular Data**:
  ```bash
  python scripts/run_pipeline.py --mode chart --result result.json --out-dir out/ --name chart
  ```
- **Source-Preserving Edit of Existing SVG** (works on both Skill-generated IDs and external Illustrator/Inkscape/BioRender SVGs via spatial text-to-shape matching):
  ```bash
  python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out/ --name edited -- \
    --rename-node "Old Label=New Label" --fill-node "Target=#fde68a" --recolor-node "Target=#b45309" \
    --set-edge-style R1=inhibition --title "Updated Title"
  ```
- **Optional Advisory Self-Audit** (informational warnings only, never a hard gate):
  ```bash
  python scripts/self_audit.py --result result.json --svg out/figure.svg
  ```

## Key Scripts & References
- `scripts/extract_sources.py`: PDF text/figure/topology & tabular data extractor.
- `scripts/build_svg.py`: Sugiyama + Shapely Bezier schematic renderer with biological primitives.
- `scripts/edit_svg.py`: `lxml` source-preserving SVG editor (ID + spatial-semantic fallback + CSS `style` support).
- `scripts/export_diagram.py`: Chromium / LibreOffice / Inkscape SVG -> PNG + PDF exporter.
- `scripts/validate_result.py`: Schema, traceability, and output file integrity checker.
- `scripts/run_pipeline.py`: 1-command orchestrator for build/chart/edit + export + validate.
- `references/`: `schema_guide.md`, `domain_palettes.md`, `layout_rules.md` (consult only if needed).
