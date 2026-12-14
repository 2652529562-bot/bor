# Changelog

## 1.0.0 — 2026-12-14

- Simplified rewrite (v4): lean 3-step workflow (inspect → plan → visual QA) replacing the previous verbose binding instructions.
- Template slot binding via `layout_index` / `layout` / `source_slide` / `from_slide` with automatic placeholder text and speaker-note transfer.
- Deterministic OOXML engine (`deck.py`, pure lxml): preserves real slide masters, layouts, and theme bytes; `**bold**` → OOXML runs; `<a:normAutofit/>` textboxes; native tables and data-bound charts; proportional source-figure placement; automatic `notesMaster` injection when absent.
- Render & audit (`render_and_audit.py`): LibreOffice PDF + Poppler PNGs + contact sheet + OpenCV pixel QA (graceful skip) + **lxml-based** geometry audit (overlap/clipping/masters/title-top spread) — no python-pptx runtime dependency.
- End-to-end self-check (`self_test.py`): template fidelity, byte preservation, notes injection, blank-placeholder graceful skip, PDF/PNG export, and render verdict.
