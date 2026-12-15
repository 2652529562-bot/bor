# Independent release validation

This file defines the validation scope; it does not self-certify the archive as PASS. The authoritative result is the external red-team report delivered with the final ZIP, produced after extracting that exact archive into a fresh directory.

## Independent release suite

Run `tests/release_redteam.py` against an extracted Skill root. It does not import or execute `scripts/self_test.py` and does not reuse its assertions. The suite checks:

- Package file/type/size constraints.
- Anti-mock import blocking and renderer/Poppler stripping.
- Real intake, optional scaffold, figure-candidate retrieval, Chinese long-title and dense-content fuzzing, aliases and six native chart types.
- Clean negative paths, evidence gates, geometry gates and truthful missing-image degradation.
- Actual PDF/PNG rendering, nonblank pixels, PDF text survival, evidence-map hashes, template preservation and OOXML relationship/content-type integrity.
- Source `evidence_excerpt` and image `selection_reason` records; missing-record warnings.
- Hash-bound visual-review attestation: pending checklists are rejected, checked entries must match every current PNG hash, and the receipt explicitly does not certify scientific correctness.
- Unrelated-PDF rejection, overlap rejection, edit-mode deletion/reordering, original-input protection, original-notes preservation and byte-verified untouched slides.

`scripts/self_test.py` may be run separately as auxiliary regression only; it is not release evidence.

## Evidence boundaries

- Synthetic fixtures validate software behavior, not scientific correctness on an unseen paper.
- No same-input, same-budget base-Agent versus Skill-Agent comparison was available in the local environment. Agent-level quality and efficiency gains remain unverified until the platform performs its fixed paired evaluation.
- LibreOffice rendering does not prove identical behavior in every Microsoft PowerPoint version.
- Missing PyMuPDF disables PDF text-color contrast checks; missing renderers produce a truthful `partial`, not a visual PASS.
