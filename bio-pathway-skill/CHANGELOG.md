# Changelog

## 15.0.0

- Reframed the workflow around atomic evidence claims and a typed biological graph.
- Added `evidence_refs`, context-aware biological audit guidance, and advisory
  `scripts/validate_biology.py` (source-only anchors are flagged for review, not treated as proof).
- Added SBGN-inspired `data-sbgn-class` and evidence/context metadata to SVG elements; explicitly
  avoids claiming full SBGN-ML conformance.
- Corrected semantic conflations: degradation/cleavage/process arcs are no longer rendered as
  inhibitory blunt bars; only inhibitory regulation uses a blunt-end glyph.
- Made structural validation and self-audit post-build advisory reports; findings no longer
  block delivery of already-generated SVG/PNG/PDF.
- Improved environment inspection to use lightweight module discovery and distribution metadata;
  added NetworkX, RDKit, Biopython, JSON Schema, PyGraphviz and Graphviz probes.
- Replaced unsupported claims about official scoring weights with a non-authoritative review
  checklist. No forced self-score or rework threshold is defined.
- Added capability-based model-routing guidance with explicit no-availability/no-usage claims.

## 14.x baseline

- Biological node primitives, compartment styling, PTM badges, Sugiyama layout, Shapely routing,
  source-preserving SVG editing, export and structural validation.
