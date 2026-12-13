---
name: scientific-diagram
description: >
  Source-grounded generation and editing of scientific relationship schematics, mechanism diagrams,
  process diagrams, and source-data-driven charts. Prioritizes existing editable SVG preservation,
  evidence-linked entity/relation extraction, exact data-to-legend mapping, and verified SVG/PNG/PDF
  deliverables. Use for scientific-diagram tasks where scientific correctness and editability matter.
---

# Scientific Diagram Generation & Editing

## Mission and non-goals

Turn the supplied scientific materials into a scientifically faithful, independently reviewable,
editable figure and the requested export files. The source files and the case's `task.md` are the
authority. Never infer scientific facts from a filename, topic label, familiar pathway, or general
domain knowledge. Do not calculate statistics, choose statistical tests, write manuscript prose,
or beautify an image at the expense of meaning.

## 0. Runtime contract (mandatory)

- Read `/input/case.json`, `/input/task.md`, and **every actual source file** before deciding what to draw.
  Do not assume a PDF has extracted text or that a filename describes its contents.
- Read `environment/resources.yaml` if present. Probe actual executables/libraries; do not claim a tool,
  font, renderer, or output exists until verified.
- Work only in `/app/work` for scratch/intermediate files and `/app/output` for final deliverables.
- Preserve `case_id` exactly. Preserve **every required field and nesting rule in the original
  `case.json.output_contract`**. Treat the contract as a schema, not as optional guidance. Add fields
  only when permitted; never replace the contract with this Skill's preferred schema.
- The platform owns benchmark traces, model/runtime metadata, whiteboards, and scores. Never fabricate
  them. Do not create formal test cases or precomputed answers.

## 0.5 Completion-first execution policy (critical under the 900s / 64-request budget)

**Optimize for a complete, inspectable deliverable before optional rigor.** The platform evaluates the
actual artifacts and status, not the length of the reasoning or the number of checks described.
A polished plan with no complete editable figure is a failed trade-off.

### Hard budget

- Treat 900 seconds as a hard wall-clock deadline and 64 model requests as a hard ceiling.
- Plan for **at most 36 model requests**; reserve the remainder for retries, tool failures, and final
  contract repair. Batch related source inspection and reasoning into single requests where possible.
- Do not spend requests narrating progress, repeatedly restating the task, or asking for confirmation
  when the source and contract already determine a safe action.
- Do not run optional format exports, broad literature searches, or elaborate design exploration unless
  the case explicitly requires them.

### Time gates (relative to task start)

1. **T+0–90s: contract and inventory.** Read case/task and resources manifest; list every supplied
   source; identify required outputs and the requested edit/create mode. Probe tools once, not repeatedly.
2. **T+90–240s: minimum evidence extraction.** Inspect all supplied files at least enough to identify
   their type and relevance. Deep-read the primary source passages, target figure/panel and relevant
   data sheet. Record unresolved items instead of spending the budget chasing low-impact details.
3. **By T+300s: freeze the minimum viable scientific specification.** Create compact entity/relation/data
   ledgers with source anchors. Resolve only high-impact ambiguities; mark the rest explicitly.
4. **By T+480s: first complete editable artifact.** Produce an editable SVG (or preserve/edit the supplied
   editable source) with all required panels, labels, relationships, and legend. Do not postpone this
   milestone for perfect prose or exhaustive auditing.
5. **By T+600s: first usable export and result record.** Export the required primary preview (PNG or PDF
   as specified) and write `/app/output/result.json` with the exact original contract fields, case_id,
   real file paths, evidence, status and uncertainties. Save a human-readable audit sheet if time allows.
6. **T+600–760s: targeted QA and repair.** Inspect the actual preview at fit and detail scale. Fix only
   high-impact scientific errors, missing required elements, clipping, broken fonts, and contract errors.
7. **T+760–840s: final validation.** Run contract/file checks once, confirm all referenced files exist and
   can be opened, then update result.json with actual check outcomes.
8. **T+840–900s: protected completion buffer.** Do not start a new optional feature or major redesign.
   Re-run only a failed essential export/validation and ensure the final result record is present.

### Priority order when time is running out

P0 — exact case_id/output_contract; primary editable source; all required scientific entities and
relationships; actual source grounding; at least one required, openable export; result.json.

P1 — source-preservation comparison; evidence ledger; legend/data mapping audit; visual inspection;
change log; second required export.

P2 — optional EPS/TIFF variants, elaborate layout refinements, exhaustive font/color-profile checks,
extra documentation, cosmetic polish. P2 must never displace P0.

### Completion checkpoint and status discipline

- At the first stable point after the graph is validated, write a **draft** result.json and save the
  editable source. Replace/update it as work progresses; never wait until the final minute to create it.
- A draft record must still obey the original output_contract. If the contract cannot be satisfied yet,
  preserve its exact shape and set honest status/limitations using allowed fields; do not invent a new
  schema to make a draft easier.
- Do not label the case `partial` merely because optional checks are unverified if all required outputs
  and scientific content are complete. Conversely, do not label it `success` when a required artifact,
  material relationship, or contract field is missing.
- Do not spend time trying to make every secondary check green before the primary figure exists.
- If a tool fails, switch once to the simplest verified fallback (e.g. SVG + available renderer). Record
  the fallback and its limitation; do not retry the same failing route repeatedly.
- Use a single compact internal ledger rather than repeatedly rewriting large narrative summaries.

## 1. Decide whether to edit or create (high priority)

Classify the work order before drawing:

1. **Source-preserving edit**: an editable SVG/PDF/PPTX/diagram source is supplied and the task asks
   to edit, revise, or preserve it. This is the default for `editable_relationship_schematic`.
   Inventory the source first. Make a copy, change only requested objects, and retain untouched IDs,
   groups, definitions, styles, geometry, and embedded assets. Do not redraw the whole figure merely
   because rebuilding is easier.
2. **New construction**: no editable source exists, or the task explicitly requests a new figure.
   Build from the extracted entity/relation specification.
3. **Hybrid**: retain the original figure as the base and add/replace only the requested elements.
   Keep a clear record of retained, changed, added, and removed elements.

If the target object cannot be mapped unambiguously to an SVG element or source region, do not guess:
record the ambiguity, preserve the original, and return `partial` with a precise question/limitation.

For source-preserving work, run:
```bash
python scripts/svg_inventory.py /path/to/source.svg -o /app/work/source_svg_inventory.json
```
After editing, inventory the output and compare it with the source:
```bash
python scripts/svg_inventory.py /app/output/diagram.svg \
  --compare /path/to/source.svg -o /app/work/svg_preservation_report.json
```
A successful preservation check means untouched source IDs/layers remain present; it does not by itself
prove scientific correctness.

## 2. Source extraction and evidence ledger

Create a source ledger before constructing the figure. Assign stable IDs (`S1`, `S2`, …) to the actual
files and record file path, file type, version/date if stated, and relevant page/table/figure.

- PDF: extract page text and figure/table captions; inspect the actual rendered page/figure image when
  a relation, symbol, direction, compartment, or label depends on visual evidence. A caption is not a
  substitute for the figure. Record PDF page numbers and exact local anchors.
- CSV/TSV/XLSX/JSON: inspect headers, all relevant rows, units, missing values, and sheet names.
  Never silently use only a preview when the full table is available. Preserve raw values and precision.
- Existing SVG: inventory IDs, groups, text, defs, styles, links, and viewBox before editing.
- Text/Markdown: preserve exact wording and paragraph/section anchors.
- Distinguish the original source from OCR, parsed intermediates, and generated previews.

For each scientific claim used in the figure, create an evidence item with:
`evidence_id`, `source_id`, `claim`, `kind` (`reported` or `inferred`), `anchor`, and a short
verbatim excerpt or exact value. Quotes must actually occur in the source. If the source is visual,
identify page + figure panel + visual feature; do not invent a textual quote.

## 3. Build a typed scientific graph before drawing

Create an explicit entity table and relationship table. Never draw directly from free-form prose.

### Entity record

At minimum: `entity_id`, exact `label`, `type`, `group`/compartment, `role`, `source_ref`,
`origin`. Preserve species, capitalization, isoform, mutation, localization, and qualifiers exactly
when present. Do not expand abbreviations unless the source does so.

### Relationship record

At minimum: `rel_id`, `from`, `to`, `rel_type`, `direction`, `label`, `source_ref`, `origin`.
`from` and `to` are semantic endpoints, not a guessed left/right position. Use the following grammar:

- activation: `A->B` (arrowhead at B)
- inhibition: `A-|B` (blunt bar at B)
- binding/association: `A--B` unless the source explicitly indicates directionality
- containment: parent contains child; represent as a nested/group boundary, not an ordinary causal arrow
- parallel: same-level relationship; use a neutral connector or explicit grouping, not an activation arrow
- causal / upstream_downstream / temporal: directed only when the source supports the direction
- bidirectional: `A<->B` only when explicitly supported

The relation type and direction must agree. If the source says “associated with”, do not upgrade it to activation,
causation, or direct binding. Distinguish direct from indirect effects, physical interaction from functional
regulation, and demonstrated mechanism from proposed model. Do not add common pathway members.

### Ambiguity protocol

For each relation, classify evidence as:
- `reported`: explicitly stated or unambiguously shown in the source;
- `inferred`: a minimal interpretation needed to connect the figure, clearly labelled and listed in
  `uncertainty.inferred`;
- `missing`: direction/type/endpoint cannot be determined;
- `conflict`: sources disagree.

Do not resolve source conflicts using outside knowledge unless the task explicitly asks for research.
Prefer the source hierarchy stated in `task.md`/`case.json`; otherwise preserve both claims and mark
the conflict. Never turn an uncertain edge into a solid arrow.

### Pre-render graph checks

Before SVG generation, check:
- all IDs unique; every relationship endpoint exists;
- no ungrounded entity, edge, label, number, unit, mutation, concentration, or time point;
- activation/inhibition direction consistency;
- containment hierarchy is acyclic and does not flatten parent/child into siblings;
- parallel entities remain at the same hierarchy level;
- temporal/causal order matches the source;
- cycles are retained only when explicitly supported (feedback loops are not silently removed);
- no edge is duplicated unless the source distinguishes its mechanism/context.

If any high-impact scientific relation is unresolved, do not silently draw it as fact.

## 4. Layout and visual encoding

Choose layout from the scientific semantics, not from aesthetics:
- compartments and containment → nested regions / bounded compartments;
- causal or temporal sequence → directional lanes with explicit start/end;
- parallel branches → aligned sibling nodes;
- feedback → a visible return path with a distinct route;
- multiple panels → preserve panel labels and source order.

Use semantic node shapes only where they improve interpretation and are consistent across the figure.
Do not rely on color alone: use arrowhead, line style, labels, shape, and/or pattern redundantly.
Keep labels short but scientifically exact. Preserve units and qualifiers. Avoid overlapping labels,
crossing connectors through nodes, arrows terminating inside node text, and legend collisions.
For small-print output, prioritize readable type and line weight over fitting more decoration.

A layout algorithm may propose positions; it must never change the graph. The rendered SVG must be
generated from the validated graph, not used as a substitute for it.

## 5. Existing SVG edit path

For source-preserving edits:
1. Inventory source SVG and identify exact target IDs/text/regions.
2. Record a baseline of all source element IDs, top-level layer IDs, defs IDs, text strings, and viewBox.
3. Make the smallest possible edit. Preserve all untouched objects and styling. Do not convert text to paths.
4. Re-inventory and compare. Investigate any lost IDs, defs, groups, links, or text; restore them or disclose
   the loss and downgrade status.
5. Render the edited source and visually compare before/after. Confirm that only requested scientific
   changes occurred.
6. Record source hash, output hash, changed IDs, retained IDs, removed IDs (if any), and the reason for
   each change in `change_record`.

`edit_svg.py` supports targeted text/color/edge-label changes. It is not a general geometry editor. If
the requested edit requires geometry or path modification that the script cannot safely perform, use a
verified SVG-aware editor if available; otherwise preserve the original and report the limitation rather
than pretending a text replacement completed the task.

## 6. New SVG construction path

For new relationship/mechanism/process diagrams:
```bash
python scripts/build_svg.py --result /app/output/result.json -o /app/output/diagram.svg
```
For data charts:
```bash
python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg
```
Use chart values copied from the actual source data, not values recomputed or invented by the model.
The table's row/column labels, units, series, categories, order, and missing values must remain aligned.
Use `legend_mapping` only when it corresponds one-to-one with actual source categories/series. If the source
provides no mapping, state that the palette is a visual convention, not source-defined meaning.

For `editable_relationship_schematic`, use the actual biological source(s) designated for `figure03`
in `task.md` as the primary authority. Read the figure and its caption together with the relevant text.
If actual chart data are supplied separately, use those exact data files for chart construction. Do not
infer biological facts from the task label.

## 7. Export, visual QA, and compliance

Read the export requirements from `output_contract` and `task.md` first. Do not assume 300 DPI if another
value/size/color space is required. If no target is specified, create SVG + PNG (300 DPI) + PDF as practical
defaults and clearly label them as defaults.

Run the actual exporter:
```bash
python scripts/export_diagram.py /app/output/diagram.svg \
  --png /app/output/diagram.png --pdf /app/output/diagram.pdf \
  --eps /app/output/diagram.eps --tiff /app/output/diagram.tiff \
  --dpi 300 -o /app/work/export_report.json
```
Then inspect the real PNG/PDF preview. Check:
- canvas size, crop, panel completeness, clipping, text overflow, overlap, contrast and legibility;
- scientific arrow endpoints and direction, line types, compartment boundaries, labels and panel IDs;
- legend item count, label, color/shape mapping, series/category order, and units;
- SVG has selectable `<text>` and meaningful `<g id>` layers;
- PNG actual dimensions and embedded DPI metadata, not just the requested command-line value;
- PDF opens and is vector where expected; check font embedding with available PDF inspection tools.
Do not claim font embedding, CMYK, EPS compliance, or journal compliance unless directly verified.
If a requested property cannot be checked, report `not_verified`, not `pass`. Request EPS/TIFF only when
the case contract or target venue requires them; the exporter supports EPS via Inkscape/Ghostscript and
TIFF via an actual PNG render plus lossless TIFF packaging. Verify embedded fonts/color profile separately.

Re-export after every source edit. Never modify only the PNG while leaving the SVG stale.

## 8. Output contract and provenance

`/app/output/result.json` must:
- contain the exact original `case_id`;
- satisfy all fields/constraints in `case.json.output_contract`;
- include the requested main result, source/evidence anchors, status, uncertainty, and change records;
- list only files that actually exist;
- distinguish source files from generated editable files and export files;
- record the actual export engine, dimensions, DPI metadata, fonts, color space, and checks when available;
- record source version/hash and every meaningful change;
- report missing materials, conflicts, inferred claims, unverified checks, and partial work honestly.

Do not use a hard-coded output schema when the case contract differs. If the contract requires a nested structure, preserve it exactly. Do not drop unknown contract fields while adding diagram-specific metadata.

Also write `/app/output/diagram.md` as a concise human-readable audit sheet: entity table, relation table, evidence map, layout rationale, file list, QA findings, uncertainty, and change log.

Status:
- `success`: requested scientific figure and all required editable/export artifacts exist, critical claims are grounded, and required checks pass.
- `partial`: a usable artifact exists but an important scientific claim, requested edit, export property, or validation remains unresolved.
- `failed`: no defensible artifact can be delivered.
A passing script is not proof of scientific correctness. Scientific correctness requires source-grounded review.

## 9. Final execution sequence (completion-first)

Follow the time gates in §0.5. The operational sequence is:

1. Read `/input/case.json`, `/input/task.md`, `environment/resources.yaml`, and inventory every actual
   supplied source file. Identify required output fields and file formats immediately.
2. Choose source-preserving edit, hybrid, or new construction. Do not rebuild an editable source by default.
3. Extract the minimum sufficient evidence from the primary source, target figure/panel, and actual data.
   Batch inspections; record unresolved secondary details rather than over-investigating.
4. Build and validate the entity/relation/data ledger. Never invent entities, direction, values or units.
5. Save the first valid result record and editable source as soon as the validated specification exists.
6. Produce the complete required figure and at least the required primary export before optional polishing.
7. Inspect the actual rendered output; fix scientific errors and blockers before cosmetic details.
8. Run the contract/file validator once after all required files exist; repair any P0 failures.
9. Update result.json with actual source anchors, artifact paths, checks, uncertainty and change records.
10. Use remaining time only for P1/P2 improvements in that order. Stop optional work at T+840s.

The final response must state what was actually completed, what remains unverified, and where each
artifact is located. Never substitute a plan, synthetic test, self-audit result, or claimed score for
actual case execution.
