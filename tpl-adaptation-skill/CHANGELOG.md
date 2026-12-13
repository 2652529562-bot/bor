# Changelog

## 1.0.0 — 2026-12-13

- Initial release of academic presentation template & layout adaptation Skill.
- Template inventory (`adapter.py inspect`): canvas dimensions, layouts, master/theme, editable slot IDs, footer/logo positions, title/body capacity.
- Per-page mapping plan: claim, audience purpose, layout, evidence IDs, speaking time, presenter text; transfer of unchanged statements from starting XML slots.
- Native OOXML adaptation (`deck.py`, pure lxml): shared target master/layout/theme bytes preserved; source PNG fit proportionally; notesMaster auto-handling when absent.
- Render & audit (`render_and_audit.py`): LibreOffice PDF + pdftoppm page PNGs + contact sheet + OpenCV pixel QA (graceful skip) + OOXML geometry checks (overlap/clipping/typeface).
- Template-fidelity verification (`adapter.py verify`): slide count, layout connections, master registration, theme, notes, editable slots, evidence links.
- 1-command build-first pipeline (`run_pipeline.py`) with non-blocking advisory audits.
- End-to-end red-team self-test (`self_test.py`) covering 16:9→4:3 migration, notes preservation, source-figure byte/ratio fidelity, and failure cases.
