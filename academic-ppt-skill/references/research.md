# Design Rationale & Open-Source Synthesis (`v4`)

`academic-ppt-skill-v4` synthesizes four architectural patterns from leading open-source paper-to-slide projects while eliminating blocking evidence-ledger overhead:

1. **Decoupled Spec-to-OOXML + Multimodal Visual Review** ([`icip-cas/PPTAgent`](https://github.com/icip-cas/pptagent)): Separates structured slide planning (`slide-plan.json`) from rendered visual QA (`render.py` LibreOffice PDF/PNG export + OpenCV pixel QA + vision review).
2. **Agent-Safe Run-Preserving Editing** ([`paper-instruments/paper-pptx`](https://github.com/paper-instruments/paper-pptx)): Cross-run `replace_text` preserves surrounding formatting and reports replacement counts without crashing the entire build on minor count mismatches unless `strict=True`.
3. **Fast Direct Extraction & Checkpoint Reuse** ([`HKUDS/Paper2Slides`](https://github.com/HKUDS/Paper2Slides)): Uses fast direct PDF text extraction (`pdftotext` -> `pdfplumber` -> `pypdf`) and normalized `crop-pdf` figure extraction instead of heavy RAG indexing.
4. **Structured Slide IR & Nonvisual Audit** ([`celestial-micha/paper2ppt`](https://github.com/celestial-micha/paper2ppt)): Represents slides as structured claims, native `**bold**` bullets, tables, charts, and speaker notes, paired with nonvisual OOXML bounds/overlap/chart-cache checks.
