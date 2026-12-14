---
name: paper-to-ppt-forge
description: Convert a scientific paper or starting deck into an audience- and time-constrained academic presentation with native editable PPTX slides, preserved master/layout templates, figure extraction and cropping, complementary speaker notes, page-level evidence mapping, and rendered PDF/PNG visual verification.
---

# Paper to Academic Presentation (`paper-to-ppt-forge`)

Transform a research paper (PDF/text/tables) or adapt an existing `.pptx` deck into an audience- and time-budgeted, evidence-traceable, editable native `.pptx` with PDF/PNG previews and speaker notes.

## Core Rules
1. **Primary Files Are Ground Truth**: Read `/input/case.json`, `task.md`, extracted PDF text, CSV/XLSX tables, and real `.pptx`/`.potx` files. Never invent metrics, units, sample sizes, or figure numbers.
2. **Audience & Duration Structure (Assertion-Evidence)**: Match slide arc and density to `$SKILL_DIR/references/audience_profiles.json` for the exact audience, `max_seconds`, and `max_slides`. Use one clear **assertion headline** per slide backed by concrete evidence.
3. **Evidence Traceability**: Map claims/data to `sources[]` (`file` + `locator` + `evidence_kind`: `experimental_data` | `schematic_diagram` | `prior_work`).
4. **Preserve Templates & Starting Slides**: Inspect `.pptx`/`.potx` first; build inside real layouts/placeholders (`mode: "new"`) or use `keep_slides` + targeted `edits` (`mode: "edit"`).
5. **Complementary Speaker Notes**: Put delivery guidance, figure walkthrough, transitions, caveats, and Q&A in `notes` — never parrot slide bullets verbatim.

## 3-Step Workflow

```bash
export SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
[ -d "$SKILL_DIR/scripts" ] || export SKILL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" && pwd)"
mkdir -p /app/work /app/output
```

### Step 1 — Intake (PDFs, Figures, Tables & Template Inventory)
```bash
python3 "$SKILL_DIR/scripts/paper_intake.py" inspect --input-dir /input --work-dir /app/work
```
Read `/app/work/intake_summary.md`, `/app/work/template_inventory.json`, and `/app/work/pdf_text_*.json`. If a multi-panel or vector PDF figure needs a clean crop:
```bash
python3 "$SKILL_DIR/scripts/paper_intake.py" crop /input/paper.pdf /app/work/crops/fig2.png --page 2 --rect 60 90 540 350 --dpi 220
```

### Step 2 — Author `slide_plan.json` & Run 1-Command Pipeline
Consult `$SKILL_DIR/references/slide_plan_guide.md` and `$SKILL_DIR/references/audience_profiles.json`, write `/app/work/slide_plan.json`, then run:
```bash
python3 "$SKILL_DIR/scripts/run_pipeline.py" \
  --plan /app/work/slide_plan.json \
  --out-dir /app/output \
  --work-dir /app/work \
  --case /input/case.json \
  --dpi 150
```
This single command deterministically generates `presentation.pptx`, `slide_evidence_map.json`, `speaker_notes.md`, `preview/presentation.pdf`, `preview/slide-*.png`, `preview/contact_sheet.png`, `render_audit.json`, and `result.json`.

### Step 3 — Visual Audit & Refinement
Check `/app/output/render_audit.json` (`verdict != "FAIL"`, zero severe overlaps/clipping) and visually inspect `/app/output/preview/contact_sheet.png` (and individual `slide-*.png` when dense). Fix any crowding/overlaps in `slide_plan.json` and re-run `run_pipeline.py`.

## Fallbacks & Recovery
- **Scanned/image-only PDF (`needs_ocr`)**: Run `tesseract` on `/app/work/pdf_pages/*.png` and note OCR in `uncertainties`.
- **Missing `soffice` renderer**: `run_pipeline.py` still outputs complete `.pptx`, `slide_evidence_map.json`, `speaker_notes.md`, and `result.json` (`status: "partial"`) without crashing.
- **Encrypted/missing inputs**: Never fabricate; emit verified partial outputs and log gaps.
