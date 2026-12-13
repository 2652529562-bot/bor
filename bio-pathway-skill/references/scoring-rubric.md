# Evaluation discipline (not an official scoring rubric)

This file is **not** the organizer's rubric and must not be used to predict a benchmark score.
No point weights, score threshold, mandatory self-rating, or automatic rework gate are defined here.
Use the actual case `output_contract`, task instructions, and source materials as the authority.

Review the deliverable in this order:

1. **Scientific fidelity** — every node and edge is supported by a source; causal/regulatory
   claims are not inferred from association; species, context, isoform, PTM and compartment
   are retained when relevant.
2. **Visual communication** — hierarchy is immediately legible; arrows and inhibitory bars
   are unambiguous; labels do not overlap; feedback loops and parallel branches remain visible.
3. **Biological notation** — genes/RNA and proteins are distinguished; PTM marks attach to
   the correct molecular state; complexes and compartments are not confused with causal edges.
4. **Editability and delivery** — SVG remains selectable/editable; exports are real and open;
   actual pixel dimensions/DPI and font embedding are reported rather than assumed.
5. **Traceability** — each critical edge can be followed to evidence and source anchors;
   inference, missing evidence and conflicts are disclosed.

## Action policy

- Fix a clear factual, semantic, rendering, or file-integrity defect when the correction is
  supported and low-risk.
- For ambiguous biology or conflicting sources, preserve the uncertainty and continue.
- Do not restart a finished diagram merely because an internal checklist says "review".
- Do not optimize to this checklist at the expense of the case contract or source truth.
- Report only tests actually run and files actually generated.
