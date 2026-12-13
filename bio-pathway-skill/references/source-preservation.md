# Source-preserving SVG editing

For an edit task with a supplied editable source, the source artifact is the base object. Do not rebuild it
from a graph unless the work order explicitly requests a redraw.

## Baseline and post-edit evidence

Use `scripts/svg_inventory.py` before and after editing. It records:
- SHA-256 of the file;
- element IDs and duplicate IDs;
- group/layer IDs and defs IDs;
- selectable text strings;
- root width, height, and viewBox;
- embedded image references and external links.

The comparison report lists retained, added, and removed IDs/layers/defs. Removed source IDs are not
automatically wrong (a requested deletion may be intentional), but each must be explained in `change_record`.
Any unexplained loss of defs, groups, text, or image references is a failure requiring restoration or
explicit partial status.

## Editing discipline

- Work on a copy. Never overwrite the sole original source.
- Prefer stable IDs over broad text replacement.
- Apply the smallest possible edit; do not normalize/reformat unrelated SVG if avoidable.
- Keep text as `<text>`/`<tspan>` where possible.
- Preserve `viewBox`, aspect ratio, clip paths, masks, filters, gradients, markers, CSS, and embedded assets.
- After editing, render both source and output. Compare the requested region at equal scale.
- Record source/output hashes and exactly which IDs were changed.
- A preservation report is structural evidence only. It cannot prove that the changed science is correct.

## Limitation

The bundled `edit_svg.py` handles targeted text, edge-label, and node-color changes. It does not safely
support arbitrary path geometry, group transforms, or complex panel reconstruction. For those tasks use
an installed SVG-aware editor only if it is available and verified. Otherwise do not claim the requested
edit was completed.
