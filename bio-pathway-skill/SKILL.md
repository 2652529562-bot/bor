---
name: scientific-diagram
description: >
  Evidence-constrained biological mechanism and pathway diagram workflow. Uses an atomic
  evidence graph, SBGN-inspired semantic annotations, biological context preservation,
  feedback-aware layered layout, editable SVG compilation, source-preserving edits,
  and independent structural/biological QA with non-blocking advisory reports.
---

# Biological Mechanism & Pathway Skill (v15.0.0)

## Mission

Produce scientifically faithful, visually legible, editable biological mechanism and pathway
figures. Optimize the delivered artifact, not an invented self-score. The case's `task.md`,
`case.json`, `output_contract`, and supplied primary sources always outrank this Skill.

## Architecture

**Source material → atomic evidence ledger → typed biological graph → constrained layout →
editable SVG compiler → real PNG/PDF export → independent advisory audits.**

The LLM interprets scientific claims; deterministic code handles reproducible structure,
rendering, export, and checks. Do not ask a renderer to decide biology, and do not ask a
self-audit score to decide whether to deliver.

## Non-negotiable scientific rules

1. Every biologically meaningful node/edge must be supported by supplied evidence or be
   explicitly marked `origin="inferred"` and registered in `uncertainty.inferred`.
2. A `source_ref` is a locator, not proof. Prefer `evidence_refs` linking an entity/edge to
   atomic evidence records. Never fabricate quotes, page/paragraph/table anchors, identifiers,
   gene symbols, PTM sites, or measurements.
3. Preserve species, cell/tissue, stimulus, perturbation, dose/time, isoform, compartment,
   and evidence qualifiers whenever the source supplies them.
4. Binding/association ≠ activation; phosphorylation ≠ activation; expression ≠ protein
   activity; degradation ≠ inhibition; co-localization ≠ transport; correlation ≠ causation.
5. Preserve feedback loops. Layout may route a cycle around nodes but must not delete its edge.
6. Distinguish genes/promoters/RNA (italic convention) from proteins (upright). Do not attach
   protein PTM badges to genes or nucleic-acid nodes.
7. A visual convention (color/shape) must be declared as a convention, not presented as
   sourced biological meaning.
8. When editing an existing SVG, inventory and preserve source structure; do not redraw it
   unless the task explicitly requests reconstruction.

## Capability-based model roles

Consult `references/model-routing.md`. Use a vision-capable model for figure reading, a strong
scientific reasoning model for evidence/causality, a code-specialized model for scripts, and
a separate reviewer for red-team review **only when those capabilities are actually available**.
Do not claim model switching or external lookups that did not occur. If only one model is
available, run extraction, synthesis, and adversarial review as separate passes and disclose
that they are not independent model votes.

## Workflow

### 1. Inspect the task and environment

- Read the complete task, `case.json`, `output_contract`, and every supplied source.
- Run `python scripts/inspect_env.py -o work/env_report.json`.
- Use available PDF/table/SVG extraction tools. Do not assume packages or external services.
- For PDFs, inspect both extracted text and relevant page/figure images; captions alone may not
  expose arrow direction or panel-specific context.

### 2. Build an atomic evidence ledger

For each claim, record:
- `evidence_id`, `source_id`, `claim`, `kind`, `anchor`, `quote` or visual description;
- species/cell/tissue/condition and evidence qualifier if present;
- whether the claim is directly reported, inferred, missing, or conflicting.

An entity/edge should use `evidence_refs: ["E01"]` and a source-native `source_ref` where
possible. One source can support several distinct claims; do not reuse one vague citation
for every edge. See `references/biological-evidence-model.md`.

### 3. Construct the typed graph

- Separate molecular entities, modified states, complexes, compartments, processes, and
  phenotypic outcomes.
- Use typed relations from `references/scientific-relation-grammar.md`.
- Use explicit process/reaction nodes when the source describes substrate → reaction →
  product, multi-substrate chemistry, cleavage, synthesis, or stoichiometry.
- Keep `activation`, `inhibition`, `binding`, `phosphorylation`, and `expression` distinct.
- Preserve context-specific parallel branches and feedback edges.
- Use `references/output-schema.md` as a compatibility guide only; the case contract wins.

### 4. Choose visual grammar and layout

- Choose `left_to_right` for canonical cascades; `top_to_bottom` for vertical signaling or
  transcriptional cascades; use radial only when the source itself is hub-and-spoke.
- Use compartments only when source-supported. Membrane/nuclear-envelope decorations must
  not imply unsupported localization.
- Use consistent arrowheads: activation/process flow vs inhibitory blunt bar vs neutral
  binding/association.
- Use dashed/low-opacity edges only for explicit proposed/inferred claims.
- Prefer SBGN-inspired classes in `references/sbgn-profile.md`; do not claim full SBGN-ML
  conformance from SVG annotations alone.
- The native Sugiyama/barycenter layout remains deterministic. Graphviz `dot` is available
  in some environments as an independent layout comparator; do not silently change backends
  or discard feedback edges to make a DAG.

### 5. Build, export, then audit

New pathway:
```bash
python scripts/run_pipeline.py --mode build --result result.json --out-dir out --name pathway
```

Chart:
```bash
python scripts/run_pipeline.py --mode chart --result result.json --out-dir out --name chart
```

Existing SVG:
```bash
python scripts/run_pipeline.py --mode edit --svg input.svg --out-dir out --name edited -- \
  --rename-node "Old=New"
```

The pipeline builds first. Export and structural/biological audits happen after build.
Validation findings are advisory and **must not block or erase already-generated deliverables**.
A genuine builder failure remains a build failure. If PNG/PDF export fails, retain the SVG and
report exactly which formats are missing.

Optional independent reports:
```bash
python scripts/validate_biology.py result.json -o out/pathway.biology_audit.json
python scripts/self_audit.py --result result.json --svg out/pathway.svg
```

### 6. Visual and scientific red-team review

Inspect the actual rendered PNG at full resolution and at presentation size. Check:
- no clipped labels, overlapping nodes, hidden arrowheads, edge-label collisions, or legend
  intrusion;
- arrow direction and blunt-end semantics match the structured graph;
- feedback loops remain present and readable;
- compartments, nested complexes, PTM badges, and gene italics are correct;
- every critical edge is evidence-linked and context has not been stripped;
- PNG/PDF really open; report measured dimensions, DPI metadata, fonts, and color profile
  verification status separately.

If a reviewer finds a clear supported defect, patch only that defect and rerun relevant tests.
Do not force rework for subjective preferences or a self-invented score threshold.

## References

- `references/output-schema.md`
- `references/scientific-relation-grammar.md`
- `references/biological-evidence-model.md`
- `references/sbgn-profile.md`
- `references/model-routing.md`
- `references/source-preservation.md`
- `references/quality-checklist.md`
- `references/scoring-rubric.md` (explicitly non-official)
- `references/exception-handling.md`
- `assets/example/example.md`
