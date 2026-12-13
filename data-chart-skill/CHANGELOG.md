# Changelog

## 5.0.0 — 2026-12-13

- Implemented `violin` chart type (matplotlib KDE + inner IQR/median box + deterministic `rng=42` jittered raw points); no longer an unsupported claim.
- Added `line` confidence bands (`error_style: "band"` or `series[].band` / `ci_low`+`ci_high`).
- Added `scatter` OLS trendline with $R^2$ and $p$ badge (`trendline: true`).
- Added `multi_panel` A/B/C panel labels.
- Added OpenCV/NumPy pixel-level QA (blank-canvas & edge-clipping detection) in `export_diagram.py`; gracefully returns no `pixel_qa` when OpenCV is unavailable.
- Added colorblind-safe palettes (`okabe_ito` default, `nature`, `science`).
- Added capability-based model-routing guidance (multimodal vision for chart-type/encoding review, deterministic OpenCV audit).

## 3.1.0 — 2026-12-13

- Changed `run_pipeline.py` from validate-first to build-first.
- New build order: SVG build → PNG/PDF export → post-build validation.
- Post-build validation is advisory: QA findings are printed, generated deliverables are preserved, and a QA nonzero exit does not turn a successfully generated package into a pipeline failure.
- Build and export failures remain nonzero execution failures.
- Added a regression test proving that missing `source_ref` / `row_refs` are populated by `build_chart.py` before validation runs.
- Aligned `SKILL.md` and `README.md` with the actual execution order.
- Corrected stale references to a nonexistent `templates/chart_schema.json` and a nonexistent `SKILL.md` §5; field guidance now points to `templates/chart-spec.md`.


## 4.1.0 — 2026-12-13

- Removed synthetic source anchors derived from series IDs and row positions.
- SVG `data-source` is emitted only for explicitly supplied source references.
- Missing stacked-bar values are skipped instead of silently plotted as zero.
- Invalid box-plot five-number summaries are rejected instead of silently clamped.
- `run_pipeline.py` now records actual SVG/PNG/PDF paths in the result manifest and checks their existence during advisory QA.
- Removed unsupported violin chart claims from documentation.
- Added regression tests for provenance integrity, artifact manifests, and invalid box summaries.
