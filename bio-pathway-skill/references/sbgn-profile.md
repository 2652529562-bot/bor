# SBGN-inspired semantic profile (not full SBGN-ML conformance)

The renderer writes `data-sbgn-class` annotations into SVG nodes so that downstream tools
and reviewers can identify the intended biological glyph class. This is a lightweight
semantic profile, **not a claim of complete SBGN Process Description compliance** and not
an SBGN-ML exporter.

| Internal entity type | Suggested SBGN PD class | Important constraint |
|---|---|---|
| protein / kinase / enzyme / receptor | macromolecule | Preserve protein state and compartment |
| complex | complex | Prefer nested members only when membership is supported |
| gene / promoter / RNA | nucleic acid feature | Distinguish DNA feature from RNA species |
| molecule / ligand / metabolite / ion / drug | simple chemical | Do not imply chemical identity from a generic label |
| process / step / reaction | process | Use explicit process nodes for reaction semantics when needed |
| phenotype | phenotype | Outcome, not a molecular species |
| organelle / cell / compartment | compartment | Compartment membership is not a causal edge |

## Arc semantics

- Activation/inhibition are regulatory claims; use distinct arrowhead vs blunt-end semantics.
- Binding/association is not a regulatory arrow.
- Phosphorylation, ubiquitination, cleavage, degradation, transport, and synthesis are
  biochemical processes. For reaction-level detail, represent process nodes and connect
  participants with the appropriate consumption/production/modulation semantics rather than
  collapsing every event into a simple protein-to-protein arrow.
- Dashed/low-opacity edges mean uncertain or proposed only when the source/evidence model
  explicitly says so; they are not generic decoration.

For publication or exchange workflows that require standards conformance, validate/export
with a dedicated SBGN implementation and a formal SBGN-ML validator. The current package
only provides class annotations and a compatible visual vocabulary.
