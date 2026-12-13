# Biological Mechanism & Pathway Diagram Skill v15.0.0

An evidence-constrained workflow for biological mechanisms and signaling pathways. The package
separates scientific interpretation from deterministic rendering and makes biological QA
advisory rather than a delivery hard gate.

## Main changes in v15.0.0

- Atomic evidence ledger and `evidence_refs` guidance: a source locator alone is not treated as
  proof that a particular edge is supported.
- Biological semantic audit for context loss, unsupported relation directions, duplicate edges,
  isolated entities, inference registration, and feedback cycles.
- SBGN-inspired SVG class annotations (`data-sbgn-class`) with an explicit limitation: this is
  not a standards-compliant SBGN-ML exporter.
- Corrected visual distinction between inhibitory regulation and biochemical process arcs.
- Build-first pipeline; structural and biological QA run after artifact generation and do not
  suppress already-created deliverables.
- Lightweight environment probing for scientific libraries and Graphviz tools.
- Capability-based model-role guidance; no model/API is assumed to be installed or used.
- Removed unsupported official-score claims and forced self-rating thresholds.

## Quick start

```bash
python scripts/inspect_env.py -o work/env_report.json
python scripts/run_pipeline.py --mode build --result result.json --out-dir out --name pathway
python scripts/validate_biology.py result.json -o out/pathway.biology_audit.json
```

Existing SVG edit:

```bash
python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out --name edited -- \
  --rename-node "Old=New"
```

Run regression tests:

```bash
python -m unittest discover -s tests -v
```

## Runtime capabilities discovered for the current build session

- Python 3.13.5
- NetworkX 3.6.1; Shapely 2.1.2; NumPy 2.3.5; SciPy 1.17.0
- Matplotlib 3.10.8; Pandas 2.2.3
- RDKit 2025.09.4; Biopython 1.86
- lxml 6.1.1; CairoSVG 2.8.2; PyMuPDF 1.26.7; Pillow 12.3.0
- jsonschema 4.26.0; Pydantic 2.13.5; PyGraphviz 1.14; Graphviz CLI 2.42.4; PyTorch 2.10.0+cpu
- Inkscape, `dot`, `neato`, `sfdp`, `pdftoppm`, `pdffonts`, Chromium and LibreOffice are present.

Not installed in this session: `sbgn`/`libsbml`, Scanpy, AnnData, COBRApy, Transformers, and PyTorch Geometric. These are observations from the current execution environment, not promises about every deployment.
The package uses the existing native SVG renderer by default. Graphviz is an optional comparison
tool, not an automatically substituted rendering backend.

## Known limitations

- No dedicated SBGN-ML or SBML exporter is included; SBGN class metadata is a semantic aid only.
- The biological audit flags review questions; it cannot decide whether a paper's mechanism is
  scientifically true.
- It does not query live gene/protein ontologies or pathway databases. No external biological
  database/API access is assumed.
- Visual layout is deterministic and obstacle-aware, but dense, multi-condition pathway maps may
  still require a human-directed layout pass.
- PDF color-space/ICC compliance must be measured for the actual output and target journal; it
  is not inferred from successful export.
