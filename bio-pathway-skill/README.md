# scientific-diagram Skill (v14 — Biological Mechanism & Pathway)

Source-grounded biological mechanism & signaling pathway drawing workflow with **subcellular compartment primitives**, **gene/protein nomenclature**, **data-driven visual encoding**, **source-preserving SVG editing**, and **verified SVG/PNG/PDF export**.

## Package Contents

- `SKILL.md` — concise execution workflow, nomenclature rules, and data-encoding conventions.
- `references/` — `output-schema.md`, `scientific-relation-grammar.md`, `source-preservation.md`, `quality-checklist.md`, `scoring-rubric.md`, `exception-handling.md`.
- `templates/diagram-spec.md` — minimal `result.json` specification.
- `assets/example/example.md` — minimal reproducible example (illustrative only; not a formal test case).
- `scripts/extract_sources.py` — extracts PDF anchored paragraphs, cropped figure PNGs, figure vector topology JSON (`fig_*_topology.json`), and CSV/TSV/XLSX/JSON tables.
- `scripts/build_svg.py` — renders layered, editable vector SVG (`left_to_right` & `top_to_bottom` Sugiyama + Shapely routing, phospholipid bilayer, nuclear double envelope, TSS promoter arrows, RNA/drug/metabolite/phenotype primitives, gene italics, PTM badges, data-driven `fill`/`size_scale`/`stroke_width`, and `origin="inferred"` dashed uncertainty styling).
- `scripts/edit_svg.py` — `lxml` source-preserving SVG editor (supports IDs, spatial `<text>`-to-shape fallback for external Illustrator/Inkscape/BioRender SVGs, and inline CSS `style` attributes).
- `scripts/export_diagram.py` — exports SVG to 300 DPI PNG and vector PDF via Chromium / LibreOffice + `pdftoppm` and audits font/color/text editability.
- `scripts/validate_result.py` — validates schema, direction grammar, `source_ref` traceability, gene/protein nomenclature, and file existence (`--check-files`).
- `scripts/run_pipeline.py` — 1-command orchestrator for build/chart/edit + export + validate.
- `scripts/svg_inventory.py` & `scripts/self_audit.py` — SVG layer/ID diffing and non-gating QA audit.
- `tests/test_toolchain.py` — synthetic regression & red-team unit tests.

## Requirements & Quick Start

- **Python 3.10+** (standard library works; `shapely` and `lxml` recommended for obstacle-aware routing and comment-preserving SVG edits; `pdfplumber`/`pypdf`/`openpyxl`/`matplotlib`/`Pillow` for source extraction & charts) + `libreoffice`/`pdftoppm` or `chromium` for PNG/PDF export.
- **Run 1-command build + export + validate**:
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --out-dir out/ --name figure
  ```
- **Run unit tests**:
  ```bash
  python -m unittest discover -s tests -v
  ```

## Known Limitations

- Freehand irregular organelle illustrations (e.g., cristae of mitochondria) are represented via parameterized compartments (`containment`) and typed biological primitives rather than bitmap art.
- Spatial fallback in `edit_svg.py` requires `<text>` elements; external SVGs whose text has been converted to `<path>` outlines cannot be text-edited via DOM.
