# Capability-based model routing

Use different model capabilities for different subtasks when the host environment actually
offers them. Do not assume a named external model, API key, GPU, or network service exists.
If model routing is unavailable, execute the same roles sequentially with the strongest
available reasoning-capable model and keep the deterministic scripts as independent checks.

| Subtask | Preferred capability | Required output / guardrail |
|---|---|---|
| Read paper figures, pathway cartoons, microscopy labels | Vision-language model with high-resolution image/PDF support | Candidate entities/arcs plus exact figure/panel/caption anchors; flag illegible content |
| Extract mechanism from text/tables | Strong scientific reasoning model | Atomic evidence claims; separate direct evidence, inference, and unknown |
| Resolve biology/nomenclature | Domain-capable reasoning model; source/ontology lookup if available | Species, gene/protein distinction, isoform, PTM site, compartment; never normalize away context |
| Design layout and visual hierarchy | Strong visual-design / multimodal model | A layout brief only; no rewriting of biological facts for visual convenience |
| Implement or debug SVG/Python | Code-specialized model | Minimal deterministic changes; tests and reproducible commands |
| Independent red-team review | A second model or fresh-context reviewer | Check semantics against evidence and rendered figure; do not reuse the author model's self-score |

## Model selection policy

1. Choose by capability, not brand or leaderboard rank.
2. A model that reads figures well is not automatically reliable at causal biology.
3. A coding model must not adjudicate scientific truth.
4. The reviewer should receive the source, structured graph, and rendered image, not only the author's summary.
5. If only one model is available, use separate extraction, synthesis, and adversarial-review passes and explicitly state that they are not independent model votes.
6. Never claim a model was used unless it was actually available and invoked in the run.
