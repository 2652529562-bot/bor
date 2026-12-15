# `slide_plan.json` Quick Reference

Author `slide_plan.json` from the inspected source inventory. `paper_intake.py scaffold --work-dir /app/work --out /app/work/slide_plan.draft.json` is an optional drafting aid, not a required first step; its generic narrative and `unclassified` sources require review before use.

## Top-Level Fields
- `mode`: `"new"` (with optional `template` `.pptx`/`.potx`, or clean 16:9 fallback) or `"edit"` (requires `starting_deck` `.pptx`, optional `keep_slides: [1, 3, ...]`).
- `audience` (`domain_specialist` | `interdisciplinary` | `committee_defense` | `executive_industry`) & `max_seconds` & `max_slides`: hard-checked against budget.
- `sources`: `[{"id": "S1", "file": "paper.pdf", "locator": "p.2, Fig. 1", "evidence_kind": "experimental_data", "evidence_excerpt": "Short verbatim source sentence or exact table row supporting the slide claim."}]`. The excerpt is an audit bridge, not permission to copy long source text; missing excerpts produce explicit warnings.
- `slides[]`: each slide has `id`, `role`, `layout` (or `slide` in `edit` mode), `title` (Assertion-Evidence claim sentence), `seconds`, `evidence: ["S1"]`, `notes: {"guide": "...", "transition": "...", "questions": ["..."]}`.

`id` is required for each slide and source. Element IDs are optional and are assigned deterministically when omitted. Intake-generated sources are deliberately marked `unclassified`; inspect the source and assign the final evidence kind before building. The builder rejects `unclassified` sources when they are used to support a slide, preventing automatic figure anchors from being treated as empirical evidence.

## Slide Body & Visual Elements
- **Title slide**: `subtitle: "..."` (or `placeholders: [{"idx": 1, ...}]`).
- **Content bullets**: `body_placeholder: 1` + `bullets: [{"lead": "Key point:", "text": "...", "source_ref": "S1"}]` (auto-scaled for CJK & density; `**bold lead:**` supported).
- **Convenience aliases**: slide-level `body` / `content` can stand in for `bullets`; `note` / `speaker_notes` can stand in for `notes`; `subtitle` and `bullets` are accepted directly. Canonical fields take precedence if both are present.
- **Element text aliases**: `body` / `content` can stand in for `text`; `bullets`, `items` or `points` can also provide text lines.
- **Targeted `edit` mode**: `edits: [{"find": "old text", "replace": "new text"}]` (optional `shape_id`, `before`/`after` also accepted; cross-run safe).
- **Positioning (`elements[]`)** — provide **`zone`** (recommended, auto-scales to canvas), `box_inches: [left, top, width, height]`, or `placeholder`:
  - Semantic `zone`s: `"full"`, `"left"`, `"right"`, `"top"`, `"bottom"`, `"left_top"`, `"left_bottom"`, `"top_right"`, `"bottom_right"`, `"wide_left"` (56% width), `"narrow_right"` (33% width), `"narrow_right_top"`, `"narrow_right_bottom"`.
- **Element `kind`s** (auto-inherits slide `evidence` and auto-assigns `id` if omitted):
  - `chart`: `chart_type` (`column` | `stacked_column` | `bar` | `stacked_bar` | `line` | `scatter`; aliases include `horizontal_bar` / `bar_horizontal` / `hbar` and `vertical_bar`), `categories`, `series: [{"label": "...", "values": [...]}]`, optional `units`, `data_labels`, `number_format`. `bar` is horizontal. For `scatter`, use `x_values`/`values` (or `x`/`y`). Percentage-formatted values are fractions: `0.12` with `number_format: "0%"` displays `12%`; `-0.12` displays `-12%`.
  - `table`: `headers: [...]`, `rows: [[...], ...]`, optional `col_widths_inches`. The first header row may also be supplied inside `rows`.
  - `kpi`: `value`, `title` (or `label`), optional `note` (or `subtitle`).
  - `callout`: `title`, `body` (or `text`).
  - `image`: `file`, optional `caption`, `candidate_id` and `selection_reason`. After visual comparison with the caption/page/body mention, use `selection_reason` to state why this figure supports this slide's claim; a missing reason is reported as an unclosed grounding check.
  - `text`: `text` (or `bullets: [...]`).

## Minimal Example (Using `zone`)
```json
{
  "schema_version": "1.0.0",
  "mode": "new",
  "audience": "interdisciplinary",
  "max_seconds": 300,
  "max_slides": 4,
  "sources": [{"id": "S1", "file": "paper.pdf", "locator": "p.1-2, Table 1", "evidence_kind": "experimental_data"}],
  "slides": [
    {"id": "s1", "role": "title", "layout": "Title Slide", "title": "Cas12a Enables 10 fM Point-of-Care Detection", "subtitle": "5-Min Talk", "seconds": 30, "evidence": ["S1"], "notes": {"guide": "Hook with clinical diagnostic bottleneck."}},
    {"id": "s2", "role": "main_result", "layout": "Title Only", "title": "Cas12a Boosts SNR 7.8x at 10 fM vs Standard qPCR", "seconds": 120, "evidence": ["S1"],
     "elements": [
       {"kind": "chart", "chart_type": "column", "zone": "wide_left", "categories": ["qPCR", "Cas12a"], "series": [{"label": "SNR", "values": [2.4, 18.7]}], "units": "a.u."},
       {"kind": "kpi", "zone": "narrow_right_top", "value": "10 fM", "title": "Limit of Detection", "note": "4x faster"},
       {"kind": "callout", "zone": "narrow_right_bottom", "title": "Why It Matters", "body": "Works at 37 C without thermal cycling."}
     ],
     "notes": {"guide": "Walk SNR axis first, then point to 10 fM KPI.", "questions": ["Stability at 25 C?"]}}
  ]
}
```

For answerable Q&A rather than a question-only prompt, add evidence-grounded pairs to slide notes:

```json
{
  "notes": {
    "guide": "Explain the main result and its boundary conditions.",
    "qa_pairs": [
      {
        "question": "Does the result generalize to natural seawater?",
        "answer": "The paper only tests the stated synthetic brine; natural seawater and long-term biofouling remain unvalidated.",
        "evidence": ["S4"]
      }
    ]
  }
}
```

`qa_pairs` require both `question` and `answer`; `evidence` must reference declared source IDs. The Q&A is included in native speaker notes and `speaker_notes.md`.
