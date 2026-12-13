# scientific-diagram Skill (v10 — completion-first)

Source-grounded scientific figure generation and editing with an emphasis on **preserving supplied editable SVGs**, validating scientific relationships, and delivering traceable SVG/PNG/PDF artifacts.

## Package contents

- `SKILL.md` — execution policy and end-to-end workflow.
- `references/` — output schema notes, scientific relation grammar, source-preservation rules, QA and exception handling.
- `scripts/build_svg.py` — creates editable SVG from a validated entity/relation graph.
- `scripts/build_chart.py` — creates SVG charts from source-copied data.
- `scripts/edit_svg.py` — targeted SVG text/label/color edits.
- `scripts/svg_inventory.py` — inventories SVG IDs/layers/defs/text and compares before/after preservation.
- `scripts/extract_sources.py` — extracts PDF text/figure crops and table data (parsed output is an aid; inspect the actual source).
- `scripts/export_diagram.py` — attempts SVG to PNG/PDF export and writes an audit report.
- `scripts/validate_result.py` — validates graph structure, evidence/source references, file existence, and supported `output_contract` required fields.
- `scripts/self_audit.py` — non-scoring structural QA gate. It is not an official rubric or score predictor.
- `tests/test_toolchain.py` — synthetic regression tests only; they are not platform test cases or prepared answers.

## Execution strategy (v10)

This release prioritizes completion under the Harbor 900-second / 64-request ceiling. The Skill plans
for no more than 36 model requests, creates the editable artifact by the midpoint, writes a contract-shaped
result record early, and reserves the final 60 seconds for essential repair. Optional EPS/TIFF and
cosmetic refinements cannot displace the required editable figure, primary export, or result.json. See
§0.5 in `SKILL.md` for time gates, P0/P1/P2 priorities, and status rules.

The diagnosis that incomplete execution caused the prior `partial` outcome is a working hypothesis, not
a proven root cause: `partial` and “more complete and rigorous” indicate a completion/coverage gap, but
only the official trace and per-case artifacts can distinguish timeout from missing required content or
insufficient evidence.

## Runtime

The platform installs the Skill and runs official cases. The Skill reads `/input/case.json`, `/input/task.md`, actual source materials, and `environment/resources.yaml`; scratch goes to `/app/work`, deliverables to `/app/output`.

## Typical commands

```bash
python scripts/inspect_env.py -o /app/work/env_report.json
python scripts/extract_sources.py --input /input/source.pdf -o /app/work/extracted

# Source-preserving edit: inventory before/after
python scripts/svg_inventory.py /input/source.svg -o /app/work/source_inventory.json
python scripts/edit_svg.py /input/source.svg -o /app/output/diagram.svg --replace-text "old=new"
python scripts/svg_inventory.py /app/output/diagram.svg --compare /input/source.svg \
  -o /app/work/preservation_report.json

# New graph or chart only when the task calls for construction
python scripts/build_svg.py --result /app/output/result.json -o /app/output/diagram.svg
python scripts/build_chart.py --result /app/output/result.json -o /app/output/chart.svg

python scripts/export_diagram.py /app/output/diagram.svg \
  --png /app/output/diagram.png --pdf /app/output/diagram.pdf \
  --eps /app/output/diagram.eps --tiff /app/output/diagram.tiff --dpi 300 \
  -o /app/work/export_report.json

python scripts/validate_result.py /app/output/result.json \
  --case /input/case.json --check-files
python scripts/self_audit.py --result /app/output/result.json \
  --svg /app/output/diagram.svg --export-report /app/work/export_report.json \
  --preservation-report /app/work/preservation_report.json
```

Use only the outputs actually generated. A successful structural check does not establish scientific correctness, font embedding, CMYK, or journal compliance; those require direct verification.

## Local regression tests

```bash
python -m unittest discover -s tests -v
```

These synthetic tests check SVG construction, targeted editing without clobbering PTM badges, structural
preservation, output-contract validation, and activation/inhibition direction rejection. They do not
replace the platform's three fixed cases.

## GitHub link

`GITHUB_URL.txt` points directly to the Skill directory in the public repository. After replacing the repository directory with this v10 package, verify the link in a logged-out browser before submitting.
