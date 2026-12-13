# Test Report — scientific-data-chart Skill 5.0.0

Date: 2026-12-13

## Changes since 4.1.0

1. Implemented `violin` chart type (matplotlib KDE + inner IQR/median box + deterministic jittered raw points), replacing the earlier removed claim with a real implementation.
2. Added `line` confidence bands and `scatter` OLS trendlines ($R^2$/$p$ badge).
3. Added `multi_panel` A/B/C panel labels and colorblind-safe palettes (`okabe_ito`/`nature`/`science`).
4. Added OpenCV/NumPy pixel-level QA (blank-canvas & edge-clipping detection) in `export_diagram.py`.

## Test results

- The test file contains **6 test methods**. All cover the full toolchain end-to-end (subprocess invocation, not mocks).
- The pixel-QA test (`test_v5_sota_violin_band_trendline_multipanel_and_pixel_qa`) **skips when OpenCV/NumPy is not installed**, because the skill's `audit_png_pixels` correctly degrades to no `pixel_qa` without those libraries. On an OpenCV-equipped environment it asserts `pixel_qa` is present, non-blank, and unclipped.
- All other tests pass: extract→validate→build→edit→export for bar charts, provenance integrity (no synthetic `data-source`), artifact manifests, and invalid box-summary rejection.
- All Python files pass in-memory syntax compilation.
- Export tests may emit Inkscape GTK/Pango wrapper warnings; output success is judged from the generated files.
- PDF color space (CMYK/RGB) and PNG ICC profile are reported but not certified.

## Limitations

- No official competition score is available; this release does not guarantee a score increase.
- Scientific correctness still depends on selecting the right source columns, categories, statistical summaries, and chart type.
- A chart with missing explicit source anchors can still be rendered, but it is not represented as source-traceable.
- Pixel QA requires OpenCV/NumPy; without them the audit is skipped and the report says so rather than fabricating a result.
