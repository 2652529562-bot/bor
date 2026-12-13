# Scientific relation grammar

This is a semantic checklist, not a substitute for source evidence.

| Source meaning | Typed relation | Visual grammar | Must not be confused with |
|---|---|---|---|
| Activates / increases activity or expression | `activation` | directed arrow `A->B` | association, correlation, mere temporal order |
| Inhibits / suppresses | `inhibition` | blunt bar `A-|B` | activation, negative correlation unless source states inhibition |
| Physical interaction / binding | `binding` | neutral undirected connector `A--B` | activation or causal regulation |
| Contains / located within | `containment` | nested region or compartment | parallel siblings |
| Parallel / independent branches | `parallel` | same-level nodes with neutral connector or shared bracket | causal sequence |
| Upstream/downstream | `upstream_downstream` | directed arrow only if source gives order | activation unless explicitly stated |
| Temporal sequence | `temporal` | ordered connector with time labels only if sourced | causality |
| Causal effect | `causal` | directed connector only if evidence supports causation | correlation or association |

## Rules

1. Direction is encoded by semantic `from` and `to`, never inferred from page position.
2. Do not convert “associated with”, “correlated with”, “co-localized with”, “may regulate”, or “proposed to”
   into a demonstrated direct mechanism.
3. Keep evidence qualifiers: direct/indirect, positive/negative, conditional, cell/tissue context, species,
   isoform, and perturbation context.
4. Distinguish an absent edge from an unknown edge. Unknown direction is not a bidirectional edge.
5. Keep supported feedback loops. A layout algorithm may route a loop around the graph but must not delete it.
6. A visual legend must not assign biological meaning to a color unless that mapping is sourced or explicitly
   declared as a neutral visual convention.
7. Every edge must cite a source anchor; an entity source does not automatically support every edge incident
   to that entity.


## Biochemical process distinctions

| Meaning | Representation | Avoid |
|---|---|---|
| Phosphorylates substrate | `phosphorylation`, directed process arc; use process node for reaction-level detail | Automatically calling it activation |
| Ubiquitinates / acetylates / methylates | Typed modification relation or explicit modified-state node | Generic activation unless function is stated |
| Degrades / cleaves / converts | Process/consumption-production semantics where needed | Inhibitory blunt bar (that means negative regulation) |
| Represses expression | `repression` / negative regulation, blunt bar if explicitly regulatory | Confusing with degradation of protein |
| Translocates / imports / exports | Directed transport arc with source/destination compartments | Co-localization as movement |
| Co-localizes / associates | Neutral association or separate annotation | Causal arrow |
| Produces / consumes | Explicit process node when reaction participants or stoichiometry matter | Collapsing a multi-participant reaction into one vague edge |

When the source describes a biochemical event rather than a simple regulatory effect, prefer
an explicit process node with participant arcs. The simplified edge model is a visual
abstraction, not a substitute for reaction semantics.
