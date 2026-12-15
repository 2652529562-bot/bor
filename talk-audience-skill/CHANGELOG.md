# Changelog

## 10.1.0

- Made scaffold explicitly optional and draft-marked; its output now lists classification/review actions and returns `status: draft`.
- Added per-source `evidence_excerpt` and image `selection_reason`/`candidate_id` records, with warnings when semantic-grounding records are absent.
- Added hash-bound `preview/visual_review.md` and `record_visual_review.py`; pending or mismatched reviews are rejected, and receipts explicitly do not certify scientific or automated visual correctness.
- Added `agent_visual_review` state to `result.json`; a clean automated render remains warning-level until the inspection receipt is recorded.
- Clarified that scientific claim–figure relevance remains an Agent/vision responsibility, not a script-generated guarantee.

## 10.0.0

- Recast the Agent-facing `SKILL.md` as a concise behavior contract: source truth, claim–evidence slide design, honest evidence kinds, audience/time fit, and actual render inspection.
- Moved detailed operating instructions to references; scaffold is now an optional draft, not a mandatory generic narrative path.
- Added a paired base-Agent/Skill-Agent behavioral acceptance protocol without claiming an unmeasured quality gain.
- Fixed missing-image builds to skip the unavailable element with an explicit warning.
- Removed orphaned template slide/notes/rels/content-type parts after new/edit slide selection.
- Removed mock `[ACTION TITLE]` prefixes from scaffold titles.
- Added top-level `sources` and `uncertainty` to `result.json` and preserved truthful `partial` status when rendering is unavailable.
- Fixed multiline KPI/callout PDF text-survival false failures by tokenizing the original text before whitespace normalization.
- Verified untouched original slides by byte equality even when a directive changed only timing/evidence metadata; preserved original notes.
- Relaxed auxiliary self-test render assertion to accept a warning-only audit when optional contrast checks are unavailable.
- Added an independent release red-team suite that does not import or execute the original self-test.
