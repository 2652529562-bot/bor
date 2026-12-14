---
name: apparatus-technical-route
description: >
  Publication-grade experimental apparatus, process flowsheet, and phased technical roadmap
  workflow. Supports primary PDF/table source extraction with vector figure topology, P&ID
  apparatus primitives (reactor, pump, valve, heat exchanger, sensor, tank, numbered step,
  decision, milestone), typed material/energy/signal/recycle/waste streams, Sugiyama+Shapely
  routing (left_to_right & top_to_bottom), CJK-safe vector SVG/PNG/PDF export, and
  source-preserving SVG editing.
---

# Experimental Apparatus & Technical Roadmap Skill (v3)

## Environment Setup (one-time, non-blocking)

```bash
python3 -c "import lxml, matplotlib, PIL" 2>/dev/null || python3 -m pip install -q lxml matplotlib Pillow 2>/dev/null || true
python3 "$SKILL_DIR/scripts/inspect_env.py"
```

- Core layout/render (`build_svg.py`) is pure stdlib; `lxml`/`matplotlib`/`Pillow` only enhance SVG editing, chart, and raster-QA paths and degrade gracefully when absent.
- Optional backends are auto-detected and never hard gates: Graphviz `dot`, Shapely, OpenCV (`cv2`), `rsvg-convert`, `inkscape`, Chromium, LibreOffice, Ghostscript.

## Engineering Architecture (v2)

Use a **source-grounded typed graph → deterministic layout → vector compiler → audited export** architecture, not free-form image generation.

- **Typed graph model**: apparatus units, ports, streams, controls, stages, milestones, and relationships are distinct typed objects. Preserve direction and stream semantics; never infer a physical connection from visual proximity.
- **Layered graph layout**: bundled Sugiyama layering + barycenter crossing minimization remains the deterministic default; Shapely obstacle checks support route clearance. If Graphviz `dot` is available, it may be used as an independent layout comparator or an explicitly selected layout backend only after validating cluster/port semantics. The bundled renderer does not silently switch to Graphviz; the agent must record the chosen engine and inspect the resulting geometry.
- **Vector compilation**: SVG is the editable source of truth; text remains text, nodes/edges have stable IDs, and export files are derived from the SVG.
- **Source-preserving edit**: inventory original SVG first, modify a copy by stable IDs, compare removed/retained structure, then render and inspect.
- **Build-First, Non-Blocking QA**: `run_pipeline.py` builds SVG, exports 300 DPI PNG/PDF, auto-records `source_files`/`export_files` into `result.json`, runs OpenCV (`cv2`) pixel QA (blank-canvas & edge-clipping checks), and executes `validate_result.py` as an advisory post-build report so validation warnings never discard generated deliverables.

## Core Rules (Non-Negotiable)
1. **Primary-Source Fidelity**: Every apparatus unit, port, parameter (`badge`: e.g., `350°C`, `2.5 MPa`, `V-01`), step number (`step_num`), stream (`material`, `gas`, `energy`, `signal`, `recycle`, `waste`, `sequence`), and milestone MUST trace directly to the provided primary sources (`task.md`, PDFs, tables, or input SVG). Never invent pipes, units, or conditions.
2. **Stream & Step Semantics**: Clearly distinguish material feed/product (`material`/`feed`/`product`), gas (`gas`), recycle/reflux (`recycle`), waste/exhaust (`waste`), energy/heat (`energy`), and control/signal (`signal`) streams, plus numbered process steps (`step_num`: `1`, `2`, `3`...) matching the text.
3. **Source-Preserving Edits & Real Exports**: Always deliver real editable `.svg` (with `'Noto Sans CJK SC'` font stack so Chinese never turns into □), 300 DPI `.png`, and vector `.pdf`, and visually inspect the `.png`. When editing an existing `.svg`, NEVER redraw from scratch—use `scripts/edit_svg.py` (or `run_pipeline.py --mode edit`).
4. **Honest Uncertainty**: Record missing specs, ambiguous interfaces, or inferred links (`origin: "inferred"`) in `result.json` under `uncertainty`; never fabricate parameters.

## Budget-Safe Execution

1. Run `inspect_env.py` once. It uses module discovery/installed metadata rather than importing every heavy scientific library.
2. Read the original task, contract, and all listed sources. Freeze a minimal source-grounded graph before styling.
3. Write a draft result and SVG as soon as entities/edges are stable; do not wait for optional refinements.
4. Use `run_pipeline.py` to execute bundled Python stages in one interpreter process, avoiding repeated Python cold-start costs. External renderers retain bounded subprocess timeouts.
5. Reserve at least 10 seconds for final result/file checks. Default pipeline soft budget is 780 seconds; adjust downward if the case needs a larger finalization reserve.
6. If a step fails, use one bounded fallback. Do not retry the same failing renderer indefinitely.

## Fast 2-Step Workflow

### Step 1: Extract Primary Sources & Inspect Input
- Run `python scripts/extract_sources.py --input <source_file> -o work/extracted` on every PDF, CSV, TSV, XLSX, or JSON input.
- If editing an existing `.svg`, run `python scripts/svg_inventory.py <input.svg>` to inspect IDs and text elements.

### Step 2: Build or Edit + Export + Validate (1 Command)
- **New Apparatus / Process Flow / Technical Roadmap (`editable_relationship_schematic`)**:
  Write `result.json` following `references/output-schema.md` and `templates/diagram-spec.md`:
  - **Apparatus & Roadmap `type`s**: `reactor`/`furnace`/`column`/`vessel`, `pump`/`compressor`, `valve`/`mfc`/`regulator`, `heat_exchanger`/`condenser`/`heater`, `sensor`/`detector`/`analyzer`/`gauge`, `tank`/`reservoir`/`feed`/`waste`, `step`/`process` (with `step_num`), `decision`/`condition`/`termination`, `milestone`/`deliverable`/`objective`.
  - **Assemblies & Phases**: Use `group` + `layout.hierarchy` for apparatus modules or roadmap stages (`Phase 1`, `Phase 2`, `Phase 3`), and `rel_type: "containment"` for nested sub-assemblies.
  - **Typed Streams**: `material`, `feed`, `product`, `gas`, `recycle`, `waste`, `energy`, `signal`, `sequence`, `dependency`, `parallel`, `assembly`. Optional encoding: `stroke_width`, `color`, `fill`, `size_scale`.
  ```bash
  python scripts/run_pipeline.py --mode build --result result.json --case /input/case.json --out-dir /app/output --name apparatus --budget-seconds 780
  ```
- **Source-Preserving Edit of Existing SVG** (supports both Skill IDs and external Illustrator/Inkscape/draw.io SVGs):
  ```bash
  python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out/ --name edited -- \
    --rename-node "Old Unit=New Unit" --fill-node "Target=#fde68a" --recolor-node "Target=#b45309" \
    --set-edge-style R1=activation --title "Updated Title"
  ```
- **Optional Advisory Self-Audit** (informational warnings only, never a hard gate):
  ```bash
  python scripts/self_audit.py --result /app/output/result.json --svg /app/output/apparatus.svg
  ```


## Multi-Model Module Adaptation (多模型模块适配)
Different stages of this skill benefit from specialized model strengths:
1. **Primary-Source Extraction & Grounding (`extract_sources.py` → entities/streams)**:
   - *Best fit*: Fast structured-extraction models (e.g., Gemini Flash / DeepSeek-V3 / GPT-4o-mini).
   - *Focus*: Verbatim extraction of apparatus tags (`R-01`, `MFC-01`), operating conditions (`badge`: `350°C / 2.5 MPa`), `step_num`, and exact `source_ref` anchors with zero fabrication.
2. **Typed P&ID / Roadmap Topology & Hierarchy Planning (`result.json` graph authoring)**:
   - *Best fit*: Reasoning models (e.g., Gemini Pro / Claude Sonnet / DeepSeek-R1).
   - *Focus*: Distinguishing stream physics (`material`, `gas`, `energy`, `signal`, `recycle`, `waste`) vs. roadmap dependencies (`sequence`, `dependency`, `parallel`), selecting `left_to_right` (P&ID/process) vs. `top_to_bottom` (phased roadmap), and organizing `layout.hierarchy`.
3. **Visual & Pixel Red-Team QA (`view_file` on 300 DPI PNG + `export_diagram.py`)**:
   - *Best fit*: Multimodal vision models (e.g., Gemini Pro Vision / Claude Vision) paired with deterministic OpenCV (`cv2`) pixel audit.
   - *Focus*: Inspecting rendered PNG for P&ID icon-to-text clearance, badge-to-arrow clearance, multi-row legend wrapping, CJK rendering (`Droid Sans Fallback` / `Noto Sans CJK`), and `edge_clipped: false`.
4. **Source-Preserving SVG Refinement (`edit_svg.py`)**:
   - *Best fit*: Lightweight instruction models driving deterministic `lxml` DOM edits without redrawing from scratch.

## References
- `references/output-schema.md`, `references/scientific-relation-grammar.md`, `references/source-preservation.md`, `references/quality-checklist.md`, `references/scoring-rubric.md`, `references/exception-handling.md`, `assets/example/example.md`.
