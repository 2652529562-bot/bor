---
name: scientific-diagram
description: >
  Publication-grade biological mechanism, signaling pathway, and source-preserving SVG diagram
  workflow. Supports primary PDF/table source extraction with vector figure topology, biological
  compartment primitives (phospholipid bilayer, double nuclear envelope, TSS promoter arrows,
  RNA, metabolite, inhibitor/drug, pathway outcome banners), gene/protein nomenclature (italic
  genes vs. upright proteins), data-driven node/edge encoding (fill, size_scale, stroke_width,
  proposed/inferred dashed uncertainty), Sugiyama+Shapely routing (left_to_right & top_to_bottom),
  source-preserving SVG editing (ID or spatial text-to-shape), and high-DPI PNG/PDF export.
---

# Biological Mechanism & Pathway Diagram Skill (v2)

## Core Rules (Non-Negotiable)
1. **Primary-Source Fidelity**: Every entity, compartment, PTM (`P`, `Ub`, `Ac`, `Me`), data encoding, and relationship MUST trace directly to the provided primary sources (`task.md`, PDFs, tables, or input SVG). Never invent mechanisms or data.
2. **Nomenclature & Disambiguation**: Distinguish genes/mRNA (`type: "gene"` / `"promoter"` / `"mrna"`, rendered in *italics*) from proteins (`type: "protein"` / `"kinase"` / `"receptor"`, upright). Keep species prefixes, isoform suffixes, and canonical names consistent; never plot synonyms as duplicate nodes.
3. **Demonstrated vs. Proposed**: Set `origin: "reported"` for demonstrated direct mechanisms (solid strokes) and `origin: "inferred"` or `evidence_strength: "proposed"` for speculative/indirect links (automatically rendered as dashed translucent edges and recorded in `uncertainty.inferred`).
4. **Source-Preserving Edits & Real Exports**: Always deliver real editable `.svg`, 300 DPI `.png`, and vector `.pdf`, and visually inspect the `.png`. When editing an existing `.svg`, NEVER redraw from scratch—use `scripts/edit_svg.py` (or `run_pipeline.py --mode edit`).

## Fast 2-Step Workflow

### Step 1: Extract Primary Sources & Inspect Input
- Run `python scripts/extract_sources.py --input <source_file> -o work/extracted` on every PDF, CSV, TSV, XLSX, or JSON input.
  - For PDFs, this extracts anchored paragraphs (`P1.pX.¶Y`), cropped figure PNGs (`figures/fig_N_pM.png`), AND vector topology (`figures/fig_N_pM_topology.json`).
- If editing an existing `.svg`, run `python scripts/svg_inventory.py <input.svg>` to inspect IDs and text elements.

### Step 2: Build or Edit + Export + Validate (1 Command)
- **New Biological Mechanism / Pathway (`biological_mechanism_pathway`)**:
  Write `result.json` following `references/output-schema.md` and `templates/diagram-spec.md`:
  - **Compartments (`group` + `layout.hierarchy`)**: `Extracellular`, `Plasma Membrane` (phospholipid bilayer beads), `Cytoplasm`, `Nucleus` (double-membrane nuclear envelope). Set `layout.direction_flow` to `"top_to_bottom"` or `"left_to_right"`.
  - **Entity `type`s & Data Encoding**: `ligand`/`molecule`, `receptor`, `protein`/`kinase`/`enzyme`, `gene`/`promoter` (TSS bent arrow, *italic*), `rna`/`mrna`/`mirna` (*italic*), `metabolite`/`ion`, `inhibitor`/`drug` (red octagon), `pathway`/`phenotype`, `measurement`. Optional encoding fields: `fill`, `stroke`, `size_scale` (`0.8`–`1.4`), `badge` (`"P"`, `"Ub"`), `species`, `synonyms`.
  - **Typed Edges & Data Encoding**: `activation`, `phosphorylation`, `ubiquitination`, `recruitment`, `catalysis`, `transcription`, `translocation`, `inhibition`, `degradation`, `binding`, `containment` (nested complexes). Optional encoding fields: `stroke_width`/`weight` (`1.0`–`4.2`), `color`, `evidence_strength`.
  - **Legend Consistency**: Match `legend_mapping` `color`, `shape` (`arrow`, `dashed_arrow`, `blunt`, `square`, `circle`), and `stroke_width` to the diagram.
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --out-dir out/ --name figure
  ```
- **Source-Preserving Edit of Existing SVG** (supports both Skill IDs and external Illustrator/Inkscape/BioRender SVGs):
  ```bash
  python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out/ --name edited -- \
    --rename-node "Old Label=New Label" --fill-node "Target=#fde68a" --recolor-node "Target=#b45309" \
    --set-edge-style R1=inhibition --title "Updated Title"
  ```
- **Optional Advisory Self-Audit** (informational warnings only, never a hard gate):
  ```bash
  python scripts/self_audit.py --result result.json --svg out/figure.svg
  ```

## References
- `references/output-schema.md`, `references/scientific-relation-grammar.md`, `references/source-preservation.md`, `references/quality-checklist.md`, `references/scoring-rubric.md`, `references/exception-handling.md`, `assets/example/example.md`.
