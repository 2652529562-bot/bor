# Biological evidence model

## Principle: represent claims, not just named entities

A pathway edge is a biological claim. A source mentioning two proteins does not, by itself,
support a direct interaction, activation, inhibition, or causal edge between them.

Preferred representation:

- `sources[]`: source identity and file/type metadata.
- `evidence[]`: one atomic, reviewable claim per evidence item.
- `entities[]` / `relationships[]`: diagram objects, each with `evidence_refs: ["E01"]`
  where possible, plus the source-native `source_ref` anchor.
- `context`: species, cell/tissue, stimulus, perturbation, dose/time, subcellular location,
  isoform, and experimental condition when supplied by the source.
- `origin`: `reported` or `inferred`; inferred claims must appear in `uncertainty.inferred`.

`source_ref` is a locator, not proof. Prefer a stable evidence ID and a quote/snippet or
table/figure anchor. Never fabricate page, paragraph, table-row, DOI, PMID, or quote text.
If the source is a figure, distinguish what is visually depicted from what its caption/text
explicitly asserts.

## Biological distinctions that must survive abstraction

1. **Physical interaction vs regulation**: binding/association is not activation.
2. **Phosphorylation vs activation**: phosphorylation is a biochemical modification;
   its functional effect may be activating, inhibitory, neutral, or context-dependent.
3. **Expression vs protein abundance/activity**: transcriptional regulation does not directly
   imply protein activation.
4. **Degradation vs inhibition**: degradation is a process/outcome, not an inhibition glyph.
5. **Localization vs transport**: co-localization is not translocation; movement needs a
   source-supported direction.
6. **Correlation vs causality**: association, co-expression, and temporal order do not prove
   direct causation.
7. **Feedback**: preserve supported cycles. Do not remove feedback edges to make a DAG.
8. **Context specificity**: retain species, tissue/cell, stimulus, perturbation, time, dose,
   isoform, and compartment when the source limits a claim.

## Evidence strength

Use source-grounded labels such as `direct`, `perturbation_supported`, `observational`,
`proposed`, or `unknown` only when justified by the material. Do not convert these labels
into fabricated numeric confidence. `origin=inferred` is an uncertainty flag, not a
probability.

## PTM representation

A PTM badge on a protein denotes a modified protein state only when the source supports it.
For complex multi-site biology, use distinct state entities (e.g. `AKT1_pS473`) or explicit
site metadata rather than placing a generic `P` on a gene or on every protein node.
Keep kinase-to-substrate phosphorylation distinct from the downstream functional effect.

## Missing and conflicting evidence

Do not fill a missing edge from textbook knowledge unless the task explicitly requests
background expansion. If multiple sources conflict, preserve both claims with context and
record the conflict; do not silently choose the most familiar pathway model.
