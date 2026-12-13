# Changelog

## v11.0.0 — nested containment, shapely routing & lxml source-preserving edit

- Fixed Harbor packaging blocker by removing `tests/__pycache__/*.pyc` binary artifacts.
- `build_svg.py`: Added true recursive nested `containment` rendering (parent containers wrap children inside their subcellular compartment and propagate topological edges to Sugiyama layering), `shapely`-backed exact Bezier obstacle avoidance, symmetric multi-pair/bidirectional edge lane separation, and dynamic canvas/legend height expansion for bottom-routed feedback arcs.
- `edit_svg.py`: Upgraded to `lxml.etree` (with stdlib fallback) to preserve external SVG namespaces/comments; added `--set-edge-style`, `--fill-node`, `--remove-id`, auto-injected `<defs>` markers, and multi-line `<tspan>` editing.
- `inspect_env.py`: Extended module probe to report `matplotlib`, `numpy`, `scipy`, `pandas`, and `shapely`.
- `tests/test_toolchain.py`: Expanded regression suite to 4 tests covering nested containment, Matplotlib editable SVG charts, and external SVG edge-style editing.

## v10.0.0 — completion-first execution

- Reframed execution around the 900s / 64-request hard budget; plans for at most 36 requests and reserves capacity for retries.
- Added explicit time gates from input inventory through protected finalization.
- Added P0/P1/P2 priorities so optional export variants and cosmetic work cannot displace required artifacts.
- Requires an early contract-shaped result record and editable artifact checkpoint.
- Limits repeated tool retries and optional work; uses one verified fallback when a tool fails.
- Clarifies that `partial` is not automatically synonymous with timeout; official traces are needed to establish root cause.
- Retains v9 scientific graph, source-preservation, extraction, validation and export tooling.
