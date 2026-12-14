# apparatus-technical-route Skill (v1.0.0)

Source-grounded **experimental apparatus, process flowsheet, and phased technical roadmap** drawing workflow with P&ID unit-operation primitives, material/energy/signal/recycle/waste stream grammar, step-numbering continuity checks, CJK-safe vector SVG/PNG/PDF export, and source-preserving SVG editing.

## Package Contents

- `SKILL.md` — concise execution workflow, stream/step grammar, and source-grounding rules.
- `references/` — `output-schema.md`, `scientific-relation-grammar.md`, `source-preservation.md`, `quality-checklist.md`, `scoring-rubric.md`, `exception-handling.md`.
- `templates/diagram-spec.md` — minimal `result.json` specification.
- `assets/example/example.md` — minimal reproducible apparatus & roadmap example (illustrative only; not a formal test case).
- `scripts/extract_sources.py` — extracts PDF anchored paragraphs, cropped figure PNGs, figure vector topology (`fig_*_topology.json`), and CSV/TSV/XLSX/JSON tables.
- `scripts/build_svg.py` — renders layered, editable vector SVG with P&ID primitives (`reactor`, `pump`, `valve`, `heat_exchanger`, `sensor`, `tank`, `step` with `step_num`, `decision`, `milestone`), typed streams (`material`, `gas`, `recycle`, `waste`, `energy`, `signal`, `sequence`), Sugiyama+Shapely obstacle-aware routing (`left_to_right` & `top_to_bottom`), and `'Noto Sans CJK SC'` font stack.
- `scripts/edit_svg.py` — `lxml` source-preserving SVG editor (supports IDs, spatial `<text>`-to-shape fallback for external SVGs, and inline CSS `style` attributes).
- `scripts/export_diagram.py` — exports SVG to 300 DPI PNG and vector PDF via Chromium / LibreOffice + `pdftoppm`.
- `scripts/validate_result.py` — validates schema, stream directions, `source_ref` traceability, orphan components, and `step_num` continuity.
- `scripts/run_pipeline.py` — 1-command orchestrator for build/chart/edit + export + validate.
- `tests/test_toolchain.py` — synthetic regression & red-team unit tests.

## Requirements & Quick Start

- **Python 3.10+** (`shapely`, `lxml`, `pdfplumber`, `pypdf`, `openpyxl`, `matplotlib`, `Pillow`) + `libreoffice`/`pdftoppm` or `chromium` + CJK font (`Noto Sans CJK SC`).
- **Run 1-command build + export + validate**:
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --case /input/case.json --out-dir /app/output --name apparatus --budget-seconds 780
  ```
- **Run unit tests**:
  ```bash
  python -m unittest discover -s tests -v
  ```

## Known Limitations

- Complex CAD mechanical cross-sections (e.g., threaded flange tolerances) are abstracted into P&ID unit symbols and nested `containment` assemblies.
- Spatial fallback in `edit_svg.py` requires `<text>` elements; external SVGs whose text has been converted to `<path>` outlines cannot be text-edited via DOM.


## 9. v2 实测记录

当前开发容器实测：Python 3.13.5、NetworkX 3.6.1、Shapely 2.1.2、Matplotlib 3.10.8、RDKit 2025.09.4、Biopython 1.86；Graphviz dot、Inkscape、CairoSVG、LibreOffice、Poppler、Ghostscript 可用。实际运行时必须重新探测，不应假定其他机器相同。

v2 回归覆盖：装置/P&ID、技术路线、生物学节点原语、源 SVG 保留式编辑、嵌套包含与避让、上到下布局、PDF 矢量拓扑提取、命名/数据编码、关系方向红队用例、图表 SVG 编辑。测试均使用仓库内合成 fixture，不代表组织方固定案例。

已做真实渲染检查的合成示例：SVG 含 15 个可选文本节点和 10 个分组；PNG 为 3913×1031，DPI 元数据约 300；PDF 为 1 页，Poppler 检测到字体嵌入。PNG 未嵌入 ICC profile，PDF RGB/CMYK 色彩空间未验证；不要宣称色彩空间已符合特定期刊。
