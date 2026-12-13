# Changelog

## v2.0.0 — 郑大第二期 · 生物机制与通路图（challenge-83d4f050）

- 面向新题 `biological_mechanism_pathway` 重新编号（由 scientific-diagram 谱系独立为 bio-pathway 技能）。
- 修复：`editable_relationship_schematic` 残留标签 → `biological_mechanism_pathway`。
- 修复：`tests/test_toolchain.py` 的 reportlab 缺失改为 skip（不再使测试套件报错）。
- 更新 GITHUB_URL 指向 `bor/tree/main/bio-pathway-skill`；VERSION 重置为 2.0.0。
- 保留并强化：斜体基因 vs 直立蛋白命名法、reported(实线)/inferred·proposed(虚线) 证据编码、
  区室原语（磷脂双分子层/双层核膜）、新边类型（磷酸化/泛素化/招募/催化/转录/转位/降解）、
  数据驱动编码（fill/size_scale/stroke_width）与源码保留式编辑。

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
