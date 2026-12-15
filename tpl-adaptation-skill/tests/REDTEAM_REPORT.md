# Independent release validation

This file defines the validation scope; it does not self-certify the archive as PASS. The authoritative result is the external red-team report delivered with the final ZIP, produced after extracting that exact archive into a fresh directory.

## Independent release suite

Run `tests/release_redteam.py` against an extracted Skill root. It does not import or execute `scripts/self_test.py` and does not reuse its assertions. It builds its own synthetic OOXML template, a text-layer paper PDF, a scanned (image-only) PDF, and a figure PNG, then exercises the real command-line entry points and verifies the produced artifacts.

The suite checks:

- Package file/type/size constraints and a root `SKILL.md`.
- Anti-mock import blocking (no module-level `pptx`/`fitz`/`cv2`/`numpy`/`pandas`).
- Template inspection and text-PDF intake without OCR.
- Full pipeline: byte-preserving master/layout/theme fidelity, PDF/PNG render, output contract keys, honest status.
- Dense CJK title and bullets, field aliases, native column chart and table.
- Missing-figure assets skipped with a warning that propagates to `result.json` uncertainty.
- Orphaned template slide parts removed (no unreferenced `slideN.xml`).
- Out-of-canvas elements rejected, not silently clipped.
- Negative paths: missing/malformed plan, corrupt template, all clean exits without tracebacks.
- Renderer stripping yields a truthful `partial`, never a visual pass.
- Scanned PDFs are flagged `needs_ocr_pages`; OCR application is recorded separately.
- Rendered PDF text is non-empty and every slide PNG has non-blank pixels.

`scripts/self_test.py` may be run separately as auxiliary regression only; it is not release evidence.

## Evidence boundaries

- Synthetic fixtures validate software behavior, not scientific correctness on an unseen paper.
- No same-input, same-budget base-Agent versus Skill-Agent comparison was available in the local environment; Agent-level quality and efficiency gains remain unverified until the platform performs its fixed evaluation.
- This environment has no `cv2`, so the pixel-QA sub-check is skipped and the render verdict is honestly `WARN` (which yields a `partial` status). The suite asserts `WARN`, not `FAIL`, in that condition.
- This environment has no Tesseract, so scanned-page OCR is not executed; the suite verifies `needs_ocr_pages` is reported, not that OCR transcribes correctly.
- LibreOffice rendering does not prove identical behavior in every Microsoft PowerPoint version.
