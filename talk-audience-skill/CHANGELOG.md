# Changelog

## 1.0.0 — 2026-12-14

- Removed python-pptx / PyMuPDF hard dependencies: pure `lxml` + `zipfile` OOXML engine (`ooxml_compat.py`) for `.pptx`/`.potx` reading, building, and surgical editing.
- Simplified execution contract: 5 Core Rules + 3-step workflow (intake → slide plan → visual audit) replacing the previous verbose multi-section SOP; `build_result.py` merged into `run_pipeline.py`.
- Byte-preserving template fidelity: masters/layouts/themes/footers kept intact; `mode:"edit"` cross-Run replacement with byte-identical untouched slides.
- Audience × duration orchestration (`references/audience_profiles.json`): 4 audience tiers × 4 durations with slide-count, density, and bilingual speaking-rate budgets.
- Native editable objects: colorblind-safe charts, publication tables, proportional figures, bold lead-ins, and complementary speaker notes.
- Render + audit: LibreOffice/PowerPoint cascade → PDF + per-slide PNG + contact sheet; overlap/overflow/font checks.
- End-to-end self-test (7/7): intake/crop, POTX build, render/audit, edit keep + cross-run, 3 adversarial gates, result contract, bilingual/blocked-dependency/pdftotext.
- Honest environment limits in `SUBMISSION.md`: PDF/PNG render requires LibreOffice or PowerPoint; Linux font fallback may cause minor line-height differences vs desktop PowerPoint.
