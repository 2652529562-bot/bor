# v15.0.0 implementation and red-team test report

## Scope and honesty boundary

Baseline: uploaded `bio-pathway-skill-v1-optimized(1).zip` (internal folder named
`scientific-diagram-skill-v14`). This release is a targeted architectural upgrade of that
package. It is **not** a claim that an official 90+ score has been achieved. The organizer's
three fixed cases and scoring output were not supplied in this task.

## Environment reconnaissance

Observed in this execution environment:

- Python 3.13.5
- NetworkX 3.6.1; Shapely 2.1.2; NumPy 2.3.5; SciPy 1.17.0
- Matplotlib 3.10.8; Pandas 2.2.3
- RDKit 2025.09.4; Biopython 1.86
- lxml 6.1.1; CairoSVG 2.8.2; PyMuPDF 1.26.7; Pillow 12.3.0
- jsonschema 4.26.0; Pydantic 2.13.5; PyTorch 2.10.0+cpu; PyGraphviz 1.14
- Graphviz CLI 2.42.4 (`dot`, `neato`, `sfdp`), Inkscape 1.4, Chromium, LibreOffice,
  Poppler (`pdftoppm`, `pdffonts`, `pdfinfo`), Ghostscript and Fontconfig.

Not installed in this session: SBGN/libSBGN bindings, libSBML, Scanpy, AnnData, COBRApy,
Transformers, and PyTorch Geometric. The implementation does not pretend these are available.
RDKit and Biopython are available but are not needed for ordinary pathway node/edge rendering;
they are useful only if a task explicitly requires chemical structure or sequence-aware work.
Graphviz is documented as an optional independent layout comparator; the existing deterministic
Sugiyama/barycenter + Shapely obstacle-aware renderer remains the default.

## Structural defects addressed

1. **Source locator mistaken for evidence** — introduced atomic `evidence_refs` links and a
   biological audit that flags source-only references for review.
2. **Biochemical event conflation** — separated phosphorylation, activation, binding,
   transcription, degradation, and inhibition; degradation/cleavage no longer use inhibitory
   blunt-end glyphs.
3. **Feedback and graph integrity** — added NetworkX-based cycle, disconnected-component and
   isolate diagnostics; feedback cycles are preserved, not rejected as non-DAG structure.
4. **Non-authoritative self-score / hard-gate risk** — removed invented official score weights;
   self-audit and post-build validators are advisory and do not block existing artifacts.
5. **Biological notation not machine-readable** — added SBGN-inspired `data-sbgn-class`,
   evidence and context metadata to SVG; explicitly does not claim full SBGN-ML conformance.
6. **Model capability mismatch** — added capability-based routing for vision extraction,
   scientific reasoning, code implementation and independent review. No external model was
   invoked or claimed; actual model switching is host-dependent.

## Regression tests

There are 14 `unittest` cases in `tests/test_toolchain.py`:

- 9 baseline regression cases
- 5 new cases: biological semantic distinctions; SBGN/evidence SVG metadata; advisory self-audit
  (including missing SVG); post-build validation failure does not suppress artifacts; feedback
  cycle detection/preservation.

**All 14 test cases passed when run individually.** A single aggregate
`python -m unittest discover -s tests -v` run exceeded the execution tool's wall-clock limit;
therefore no claim is made that the full suite completed in one aggregate invocation.
All 12 Python source files passed in-memory syntax compilation.

## End-to-end synthetic visual QA

The package's explicitly labelled synthetic example was upgraded to split distinct claims:
binding, activation, phosphorylation, transcription, inhibitor binding, and inhibition.
It was run through the actual pipeline at 300 DPI.

Observed outputs:

- `pathway.svg` generated; 34 unique IDs; 17 editable text elements
- 6 nodes carry SBGN-inspired class annotations
- 7 relationship edges carry evidence references
- `pathway.png`: 3913 × 1031 pixels; DPI metadata 299.9994 × 299.9994
- `pathway.pdf`: opens successfully; 1 page; 91 extractable text characters
- `pdffonts`: all listed fonts are embedded
- Visual inspection: no obvious text clipping or label collision in the synthetic example;
  multiple edges between the inhibitor and kinase were routed on separate lanes after visual
  review found an initial overlap.

Export limitations remain:

- PNG has no embedded ICC profile.
- PDF RGB/CMYK color-space compliance was not verified.
- Inkscape emitted GTK/Pango wrapper warnings, but SVG/PNG/PDF outputs were generated and opened.
- This synthetic example validates the toolchain, not scientific correctness on a real paper or
  the organizer's formal evaluation cases.

## Final status

The package is materially more biology-aware and less prone to self-imposed delivery blocking.
The score remains unknown until the same official case(s), model, prompt and submission
environment are used for a controlled evaluation.
