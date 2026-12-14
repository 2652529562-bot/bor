# Minimal synthetic example

The runnable end-to-end example is `scripts/self_test.py` (creates a synthetic paper, a 16:9 starting deck, and a 4:3 target template, then runs the full inspect → adapt → render → verify pipeline). Run:

```bash
python3 scripts/self_test.py
```

## Minimal `plan.json` shape

```json
{
  "case_id": "example_case",
  "source_deck": "/app/work/starting.pptx",
  "template": "/app/work/template.pptx",
  "pages": [
    {
      "page_id": "P1",
      "layout_index": 2,
      "title_text": "Variant B raises efficiency to 92.6%",
      "paragraphs": ["Efficiency **92.6%** vs baseline **71.2%** (n=5)"],
      "figure": {"source": "/app/work/fig1.png", "box_in": [0.7, 1.9, 5.5, 3.2]},
      "from_slide": 1,
      "notes": "Explain the n=5 comparison and the confidence caveat"
    }
  ]
}
```

Then adapt and render in one command:

```bash
python3 scripts/run_pipeline.py --plan /app/work/plan.json --out-dir /app/output --case /input/case.json --dpi 120
```

Deliverables are verified by `template-fidelity.json`, `render-audit.json`, `preview/contact_sheet.png`, and `result.json` (contract-preserving).
