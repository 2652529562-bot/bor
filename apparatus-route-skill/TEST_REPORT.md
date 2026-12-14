# v2 Red-team Test Report

## Environment observed
- Python 3.13.5
- NetworkX 3.6.1; Shapely 2.1.2; Matplotlib 3.10.8; NumPy 2.3.5; SciPy 1.17.0
- RDKit 2025.09.4; Biopython 1.86; Pandas 2.2.3; OpenPyXL 3.1.5
- Graphviz dot, Inkscape, CairoSVG, LibreOffice, Poppler, Ghostscript available

## Regression coverage
The following 11 test methods passed when executed individually:
1. apparatus P&ID and phased technical roadmap
2. biological primitives and pipeline
3. SVG build and source-preserving label edit
4. output contract and activation/inhibition direction validation
5. external SVG spatial semantic edit without IDs
6. editable Matplotlib chart and edge-style edit
7. nested containment, Shapely routing, legend clearance
8. PDF vector topology extraction
9. top-to-bottom biological cascade and typed primitives
10. nomenclature/data encoding and inferred edges
11. adversarial semantic direction cases (directed binding and undirected recycle)

A single monolithic unittest discovery run exceeded the execution tool's wall-clock cap in this environment; this is not reported as a completed aggregate run. Each listed test was run separately and returned OK.

## Visual/export QA on the bundled synthetic mechanism example
- SVG built successfully; 15 selectable text nodes and 10 identified groups.
- PNG opened and visually inspected: 3913 x 1031 px, embedded DPI metadata 299.9994 x 299.9994.
- PDF opened with PyMuPDF: 1 page; text extraction returned 85 characters.
- `pdffonts` reported embedded/subset fonts (yes for embedding).
- PNG ICC profile: absent / not verified.
- PDF RGB/CMYK color space: not verified.
- Inkscape emitted GTK/Pango wrapper warnings during export, but PNG/PDF artifacts were produced and opened.

All examples and tests are synthetic regression fixtures, not the organizer's official cases. This report is engineering evidence, not an organizer score or a claim of 90+ points.
