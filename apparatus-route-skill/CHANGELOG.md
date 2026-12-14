# Changelog

## 2.0.0
- Reworked execution guidance around a source-grounded typed graph, deterministic layered layout, editable SVG compilation, and audited exports.
- `run_pipeline.py` now runs bundled Python stages in-process to avoid repeated interpreter cold starts; it includes a soft budget guard and reserves time for final validation.
- `inspect_env.py` uses module discovery and installed package metadata rather than importing all scientific libraries; it reports Graphviz, NetworkX, RDKit, and Biopython.
- Strengthened semantic validation: binding, containment, and parallel relations require neutral undirected connectors; material/recycle/signal/sequence/dependency and other typed streams require explicit direction.
- Added adversarial tests for directed binding and undirected recycle-stream errors.
- Added `TEST_REPORT.md` with environment facts, individually executed regression cases, and visual/export QA results.
- Honest remaining limits: PNG ICC profile absent; PDF color space not verified; official fixed cases not available in this local test.

## 1.0.0
- Initial uploaded version.
